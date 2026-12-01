"""A corpus of realistic runbooks for load tests: N markdown documents, deterministic.

Each is a few kilobytes in the shape real runbooks have (symptoms, error codes, commands,
escalation), about one of a few dozen services, so searches hit some documents hard and
others not at all, as in real use.

    uv run python ../loadtest/corpus.py --count 400 --out ../loadtest/corpus
"""

import argparse
import random
from pathlib import Path

SERVICES = [
    "checkout",
    "payments-api",
    "auth",
    "search",
    "inventory",
    "notifications",
    "ledger",
    "orders",
    "shipping",
    "pricing",
    "catalog",
    "recommendations",
    "billing",
    "gateway",
    "kafka",
    "postgres",
    "redis",
    "elasticsearch",
    "cdn",
    "dns",
    "k8s-ingress",
    "vault",
    "scheduler",
    "reporting",
    "fraud",
    "sessions",
    "media",
    "email",
    "sms",
    "webhooks",
]
SYMPTOMS = [
    ("5xx rate above {n}%", "HTTP 5xx responses rose above {n}% of traffic"),
    ("p99 latency above {n}00 ms", "the slowest 1% of requests take longer than {n}00 ms"),
    ("consumer lag above {n}0k", "consumers fall behind by more than {n}0,000 messages"),
    ("connection pool exhausted", "requests wait for a database connection and time out"),
    ("memory above {n}0%", "resident memory is over {n}0% of the limit"),
    ("disk {n}0% full", "the data volume is {n}0% full and growing"),
    ("certificate expires in {n} days", "the TLS certificate expires in {n} days"),
    ("pods in CrashLoopBackOff", "pods restart repeatedly and never become ready"),
    ("replication lag above {n} s", "replicas are more than {n} seconds behind the primary"),
]
ERRORS = [
    "ERR_POOL_TIMEOUT",
    "ECONNRESET",
    "OOMKilled",
    "ETIMEDOUT",
    "ERR_TLS_CERT",
    "LEADER_NOT_AVAILABLE",
    "ERR_RATE_LIMITED",
    "SQLSTATE 53300",
    "ENOSPC",
    "ERR_DEADLOCK",
]
TRIGGERS = ["a config push", "a failover", "a traffic spike", "a node drain"]
COMMANDS = [
    "kubectl -n {svc} rollout undo deployment/{svc}",
    "kubectl -n {svc} get pods -l app={svc} -o wide",
    "kubectl -n {svc} logs deploy/{svc} --since=15m | grep -i error",
    'psql -c "SELECT pid, state, now() - xact_start FROM pg_stat_activity'
    ' ORDER BY 3 DESC LIMIT 10"',
    "redis-cli INFO memory | grep used_memory_human",
    "kafka-consumer-groups --describe --group {svc}-consumers",
    "curl -s https://{svc}.internal/health/ready",
    "df -h /var/lib/{svc}",
]


def document(i: int, rng: random.Random) -> tuple[str, str]:
    svc = rng.choice(SERVICES)
    title_s, detail = rng.choice(SYMPTOMS)
    n = rng.randint(2, 9)
    title = f"{svc}: {title_s.format(n=n)} (runbook {i:04d})"
    error = rng.choice(ERRORS)
    lines = [
        f"# {title}",
        "",
        f"Owner: team-{svc}. Severity: {rng.choice(['critical', 'high', 'medium'])}.",
        "",
        "## Symptoms",
        "",
        f"The alert fires when {detail.format(n=n)} for five minutes. Dashboards show the "
        f"{svc} error budget burning {rng.randint(2, 20)}x faster than normal, "
        f"and logs carry {error}.",
        "",
        "## Likely causes",
        "",
    ]
    for _ in range(rng.randint(3, 6)):
        other = rng.choice(SERVICES)
        lines.append(
            f"- A recent deploy of {other} changed timeouts or connection settings; "
            f"compare with the last good release and check {rng.choice(ERRORS)} in its logs."
        )
    lines += ["", "## Diagnose", ""]
    for step in range(rng.randint(3, 6)):
        cmd = rng.choice(COMMANDS).format(svc=svc)
        lines += [f"{step + 1}. Run `{cmd}` and look for {rng.choice(ERRORS)}.", ""]
    lines += [
        "## Mitigate",
        "",
        f"Roll back {svc} if a deploy is the trigger; otherwise scale it out by "
        f"{rng.randint(2, 4)}x and shed non-critical traffic. If {error} persists for "
        f"{rng.randint(10, 30)} minutes, page the {svc} on-call secondary.",
        "",
        "```bash",
        rng.choice(COMMANDS).format(svc=svc),
        "```",
        "",
        "## Escalation",
        "",
        f"After {rng.randint(15, 45)} minutes without improvement, escalate to #{svc}-oncall and "
        f"open an incident with severity {rng.choice(['SEV1', 'SEV2'])}.",
        "",
    ]
    # Pad some documents to several chunks, as long runbooks are
    for k in range(rng.randint(0, 4)):
        lines += [
            f"## Notes {k + 1}",
            "",
            " ".join(
                f"During incident {rng.randint(100, 999)} the {rng.choice(SERVICES)} team saw "
                f"{rng.choice(ERRORS)} after {rng.choice(TRIGGERS)}."
                for _ in range(rng.randint(4, 9))
            ),
            "",
        ]
    return f"runbook-{i:04d}-{svc}.md", "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--count", type=int, default=400)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "corpus")
    args = parser.parse_args()
    # Test data, not secrets: a seeded generator is the point
    rng = random.Random(args.seed)  # noqa: S311
    args.out.mkdir(parents=True, exist_ok=True)
    for i in range(args.count):
        name, text = document(i, rng)
        (args.out / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {args.count} documents to {args.out}")


if __name__ == "__main__":
    main()
