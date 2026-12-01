"""Runs the JMeter load tests against a running OpsPilot and summarises them.

From backend/, with the API (and, for ingestion, the worker) running:

    uv run python ../loadtest/run.py setup                       # a load-test workspace and key
    uv run python ../loadtest/run.py search --users 20 --duration 60 --label before
    uv run python ../loadtest/run.py ingest --count 300 --users 8 --label before
    uv run python ../loadtest/run.py compare before after        # the table for RESULTS.md

JMeter is found through JMETER_HOME, or `jmeter` on the PATH. Results go to
loadtest/results/<label>-<scenario>.json (and JMeter's raw samples to .jtl next to them).
"""

import argparse
import csv
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
STATE = HERE / ".state.json"
WORK = HERE / "work"

sys.path.insert(0, str(HERE))
import corpus  # noqa: E402


def api(args: argparse.Namespace) -> str:
    return f"http://{args.host}:{args.port}"


def jmeter_command() -> list[str]:
    home = os.environ.get("JMETER_HOME")
    script = "jmeter.bat" if platform.system() == "Windows" else "jmeter"
    if home:
        return [str(Path(home) / "bin" / script)]
    found = shutil.which("jmeter")
    if not found:
        sys.exit("JMeter not found: set JMETER_HOME to its folder, or put jmeter on the PATH")
    return [found]


def state() -> dict[str, Any]:
    if not STATE.exists():
        sys.exit("Run `setup` first: it creates the load-test workspace and key")
    data: dict[str, Any] = json.loads(STATE.read_text())
    return data


def setup(args: argparse.Namespace) -> None:
    token = args.admin_token or os.environ.get("ADMIN_TOKEN")
    if not token:
        sys.exit("Needs the server's admin token: --admin-token or ADMIN_TOKEN")
    res = httpx.post(
        f"{api(args)}/v1/workspaces",
        json={"name": f"Load test {time.strftime('%Y-%m-%d %H:%M')}"},
        headers={"X-Admin-Token": token},
    )
    res.raise_for_status()
    body = res.json()
    STATE.write_text(
        json.dumps({"key": body["api_key"]["key"], "workspace": body["workspace"]["id"]})
    )
    print(f"Workspace {body['workspace']['id']} ready; key saved to {STATE.name}")


# --- Documents -----------------------------------------------------------------------------


def documents(args: argparse.Namespace, key: str, status: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cursor = None
    with httpx.Client(base_url=api(args), headers={"Authorization": f"Bearer {key}"}) as client:
        while True:
            params: dict[str, Any] = {"limit": 100, "status": status}
            if cursor:
                params["cursor"] = cursor
            page = client.get("/v1/documents", params=params).raise_for_status().json()
            out.extend(page["items"])
            cursor = page.get("next_cursor")
            if not cursor:
                return out


def wait_until_indexed(args: argparse.Namespace, key: str, timeout: float = 1800) -> float:
    """Seconds until nothing is pending or processing"""
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        waiting = sum(len(documents(args, key, s)) for s in ("pending", "processing"))
        if waiting == 0:
            return time.monotonic() - started
        time.sleep(0.5)
    sys.exit("Documents still not indexed: is the worker running?")


def ensure_search_corpus(args: argparse.Namespace, key: str) -> None:
    ready = len(documents(args, key, "ready"))
    if ready >= args.corpus:
        return
    folder = WORK / f"search-corpus-{args.corpus}"
    if not folder.exists():
        folder.mkdir(parents=True)
        rng = corpus.random.Random(7)
        for i in range(args.corpus):
            name, text = corpus.document(i, rng)
            (folder / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"Uploading {args.corpus} documents to search ({ready} there already)...")

    def upload(path: Path) -> None:
        with path.open("rb") as f:
            res = httpx.post(
                f"{api(args)}/v1/documents",
                headers={"Authorization": f"Bearer {key}"},
                files={"file": (path.name, f, "text/markdown")},
                data={"source_type": "runbook"},
                timeout=60,
            )
        if res.status_code not in (202, 409):
            res.raise_for_status()

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(upload, sorted(folder.glob("*.md"))))
    print(f"Indexed in {wait_until_indexed(args, key):.1f} s")


# --- JMeter --------------------------------------------------------------------------------


def run_jmeter(plan: str, jtl: Path, props: dict[str, Any]) -> None:
    jtl.unlink(missing_ok=True)
    command = [
        *jmeter_command(),
        "-n",
        "-t",
        str(HERE / plan),
        "-l",
        str(jtl),
        # CSV results with the columns summarise() reads
        "-Jjmeter.save.saveservice.output_format=csv",
        *[f"-J{k}={v}" for k, v in props.items()],
    ]
    print("Running", " ".join(c if "key=" not in c else "-Jkey=***" for c in command[1:]))
    # Our own command line: JMeter, our plan, our properties
    subprocess.run(command, check=True, cwd=HERE)  # noqa: S603


def percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return float("nan")
    k = (len(sorted_values) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (k - lo)


def summarise(jtl: Path) -> dict[str, Any]:
    """Per label and overall: requests, throughput, latency percentiles, errors"""
    by_label: dict[str, list[tuple[int, int, bool]]] = defaultdict(list)
    with jtl.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sample = (int(row["timeStamp"]), int(row["elapsed"]), row["success"] == "true")
            by_label[row["label"]].append(sample)
            by_label["all"].append(sample)

    def stats(samples: list[tuple[int, int, bool]]) -> dict[str, Any]:
        start = min(s[0] for s in samples)
        end = max(s[0] + s[1] for s in samples)
        elapsed = sorted(float(s[1]) for s in samples)
        errors = sum(1 for s in samples if not s[2])
        return {
            "requests": len(samples),
            "throughput_per_s": round(len(samples) / max((end - start) / 1000, 0.001), 1),
            "mean_ms": round(statistics.fmean(elapsed), 1),
            "p50_ms": round(percentile(elapsed, 0.5), 1),
            "p95_ms": round(percentile(elapsed, 0.95), 1),
            "p99_ms": round(percentile(elapsed, 0.99), 1),
            "max_ms": round(elapsed[-1], 1),
            "error_rate": round(errors / len(samples), 4),
        }

    return {label: stats(samples) for label, samples in sorted(by_label.items())}


def save(label: str, scenario: str, result: dict[str, Any]) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{label}-{scenario}.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"\nSaved {path.relative_to(HERE.parent)}")


def table(stats: dict[str, Any]) -> str:
    lines = [
        "| | requests | req/s | p50 ms | p95 ms | p99 ms | errors |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for label, s in stats.items():
        lines.append(
            f"| {label} | {s['requests']} | {s['throughput_per_s']} | {s['p50_ms']} | "
            f"{s['p95_ms']} | {s['p99_ms']} | {s['error_rate']:.2%} |"
        )
    return "\n".join(lines)


# --- Scenarios -----------------------------------------------------------------------------


def search(args: argparse.Namespace) -> None:
    key = state()["key"]
    ensure_search_corpus(args, key)
    jtl = RESULTS / f"{args.label}-search.jtl"
    RESULTS.mkdir(exist_ok=True)
    run_jmeter(
        "search.jmx",
        jtl,
        {
            "host": args.host,
            "port": args.port,
            "key": key,
            "users": args.users,
            "duration": args.duration,
            "rampup": min(10, args.duration // 4),
        },
    )
    stats = summarise(jtl)
    print("\n" + table(stats))
    save(
        args.label,
        "search",
        {
            "scenario": "search",
            "users": args.users,
            "duration_s": args.duration,
            "corpus": args.corpus,
            "stats": stats,
        },
    )


def ingest(args: argparse.Namespace) -> None:
    key = state()["key"]
    # Fresh documents every run (a new seed): identical content would be refused as a duplicate
    seed = int(time.time())
    folder = WORK / f"ingest-{seed}"
    folder.mkdir(parents=True)
    rng = corpus.random.Random(seed)
    paths = []
    for i in range(args.count):
        name, text = corpus.document(i, rng)
        path = folder / f"{seed}-{name}"
        path.write_text(f"{text}\n\nRun {seed}, document {i}.\n", encoding="utf-8", newline="\n")
        paths.append(path)
    files_csv = folder / "files.csv"
    files_csv.write_text("".join(f"{p.as_posix()}\n" for p in paths), encoding="utf-8")
    before = {d["id"] for d in documents(args, key, "ready")}

    jtl = RESULTS / f"{args.label}-ingest.jtl"
    RESULTS.mkdir(exist_ok=True)
    started = time.monotonic()
    run_jmeter(
        "ingest.jmx",
        jtl,
        {
            "host": args.host,
            "port": args.port,
            "key": key,
            "users": args.users,
            "files": files_csv.as_posix(),
        },
    )
    uploaded = time.monotonic() - started
    waited = wait_until_indexed(args, key)
    total = time.monotonic() - started
    new = [d for d in documents(args, key, "ready") if d["id"] not in before]
    failed = documents(args, key, "failed")
    chunks = sum(d["chunk_count"] for d in new)
    stats = summarise(jtl)
    indexing = {
        "documents": len(new),
        "chunks": chunks,
        "failed": len(failed),
        "upload_seconds": round(uploaded, 1),
        "seconds_until_all_indexed": round(total, 1),
        "documents_per_s": round(len(new) / total, 1),
        "chunks_per_s": round(chunks / total, 1),
        "waited_after_uploads_s": round(waited, 1),
    }
    print("\n" + table(stats))
    print(
        f"\nIndexed {len(new)} documents ({chunks} chunks) in {total:.1f} s: "
        f"{indexing['documents_per_s']} documents/s, {indexing['chunks_per_s']} chunks/s; "
        f"{len(failed)} failed"
    )
    save(
        args.label,
        "ingest",
        {
            "scenario": "ingest",
            "users": args.users,
            "count": args.count,
            "stats": stats,
            "indexing": indexing,
        },
    )
    shutil.rmtree(folder, ignore_errors=True)


def compare(args: argparse.Namespace) -> None:
    lines = ["| Scenario | Metric | Before | After | Change |", "|---|---|---:|---:|---:|"]

    def row(scenario: str, metric: str, a: float, b: float, lower_is_better: bool) -> None:
        if not a:
            lines.append(f"| {scenario} | {metric} | {a} | {b} | {'same' if a == b else 'new'} |")
            return
        change = (b - a) / a
        better = change < 0 if lower_is_better else change > 0
        mark = "**" if better else ""
        lines.append(f"| {scenario} | {metric} | {a} | {b} | {mark}{change:+.0%}{mark} |")

    for scenario in ("search", "ingest"):
        pa, pb = (
            RESULTS / f"{args.before}-{scenario}.json",
            RESULTS / f"{args.after}-{scenario}.json",
        )
        if not (pa.exists() and pb.exists()):
            continue
        a, b = json.loads(pa.read_text()), json.loads(pb.read_text())
        sa, sb = a["stats"]["all"], b["stats"]["all"]
        name = "Upload" if scenario == "ingest" else "Search"
        row(name, "requests/s", sa["throughput_per_s"], sb["throughput_per_s"], False)
        for p in ("p50_ms", "p95_ms", "p99_ms"):
            row(name, p.replace("_ms", " (ms)"), sa[p], sb[p], True)
        row(name, "errors", sa["error_rate"], sb["error_rate"], True)
        if scenario == "ingest":
            ia, ib = a["indexing"], b["indexing"]
            row("Indexing", "documents/s", ia["documents_per_s"], ib["documents_per_s"], False)
            row("Indexing", "chunks/s", ia["chunks_per_s"], ib["chunks_per_s"], False)
            row(
                "Indexing",
                "seconds until all indexed",
                ia["seconds_until_all_indexed"],
                ib["seconds_until_all_indexed"],
                True,
            )
    print("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description="OpsPilot load tests (JMeter)")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8000)
    commands = parser.add_subparsers(dest="command", required=True)
    s = commands.add_parser("setup")
    s.add_argument("--admin-token")
    q = commands.add_parser("search")
    q.add_argument("--users", type=int, default=20)
    q.add_argument("--duration", type=int, default=60)
    q.add_argument("--corpus", type=int, default=400, help="Documents to search over")
    q.add_argument("--label", default="run")
    i = commands.add_parser("ingest")
    i.add_argument("--count", type=int, default=300)
    i.add_argument("--users", type=int, default=8)
    i.add_argument("--label", default="run")
    c = commands.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    args = parser.parse_args()
    {"setup": setup, "search": search, "ingest": ingest, "compare": compare}[args.command](args)


if __name__ == "__main__":
    main()
