# OpsPilot: how it's built

The [README](../README.md) says what each part does and how to use it. This page shows how
the parts fit together, follows a request through them, and lists the decisions that shaped
them, with why.

## The parts

```mermaid
flowchart LR
  subgraph clients[Who asks]
    web[Dashboard<br/>Next.js]
    mcp[Claude, Cursor...<br/>MCP clients]
    am[Alertmanager,<br/>other monitoring]
    ci[CI: deploy events]
  end

  subgraph api[API: FastAPI]
    routes[REST + SSE<br/>/v1/...]
    mcpsrv[MCP server<br/>/mcp]
    agent[Agent<br/>LangGraph: react or plan]
    search[Hybrid search<br/>+ cross-encoder]
  end

  subgraph workers[Workers: Celery]
    ingest[Ingestion:<br/>chunk, embed, index]
    sync[GitHub sync]
    sweep[Scheduled sweeps<br/>beat]
  end

  subgraph data[State]
    pg[(PostgreSQL<br/>+ pgvector)]
    redis[(Redis<br/>broker, rate limits,<br/>embedding cache)]
    s3[(S3 / RustFS<br/>original files)]
  end

  subgraph outside[The system on call for]
    prom[Prometheus]
    loki[Loki]
    gh[GitHub]
  end

  llm{{Gemini<br/>model + embeddings}}

  web -->|server-side, with the key| routes
  mcp --> mcpsrv
  am -->|webhook| routes
  ci --> routes
  routes --> agent
  mcpsrv --> search
  agent --> search
  agent -->|PromQL, LogQL, commits| outside
  agent --> llm
  search --> pg
  routes -->|enqueue| redis
  redis --> workers
  ingest --> llm
  ingest --> pg
  ingest --> s3
  sync --> gh
  routes --> pg
```

One codebase, two processes: the API (FastAPI, async) and the workers (Celery), which share
the models and the database layer. The agent runs in both: in the API when someone asks (its
steps stream to them), in a worker when an alert opens an incident. The dashboard is a separate Next.js app that calls the
API from its server, so the API key never reaches the browser.

## Following one alert

What happens between Prometheus noticing a problem and a person approving a fix:

```mermaid
sequenceDiagram
  participant P as Prometheus
  participant A as Alertmanager
  participant O as OpsPilot API
  participant G as Agent
  participant T as Telemetry (Prometheus, Loki, GitHub)
  participant K as Knowledge base
  participant M as Model
  participant H as On-call engineer

  P->>A: checkout 5xx above 5%
  A->>O: POST /v1/alerts (Alertmanager's format)
  O->>O: open an incident (deduplicated by fingerprint)
  O->>G: high or above (AUTO_INVESTIGATE_SEVERITY): queue an investigation for a worker
  G->>M: decide what to check
  G->>T: recent deploys, error rate, error logs
  G->>K: search runbooks and postmortems
  G->>M: draft an answer citing each source
  G->>M: check the draft against its sources
  G-->>O: answer, citations, proposed actions (risk-rated)
  O-->>H: dashboard: streamed steps, the answer, sources
  H->>O: approve the rollback (or reject)
  H->>O: resolve
  O->>M: draft the postmortem from the timeline
  O->>K: publish it: indexed, found by the next investigation
```

## Retrieval

```mermaid
flowchart LR
  q[question] --> emb[embed<br/>cached in Redis]
  q --> kw[keyword<br/>Postgres full-text]
  emb --> vec[vector<br/>pgvector HNSW]
  vec --> rrf[reciprocal rank fusion]
  kw --> rrf
  rrf -->|top 20| ce[cross-encoder re-rank<br/>local, ONNX]
  ce --> out[passages with<br/>document, heading, scores]
```

Vector and keyword candidates come back in one `UNION ALL` statement, each still on its own
index (load testing found the extra round trip). Keyword search alone is perfect on exact
identifiers and misses paraphrases; vectors catch paraphrases; fusion keeps both; the
re-ranker fixes the order. [Results](../README.md#results) has the numbers.

## Decisions, and why

| Decision | Why | What it costs |
| --- | --- | --- |
| **Postgres with pgvector, not a vector database** | Documents, chunks, incidents and usage live in one transactional store; a chunk and its embedding can't drift apart; one thing to back up and run | Vector search shares Postgres's CPU (load testing: ~13 ms per HNSW scan was the ceiling on 2 cores) |
| **Hybrid search with a local re-ranker** | Runbooks are full of exact identifiers (`ERR_POOL_TIMEOUT`) that embeddings blur, and paraphrased questions that keywords miss | A cross-encoder pass per query (milliseconds, on CPU) |
| **Every claim cites a source, and the draft is checked against them** | An on-call answer that sounds right and isn't is worse than none. Invalid citations are removed and counted | A second model call per answer |
| **Actions are proposed, never run** | The agent can be wrong, or be steered by text in a document (prompt injection). A person approves; a command no source mentions needs explicit confirmation | A human in the loop, by design |
| **Celery workers with late acknowledgement** | Ingestion and syncs survive a worker being killed: the task is redelivered; a sweep re-queues anything stuck | Tasks must be idempotent (they are: content hashes, upserts) |
| **API keys per workspace, roles per key** | Machine callers (Alertmanager, CI, MCP clients) are the main users; keys are hashed, shown once, scoped to one workspace | No user accounts or SSO |
| **Offline embedder and mocked model in CI** | Tests and the retrieval quality gate are deterministic, need no key, and never spend money | The real model's quality is measured by hand (the answer evaluation) |
| **One machine with k3s on AWS, not EKS** | The same manifests CI tests in kind; about $1.40 a day; no NAT gateway or load balancer | No high availability; a demo, destroyed after |

## Where things are

| Path | What |
| --- | --- |
| `backend/src/opspilot/api` | Routes: workspaces, documents, search, investigations, incidents, alerts, integrations |
| `backend/src/opspilot/agent` | The LangGraph agent: tools, planner, prompts, the runner that streams and resumes |
| `backend/src/opspilot/search` | Hybrid search, fusion, re-ranking |
| `backend/src/opspilot/ingestion`, `sources`, `storage` | Chunking (headings; code by function), embeddings, GitHub sync, S3 |
| `backend/src/opspilot/telemetry` | Prometheus, Loki and GitHub clients the agent's tools use |
| `backend/src/opspilot/mcp_server` | The MCP server |
| `backend/src/opspilot/observability` | OpsPilot's own metrics and traces |
| `backend/evals` | The retrieval and answer evaluations: corpus, questions, thresholds |
| `web/` | The dashboard; `web/e2e` its browser tests and the demo recording |
| `loadtest/` | JMeter plans, the runner, results |
| `deploy/k8s`, `deploy/aws` | Kubernetes manifests; Terraform for AWS |
| `demo/` | Kuturl and the incident simulator: a system to be on call for |
| `observability/` | Grafana dashboard and alert rules for OpsPilot itself |
