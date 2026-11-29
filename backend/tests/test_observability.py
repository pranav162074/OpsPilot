"""Metrics, traces, the generated dashboard and the alert rules."""

import json
import logging
import socket
import uuid
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from prometheus_client import REGISTRY

from opspilot.ingestion.service import Outcome
from opspilot.logging import JsonFormatter
from opspilot.observability import dashboards, metrics, tracing
from opspilot.observability import worker as worker_observability
from tests.conftest import _test_settings, auth, upload
from tests.fakes import ScriptedChatModel, answer_citing, call_tool, reply
from tests.test_agent import setup_runbook

REPO = Path(__file__).resolve().parents[2]
ALERTS = REPO / "observability" / "prometheus" / "opspilot-alerts.yml"

# OpenTelemetry allows one tracer provider per process: the tests install theirs, with spans
# kept in memory, before any app could install its own
EXPORTER = InMemorySpanExporter()
if tracing._installed is None:  # noqa: SLF001
    tracing.install(tracing.build_provider(_test_settings(), "api"))
assert tracing._installed is not None  # noqa: SLF001
tracing._installed.add_span_processor(SimpleSpanProcessor(EXPORTER))  # noqa: SLF001


def sample(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


@pytest.fixture
def spans() -> Iterator[InMemorySpanExporter]:
    EXPORTER.clear()
    yield EXPORTER
    EXPORTER.clear()


@pytest.fixture
async def traced_app(make_app: Callable[..., FastAPI]) -> Any:
    application = make_app(tracing_enabled=True)
    async with application.router.lifespan_context(application):
        yield application


def named(found: tuple[ReadableSpan, ...], name: str) -> list[ReadableSpan]:
    return [s for s in found if s.name == name]


# ---------------------------------------------------------------------------------------
# HTTP metrics and /metrics
# ---------------------------------------------------------------------------------------


async def test_requests_are_counted_by_route_template_not_url(
    client: AsyncClient, create_workspace: Callable[..., Any]
) -> None:
    _, key = await create_workspace()
    template = "/v1/documents/{document_id}"
    before = sample("opspilot_http_requests_total", method="GET", route=template, status="404")
    unmatched = sample(
        "opspilot_http_requests_total", method="GET", route="unmatched", status="404"
    )
    for _ in range(3):
        res = await client.get(f"/v1/documents/{uuid.uuid4()}", headers=auth(key))
        assert res.status_code == 404
    await client.get(f"/wp-admin/{uuid.uuid4()}.php")

    # Three different URLs, one series
    assert (
        sample("opspilot_http_requests_total", method="GET", route=template, status="404")
        == before + 3
    )
    assert (
        sample("opspilot_http_requests_total", method="GET", route="unmatched", status="404")
        == unmatched + 1
    )
    assert sample("opspilot_http_request_duration_seconds_count", method="GET", route=template) >= 3


async def test_metrics_endpoint_serves_prometheus_and_openmetrics(client: AsyncClient) -> None:
    await client.get("/health/live")
    text = await client.get("/metrics")
    assert text.status_code == 200
    assert text.headers["content-type"].startswith("text/plain")
    assert (
        'opspilot_http_requests_total{method="GET",route="/health/live",status="200"}' in text.text
    )
    assert 'opspilot_build_info{version="' in text.text
    # The scrape itself isn't counted
    assert 'route="/metrics"' not in text.text

    open_metrics = await client.get(
        "/metrics", headers={"Accept": "application/openmetrics-text; version=1.0.0"}
    )
    assert open_metrics.headers["content-type"].startswith("application/openmetrics-text")
    assert open_metrics.text.rstrip().endswith("# EOF")


async def test_metrics_token_and_production(make_app: Callable[..., FastAPI]) -> None:
    async def get(application: FastAPI, headers: dict[str, str] | None = None) -> int:
        async with AsyncClient(
            transport=ASGITransport(app=application), base_url="http://test"
        ) as c:
            return (await c.get("/metrics", headers=headers)).status_code

    protected = make_app(metrics_token="scrape-token-0123456789")
    assert await get(protected) == 401
    assert await get(protected, {"Authorization": "Bearer wrong"}) == 401
    assert await get(protected, {"Authorization": "Bearer scrape-token-0123456789"}) == 200
    # Production without a token: not served at all
    assert await get(make_app(environment="production")) == 404
    assert (
        await get(
            make_app(environment="production", metrics_token="t0ken-0123456789"),
            {"Authorization": "Bearer t0ken-0123456789"},
        )
        == 200
    )
    assert await get(make_app(metrics_enabled=False)) == 404
    # A blank token in .env means none
    assert _test_settings(metrics_token="  ").metrics_token is None


# ---------------------------------------------------------------------------------------
# Traces
# ---------------------------------------------------------------------------------------


async def test_requests_are_traced_with_their_queries_and_an_exemplar(
    traced_app: FastAPI, spans: InMemorySpanExporter
) -> None:
    async with AsyncClient(transport=ASGITransport(app=traced_app), base_url="http://t") as c:
        res = await c.post(
            "/v1/workspaces", json={"name": "Traced"}, headers={"X-Admin-Token": "test-admin-token"}
        )
        assert res.status_code == 201, res.text
        scraped = await c.get("/metrics", headers={"Accept": "application/openmetrics-text"})

    finished = spans.get_finished_spans()
    server = [s for s in finished if s.kind.name == "SERVER" and "/v1/workspaces" in s.name]
    assert server, [s.name for s in finished]
    trace_id = server[0].context.trace_id
    # The database queries ran inside the request's trace
    queries = [s for s in finished if s.attributes and "db.system" in str(dict(s.attributes))]
    assert queries and all(s.context.trace_id == trace_id for s in queries)
    assert server[0].resource.attributes["service.name"] == "opspilot-api"
    # Health checks and scrapes aren't traced
    assert not [s for s in finished if "/metrics" in s.name]
    # The latency sample carries the trace id: Grafana links the graph to the trace
    assert f'trace_id="{trace_id:032x}"' in scraped.text


async def test_traceparent_from_the_caller_is_continued(
    traced_app: FastAPI, spans: InMemorySpanExporter
) -> None:
    incoming = "4bf92f3577b34da6a3ce929d0e0e4736"
    async with AsyncClient(transport=ASGITransport(app=traced_app), base_url="http://t") as c:
        await c.get("/v1/documents", headers={"traceparent": f"00-{incoming}-00f067aa0ba902b7-01"})
    server = [s for s in spans.get_finished_spans() if s.kind.name == "SERVER"]
    assert server and format(server[0].context.trace_id, "032x") == incoming


def test_log_lines_carry_the_trace() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "hello", None, None)
    assert "trace_id" not in json.loads(formatter.format(record))
    with tracing.span("work") as current:
        line = json.loads(formatter.format(record))
    assert line["trace_id"] == format(current.get_span_context().trace_id, "032x")
    assert line["span_id"] == format(current.get_span_context().span_id, "016x")


def test_tracing_is_off_without_an_endpoint() -> None:
    assert not tracing.tracing_wanted(_test_settings())
    assert tracing.tracing_wanted(_test_settings(otel_exporter_otlp_endpoint="http://jaeger:4318"))
    assert not tracing.tracing_wanted(
        _test_settings(otel_exporter_otlp_endpoint="http://x:4318", tracing_enabled=False)
    )
    assert _test_settings(otel_exporter_otlp_endpoint="").otel_exporter_otlp_endpoint is None
    with pytest.raises(ValueError):
        _test_settings(tracing_sample_ratio=1.5)


# ---------------------------------------------------------------------------------------
# The agent, retrieval and the model
# ---------------------------------------------------------------------------------------


async def test_an_investigation_records_tokens_cost_tools_and_retrieval(
    app: FastAPI,
    client: AsyncClient,
    create_workspace: Callable[..., Any],
    enqueued: list[uuid.UUID],
    ingest: Callable[..., Awaitable[Outcome]],
    spans: InMemorySpanExporter,
) -> None:
    key, _ = await setup_runbook(client, create_workspace, ingest)
    app.state.llm = ScriptedChatModel(
        script=[
            call_tool("search_knowledge_base", query="ERR_POOL_TIMEOUT connection pool"),
            answer_citing("Check pg_stat_activity for long transactions."),
            reply("SUPPORTED"),
        ]
    )
    names = {
        "completed": (
            "opspilot_investigations_total",
            {"strategy": "react", "outcome": "completed"},
        ),
        "input": (
            "opspilot_llm_tokens_total",
            {"model": "unknown", "node": "agent", "type": "input"},
        ),
        "review": ("opspilot_llm_calls_total", {"model": "unknown", "node": "review"}),
        "tool": (
            "opspilot_agent_tool_calls_total",
            {"tool": "search_knowledge_base", "outcome": "ok"},
        ),
        "hit": (
            "opspilot_retrieval_queries_total",
            {"caller": "agent", "mode": "hybrid", "outcome": "hit"},
        ),
        "cost": ("opspilot_llm_cost_usd_total", {"strategy": "react"}),
        "retrieved": ("opspilot_investigation_passages_total", {"kind": "retrieved"}),
        "cited": ("opspilot_investigation_passages_total", {"kind": "cited"}),
        "runs": ("opspilot_investigation_duration_seconds_count", {"strategy": "react"}),
    }
    before = {k: sample(n, **labels) for k, (n, labels) in names.items()}

    res = await client.post(
        "/v1/investigations", json={"question": "ERR_POOL_TIMEOUT?"}, headers=auth(key)
    )
    assert res.status_code == 201 and res.json()["status"] == "completed", res.text

    delta = {k: sample(n, **labels) - before[k] for k, (n, labels) in names.items()}
    assert delta["completed"] == 1
    assert delta["input"] == 200  # two agent calls, 100 input tokens each
    assert delta["review"] == 1
    assert delta["tool"] == 1
    assert delta["hit"] == 1
    assert delta["cost"] == pytest.approx(0.0009)
    assert delta["retrieved"] >= 1 and delta["cited"] == 1
    assert delta["runs"] == 1

    # One trace: the investigation, its model calls, its tool call and the search inside it
    finished = spans.get_finished_spans()
    investigation = named(finished, "investigation")
    assert len(investigation) == 1
    root = investigation[0]
    assert root.attributes is not None
    assert root.attributes["opspilot.investigation.outcome"] == "completed"
    assert root.attributes["gen_ai.usage.input_tokens"] == 300
    chats = named(finished, "chat unknown")
    assert [c.attributes["opspilot.agent.node"] for c in chats if c.attributes] == [
        "agent",
        "agent",
        "review",
    ]
    assert all(c.attributes and c.attributes["gen_ai.usage.output_tokens"] == 20 for c in chats)
    tool = named(finished, "execute_tool search_knowledge_base")
    search = named(finished, "retrieve")
    assert tool and search
    for child in [*chats, *tool, *search]:
        assert child.context.trace_id == root.context.trace_id
        assert child.parent is not None
    assert search[0].attributes and search[0].attributes["opspilot.retrieval.caller"] == "agent"
    # Recorded after the fact, but with real durations, inside the investigation's time
    assert all(c.start_time and root.start_time and c.start_time >= root.start_time for c in chats)


async def test_failed_investigations_are_counted(
    app: FastAPI, client: AsyncClient, create_workspace: Callable[..., Any]
) -> None:
    _, key = await create_workspace()
    from tests.fakes import fail

    app.state.llm = ScriptedChatModel(script=[fail])
    labels = {"strategy": "react", "outcome": "failed"}
    before = sample("opspilot_investigations_total", **labels)
    res = await client.post("/v1/investigations", json={"question": "Why?"}, headers=auth(key))
    assert res.status_code == 502, res.text
    assert sample("opspilot_investigations_total", **labels) == before + 1


async def test_search_hit_rate_and_the_embedding_cache(
    client: AsyncClient,
    create_workspace: Callable[..., Any],
    ingest: Callable[..., Awaitable[Outcome]],
) -> None:
    _, key = await create_workspace()
    doc = (
        await upload(client, key, "# Redis\n\nEvictions mean maxmemory is too low.", "r.md")
    ).json()
    assert await ingest(doc["id"]) == Outcome.READY

    def hits(outcome: str) -> float:
        return sample(
            "opspilot_retrieval_queries_total", caller="api", mode="keyword", outcome=outcome
        )

    hit, empty = hits("hit"), hits("empty")
    for query in ("evictions maxmemory", "kubernetes ingress certificate"):
        res = await client.post(
            "/v1/search", json={"query": query, "mode": "keyword"}, headers=auth(key)
        )
        assert res.status_code == 200
    assert (hits("hit") - hit, hits("empty") - empty) == (1, 1)

    miss = sample("opspilot_embedding_cache_requests_total", outcome="miss")
    cached = sample("opspilot_embedding_cache_requests_total", outcome="hit")
    for _ in range(2):
        await client.post("/v1/search", json={"query": "why evictions?"}, headers=auth(key))
    assert sample("opspilot_embedding_cache_requests_total", outcome="miss") == miss + 1
    assert sample("opspilot_embedding_cache_requests_total", outcome="hit") == cached + 1


# ---------------------------------------------------------------------------------------
# The worker
# ---------------------------------------------------------------------------------------


def test_worker_tasks_are_timed_and_counted() -> None:
    class FakeTask:
        name = "opspilot.ingest_document"

    labels = {"task": FakeTask.name}
    before = sample("opspilot_worker_tasks_total", outcome="retry", **labels)
    count = sample("opspilot_worker_task_duration_seconds_count", **labels)
    worker_observability._on_task_start(task_id="t1")  # noqa: SLF001
    worker_observability._on_task_end(task_id="t1", task=FakeTask(), state="RETRY")  # noqa: SLF001
    assert sample("opspilot_worker_tasks_total", outcome="retry", **labels) == before + 1
    assert sample("opspilot_worker_task_duration_seconds_count", **labels) == count + 1
    # An unknown state counts as a failure rather than being lost
    failures = sample("opspilot_worker_tasks_total", outcome="failure", **labels)
    worker_observability._on_task_end(task_id="t2", task=FakeTask(), state=None)  # noqa: SLF001
    assert sample("opspilot_worker_tasks_total", outcome="failure", **labels) == failures + 1


def test_worker_serves_its_own_metrics() -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    worker_observability.serve_metrics(port, "127.0.0.1")
    body = httpx.get(f"http://127.0.0.1:{port}/metrics", timeout=5).text
    assert "opspilot_worker_tasks_total" in body


def test_prefork_pools_set_tracing_up_in_each_child() -> None:
    class Prefork:
        __module__ = "celery.concurrency.prefork"

    class Worker:
        pool_cls: Any = Prefork

    assert worker_observability._is_prefork(Worker())  # noqa: SLF001
    Worker.pool_cls = "solo"
    assert not worker_observability._is_prefork(Worker())  # noqa: SLF001


# ---------------------------------------------------------------------------------------
# Dashboards and alerts, as code
# ---------------------------------------------------------------------------------------


def test_committed_dashboard_matches_the_code() -> None:
    committed = dashboards.DASHBOARD_PATH.read_text(encoding="utf-8")
    assert committed == dashboards.render(), (
        "Dashboard JSON is out of date: run `uv run python -m opspilot.cli dashboards`"
    )


def test_dashboard_queries_only_use_metrics_that_exist() -> None:
    board = dashboards.build_dashboard()
    used = dashboards.metrics_used(dashboards.queries(board))
    assert len(used) >= 15
    assert used <= metrics.metric_names(), used - metrics.metric_names()


def test_dashboard_layout_is_valid() -> None:
    board = dashboards.build_dashboard()
    ids = [p["id"] for p in board["panels"]]
    assert len(ids) == len(set(ids))
    cells: set[tuple[int, int]] = set()
    for panel in board["panels"]:
        grid = panel["gridPos"]
        assert grid["x"] >= 0 and grid["x"] + grid["w"] <= dashboards.WIDTH
        # No two panels overlap
        for x in range(grid["x"], grid["x"] + grid["w"]):
            for y in range(grid["y"], grid["y"] + grid["h"]):
                assert (x, y) not in cells, panel["title"]
                cells.add((x, y))
        for target in panel.get("targets", []):
            # Balanced brackets: a typo in a query fails here, not in Grafana
            expr = target["expr"]
            assert expr.count("(") == expr.count(")"), expr
            assert expr.count("{") == expr.count("}"), expr


def test_alert_rules_use_real_metrics_and_never_auto_investigate() -> None:
    rules = yaml.safe_load(ALERTS.read_text(encoding="utf-8"))["groups"][0]["rules"]
    assert len(rules) >= 6
    known = metrics.metric_names()
    for rule in rules:
        used = dashboards.metrics_used([rule["expr"]])
        assert used <= known, (rule["alert"], used - known)
        # High and critical incidents start a paid investigation: alerts about OpsPilot
        # itself must not, or a spend alert would spend more
        assert rule["labels"]["severity"] in {"medium", "low"}, rule["alert"]
        assert rule["annotations"]["summary"]
    names = [r["alert"] for r in rules]
    assert len(names) == len(set(names))
