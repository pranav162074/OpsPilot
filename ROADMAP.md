# OpsPilot roadmap

The plan OpsPilot is built against: one branch at a time, each with tests, a pull request, green CI and a merge. Early branches combined several planned ones, so the table maps each planned branch to the pull request that delivered it, and lists what is still missing.

✅ done · 🟡 partly done · 🔨 in progress · ⬜ not started

## Phase 1: Foundation

| # | Planned branch | Status | Delivered in | Still missing |
|---|---|---|---|---|
| 1 | `chore/project-setup` | ✅ | #1; object storage in Compose came with `feat/sources-storage` (RustFS) | |
| 2 | `feat/workspaces-auth` | ✅ | #2 `feat/workspaces-auth` | |

## Phase 2: The RAG core

| # | Planned branch | Status | Delivered in | Still missing |
|---|---|---|---|---|
| 3 | `feat/ingestion-pipeline` | ✅ | #3 `feat/document-ingestion`: upload, Celery jobs with retries, status API, content-hash dedupe; `feat/sources-storage`: incremental GitHub sync (signed push webhooks + catch-up), originals in S3 (RustFS locally: MinIO stopped publishing images), dead-letter queue | |
| 4 | `feat/chunking-embeddings` | ✅ | #3, #4: heading-aware chunking, batched embeddings, HNSW index, re-indexing only stale documents; `feat/sources-storage`: code chunked by function (Python `ast`, brace languages, Ruby) | |
| 5 | `feat/hybrid-retrieval` | ✅ | #4 `feat/hybrid-search`: full-text + vector search, RRF, metadata filters, query-embedding cache; #10 `feat/answer-quality`: local cross-encoder re-ranker | |
| 6 | `feat/retrieval-evals` | ✅ | #4, #5: question set, hit@k and MRR, comparison table in the README; #10 `feat/answer-quality`: quality gate in CI | |
| 7 | `feat/grounded-answers` | ✅ | #5: answers citing passages, citations verified, reviewer pass, token counts; #10 `feat/answer-quality`: SSE streaming, layered prompt-injection defences, cost tracking and budgets, answer evaluation with an LLM faithfulness judge | |

## Phase 3: The incident agent

| # | Planned branch | Status | Delivered in | Still missing |
|---|---|---|---|---|
| 8 | `feat/telemetry-tools` | ✅ | #8 `feat/telemetry-tools`: Prometheus, Loki, GitHub and deploy tools for the agent (and API, MCP); encrypted tokens, SSRF protection; Kuturl, Prometheus, Alertmanager, Loki and Alloy in Compose; the incident simulator with recorded ground truth | |
| 9 | `feat/investigation-agent` | ✅ | #5 `feat/investigation-agent`: LangGraph agent, step limit, timeout, saved traces, background runs; #9 `feat/agent-v2`: plan → parallel evidence → hypotheses → verify flow, token budget, resumable runs, human approval of proposed actions (signed actions webhook) | |
| 10 | `feat/incident-lifecycle` | ✅ | #6 `feat/incidents`: open → acknowledged → resolved, Alertmanager webhook, automatic investigations, timeline; #9 `feat/agent-v2`: drafted, edited and published postmortems | |
| 11 | `feat/mcp-server` | ✅ | #7 `feat/mcp-server` | |

## Phase 4: Production-grade

| # | Planned branch | Status |
|---|---|---|
| 12 | `feat/observability`: OpenTelemetry traces, Prometheus metrics (latency, tokens, cost, retrieval hit rate), Grafana dashboards in code | ✅ |
| 13 | `feat/web-ui`: Next.js dashboard (streamed chat, incident view, citations) with Playwright tests | ✅ |
| 14 | `perf/load-testing`: JMeter tests for ingestion and querying, optimisations with before/after numbers | ✅ |
| 15 | `feat/kubernetes`: multi-stage images, manifests, worker autoscaling, kind smoke test in CI | ✅ |
| 16 | `feat/aws-terraform`: VPC, compute, S3, ECR, IAM, secrets; deploys via GitHub OIDC; teardown script | ✅ |
| 17 | `docs/results`: architecture diagram, results tables, demo video | ✅ |

## Next, in order

1. ✅ **#8 `feat/telemetry-tools`.** The agent needs real metrics, logs and deploys to investigate, and Kuturl plus the incident simulator give staged incidents with known causes to measure it against.
2. ✅ **#9 `feat/agent-v2`.** The rest of the planned agent: the plan → evidence → hypotheses → verify flow, token budget, resumable runs, human approval before actions, and draft postmortems (#10's gap).
3. ✅ **`feat/answer-quality`.** The rest of #5–#7: re-ranker, CI evaluation gate, SSE streaming, prompt-injection defences, cost tracking, faithfulness evaluation.
4. ✅ **`feat/sources-storage`.** The rest of #3–#4: GitHub connector, S3/MinIO storage, dead-letter queue, code chunking.
5. ✅ **#12 `feat/observability`.** Prometheus metrics for the API, the model, the agent, retrieval and the worker; OpenTelemetry traces from request to worker; the Grafana dashboard and alert rules as code, checked in CI.
6. ✅ **#13 `feat/web-ui`.** The Next.js dashboard: streamed investigations, incidents with their answers and timelines, approving proposed actions; Playwright tests in CI.
7. ✅ **#14 `perf/load-testing`.** JMeter plans for search and ingestion, profiling under load, and fixes measured before and after: indexing 2× faster, search +11%.
8. ✅ **#15 `feat/kubernetes`.** Images for the API/worker and the dashboard, Kustomize manifests (autoscaling on CPU, or on the queue with KEDA; disruption budgets; network policies; restricted pod security), and a kind cluster in CI with an end-to-end smoke test.
9. ✅ **#16 `feat/aws-terraform`.** A demo environment on AWS in Terraform: VPC without a NAT gateway, k3s on one EC2 machine running the same manifests, RDS PostgreSQL with pgvector (RDS-managed password), S3, ECR, least-privilege IAM; deploys from GitHub through OIDC with no stored keys; a teardown script that checks nothing is left. Tested against a mock AWS in CI.
10. ✅ **#17 `docs/results`.** The README opens with what OpsPilot does, a recorded demo and every measured result in one place, with what hasn't been measured yet. [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) has the architecture, one alert followed end to end, and the design decisions with their trade-offs.

## Ground rules

- Every branch ships with tests; CI runs against real Postgres, pgvector and Redis.
- LLM calls are mocked in CI. Evaluations against the real model run by hand, and their reports are committed.
- No number goes in the README until it has been measured.
- AWS resources exist only for a demo, then are destroyed.
