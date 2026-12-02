"""End-to-end smoke test of a deployed OpsPilot: the API, the worker, Postgres and Redis
working together. Standard library only, so it runs anywhere Python does (CI, a laptop,
a debug pod).

    python deploy/smoke.py --api http://localhost:8000 --admin-token ... [--web http://localhost:3100]

1. The API is ready (Postgres and Redis reachable)
2. An admin creates a workspace; its key works
3. A runbook is uploaded, and the worker indexes it (the queue, the worker and the
   database all work, across pods)
4. Searching finds it, by keyword and by meaning
5. /metrics answers only with the metrics token (when given)
6. The web dashboard serves its sign-in page (when given)

Exits non-zero with the step that failed.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, NoReturn

RUNBOOK = """# Payments: ERR_POOL_TIMEOUT

When checkout logs ERR_POOL_TIMEOUT, the Postgres connection pool is exhausted.

## Mitigate

Check pg_stat_activity for long transactions and kill the oldest idle-in-transaction session.
"""


def call(
    method: str, url: str, *, headers: dict[str, str] | None = None, body: bytes | None = None
) -> tuple[int, bytes]:
    if not url.startswith(("http://", "https://")):
        fail(f"not an http(s) URL: {url}")
    # The URL is the one given on the command line, checked above to be http(s)
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            return response.status, response.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def as_json(raw: bytes) -> Any:
    return json.loads(raw.decode() or "null")


def step(name: str) -> None:
    print(f"- {name}", flush=True)


def fail(message: str) -> NoReturn:
    print(f"FAILED: {message}", file=sys.stderr)
    sys.exit(1)


def wait_ready(api: str, seconds: int) -> None:
    deadline = time.monotonic() + seconds
    last = ""
    while time.monotonic() < deadline:
        try:
            status, raw = call("GET", f"{api}/health/ready")
            if status == 200:
                return
            last = raw.decode()[:300]
        except (urllib.error.URLError, ConnectionError) as err:
            last = str(err)
        time.sleep(2)
    fail(f"API not ready after {seconds} s: {last}")


def multipart(filename: str, content: str, fields: dict[str, str]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, v in fields.items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/markdown\r\n\r\n{content}\r\n".encode()
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke test a deployed OpsPilot")
    parser.add_argument("--api", required=True)
    parser.add_argument("--admin-token", required=True)
    parser.add_argument("--metrics-token")
    parser.add_argument("--web")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    api = args.api.rstrip("/")

    step("API ready")
    wait_ready(api, args.timeout)

    step("Create a workspace")
    status, raw = call(
        "POST",
        f"{api}/v1/workspaces",
        headers={"X-Admin-Token": args.admin_token, "Content-Type": "application/json"},
        body=json.dumps({"name": f"Smoke {time.strftime('%H:%M:%S')}"}).encode(),
    )
    if status != 201:
        fail(f"creating a workspace: HTTP {status} {raw[:300]!r}")
    key = as_json(raw)["api_key"]["key"]
    auth = {"Authorization": f"Bearer {key}"}

    step("Upload a runbook")
    body, content_type = multipart(
        "pool.md", f"{RUNBOOK}\nRun {uuid.uuid4().hex}\n", {"source_type": "runbook"}
    )
    status, raw = call(
        "POST", f"{api}/v1/documents", headers={**auth, "Content-Type": content_type}, body=body
    )
    if status != 202:
        fail(f"upload: HTTP {status} {raw[:300]!r}")
    document = as_json(raw)["id"]

    step("The worker indexes it")
    deadline = time.monotonic() + args.timeout
    while True:
        status, raw = call("GET", f"{api}/v1/documents/{document}", headers=auth)
        state = as_json(raw).get("status") if status == 200 else None
        if state == "ready":
            break
        if state == "failed":
            fail(f"indexing failed: {as_json(raw).get('error')}")
        if time.monotonic() > deadline:
            fail(f"not indexed after {args.timeout} s (status {state}): is the worker running?")
        time.sleep(2)

    for mode, query in (("keyword", "ERR_POOL_TIMEOUT"), ("hybrid", "connection pool exhausted")):
        step(f"Search ({mode}) finds it")
        status, raw = call(
            "POST",
            f"{api}/v1/search",
            headers={**auth, "Content-Type": "application/json"},
            body=json.dumps({"query": query, "mode": mode, "limit": 3}).encode(),
        )
        results = as_json(raw).get("results", []) if status == 200 else []
        if not any(r.get("document_id") == document for r in results):
            found = f"HTTP {status}, {len(results)} results"
            fail(f"{mode} search for {query!r}: {found}, not the runbook")

    if args.metrics_token:
        step("Metrics need the token")
        if call("GET", f"{api}/metrics")[0] != 401:
            fail("/metrics answered without the token")
        status, raw = call(
            "GET", f"{api}/metrics", headers={"Authorization": f"Bearer {args.metrics_token}"}
        )
        if status != 200 or b"opspilot_http_requests_total" not in raw:
            fail(f"/metrics with the token: HTTP {status}")

    if args.web:
        step("The dashboard serves its sign-in page")
        status, raw = call("GET", f"{args.web.rstrip('/')}/login")
        if status != 200 or b"API key" not in raw:
            fail(f"dashboard /login: HTTP {status}")

    print("Smoke test passed")


if __name__ == "__main__":
    main()
