"""The load-test fixes, and the load-test kit itself (loadtest/)."""

import importlib.util
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from opspilot import worker
from tests.conftest import auth, upload

LOADTEST = Path(__file__).resolve().parents[2] / "loadtest"


def _load(name: str) -> Any:
    sys.path.insert(0, str(LOADTEST))
    try:
        spec = importlib.util.spec_from_file_location(f"loadtest_{name}", LOADTEST / f"{name}.py")
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(LOADTEST))


# --- The worker keeps its loop and its pooled connections between tasks ---------------------


def test_worker_tasks_share_one_loop_and_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker._local, "runtime", None, raising=False)  # noqa: SLF001
    seen: list[tuple[int, int]] = []

    async def job(sessionmaker: Any, _settings: Any) -> int:
        async with sessionmaker() as session:
            connection = await session.connection()
            raw = await connection.get_raw_connection()
            seen.append((id(sessionmaker), id(raw.driver_connection)))
        return 1

    try:
        assert worker._run(job) == 1  # noqa: SLF001
        assert worker._run(job) == 1  # noqa: SLF001
        # Same sessionmaker, and the second task got the first one's connection back
        assert seen[0] == seen[1]

        # After a fork (a new process id), nothing from the parent is reused
        first = worker._runtime()  # noqa: SLF001
        monkeypatch.setattr(first, "pid", -1)
        assert worker._runtime() is not first  # noqa: SLF001
        first.close()
    finally:
        worker._close_runtime()  # noqa: SLF001


async def test_request_ids_still_come_back_on_every_response(client: AsyncClient) -> None:
    res = await client.get("/health/live", headers={"X-Request-ID": "trace-me-123"})
    assert res.headers["X-Request-ID"] == "trace-me-123"
    generated = await client.get("/health/live", headers={"X-Request-ID": "bad id\nwith newline"})
    assert generated.headers["X-Request-ID"] != "bad id\nwith newline"
    assert len(generated.headers["X-Request-ID"]) == 32


async def test_hybrid_search_in_one_round_trip_ranks_as_before(
    client: AsyncClient, create_workspace: Any, ingest: Any
) -> None:
    _, key = await create_workspace()
    for name, text in [
        ("pool.md", "# Pool\n\nERR_POOL_TIMEOUT means the Postgres connection pool is exhausted."),
        ("kafka.md", "# Kafka\n\nConsumer lag grows when consumers are slower than producers."),
        ("redis.md", "# Redis\n\nEvictions mean maxmemory is too low for the working set."),
    ]:
        doc = (await upload(client, key, text, name)).json()
        await ingest(doc["id"])
    results = {}
    for mode in ("keyword", "vector", "hybrid"):
        res = await client.post(
            "/v1/search", json={"query": "ERR_POOL_TIMEOUT pool", "mode": mode}, headers=auth(key)
        )
        assert res.status_code == 200
        results[mode] = res.json()["results"]
    # The keyword hit leads hybrid, which saw both retrievers' candidates
    assert results["hybrid"][0]["document_title"] == "pool"
    assert results["hybrid"][0]["ranks"]["keyword"] == 1
    assert results["hybrid"][0]["ranks"]["vector"] is not None
    # Results still carry what they show, without the heavy columns
    assert "ERR_POOL_TIMEOUT" in results["keyword"][0]["content"]


# --- The load-test kit -----------------------------------------------------------------------


def test_summary_of_a_jmeter_results_file(tmp_path: Path) -> None:
    run = _load("run")
    jtl = tmp_path / "x.jtl"
    rows = ["timeStamp,elapsed,label,responseCode,success"]
    # 100 searches over 10 seconds, 10..1000 ms; two failures
    for i in range(100):
        ok = "false" if i in (3, 7) else "true"
        rows.append(f"{1_000_000 + i * 100},{(i + 1) * 10},search hybrid,200,{ok}")
    jtl.write_text("\n".join(rows) + "\n")
    stats = run.summarise(jtl)
    s = stats["search hybrid"]
    assert s["requests"] == 100
    assert s["p50_ms"] == pytest.approx(505.0)
    assert s["p95_ms"] == pytest.approx(950.5)
    assert s["error_rate"] == 0.02
    # 100 requests from the first start to the last end (9.9 s + 1 s)
    assert s["throughput_per_s"] == pytest.approx(9.2, abs=0.1)
    assert stats["all"]["requests"] == 100


def test_corpus_is_deterministic_and_realistic() -> None:
    corpus = _load("corpus")
    a = [corpus.document(i, corpus.random.Random(7)) for i in range(3)]
    b = [corpus.document(i, corpus.random.Random(7)) for i in range(3)]
    assert a == b
    name, text = a[0]
    assert name.endswith(".md")
    assert text.startswith("# ")
    assert "## Diagnose" in text
    assert 500 < len(text) < 20_000


@pytest.mark.parametrize(
    ("plan", "path", "method"),
    [("search.jmx", "/v1/search", "POST"), ("ingest.jmx", "/v1/documents", "POST")],
)
def test_jmeter_plans_are_valid_and_aim_at_the_api(plan: str, path: str, method: str) -> None:
    # Our own files, in the repository: not untrusted input
    root = ET.parse(LOADTEST / plan).getroot()  # noqa: S314
    assert root.tag == "jmeterTestPlan"
    sampler = root.find(".//HTTPSamplerProxy")
    assert sampler is not None
    props = {p.get("name"): p.text for p in sampler.iter("stringProp")}
    assert props["HTTPSampler.path"] == path
    assert props["HTTPSampler.method"] == method
    # The key comes from a property, never written into the plan
    headers = [p.text or "" for p in root.iter("stringProp") if p.get("name") == "Header.value"]
    assert "Bearer ${__P(key)}" in headers
    assert not any("ops_" in h for h in headers)
