# Load test results

Search (`POST /v1/search`) and ingestion (`POST /v1/documents` plus the worker that indexes
uploads), under load, with Apache JMeter 5.6.3. What was measured, what was slow, what was
changed, and what it bought.

## Setup

| | |
|---|---|
| Machine | 2 vCPU (Intel Xeon), shared by everything below |
| API | 1 uvicorn process (`uv run uvicorn opspilot.main:app`) |
| Worker | Celery, prefork, 2 processes |
| Database | PostgreSQL 16, pgvector 0.8.1, on the same machine |
| Embeddings | `hashing` (local, free): no network call, so the numbers are OpsPilot's own |
| Load generator | JMeter, on the same machine |

Everything shares two cores, JMeter included, so the absolute numbers are low. A real
deployment puts the database on its own machine. The before/after comparisons are what
count: same machine, same data, same load, minutes apart.

**Search:** 20 concurrent users for 60 s, each sending queries from
[`queries.csv`](queries.csv) back to back (no think time): 20 queries over hybrid, vector
and keyword search, `limit` 5, no re-ranking. The workspace holds 400 generated runbooks
([`corpus.py`](corpus.py)), about 3,200 chunks.

**Ingestion:** 8 concurrent clients upload 300 fresh runbooks (about 2,400 chunks), each
once. Measured: upload latency (JMeter) and time until the worker has indexed all of them
(`run.py` polls the API).

## Method

The old code (`main`) and the new code ran **alternately on the same database**:
old, new, old, new, restarting the API and worker in between. The first old/new pair is
in `results/before-*` and `results/after-*`, the second in `results/before2-*` and
`results/after2-*`.

The first old run was right after the corpus had been indexed, with cold caches. It was the
slowest run by far (131 searches/s, p95 276 ms), which would flatter the change, so the
numbers below are from the **second pair**: both warm.

A first attempt at this comparison was wrong. An ingestion test ran between the "before"
and "after" searches and added 2,400 chunks, so the "after" vector searches scanned a
bigger index, and the change looked like a 2× regression. Each search pair now runs before
any ingestion.

## Results

| Scenario | Metric | Before | After | Change |
|---|---|---:|---:|---:|
| Search | requests/s | 168.3 | 187.2 | **+11%** |
| Search | p50 (ms) | 110 | 98 | **−11%** |
| Search | p95 (ms) | 160 | 153 | **−4%** |
| Search | p99 (ms) | 217 | 242 | +12% |
| Search | errors | 0 | 0 | |
| Upload | p95 (ms) | 83.3 | 75.1 | **−10%** |
| Upload | p99 (ms) | 115.2 | 89.0 | **−23%** |
| Indexing | documents/s | 19.3 | 40.0 | **+107%** |
| Indexing | chunks/s | 157 | 329 | **+109%** |
| Indexing | 300 documents, upload to all indexed | 15.5 s | 7.5 s | **−52%** |

The other pair agrees on ingestion (21.0 → 43.0 documents/s). Search's p99 is noisy on a
shared 2-core machine: it got worse in this pair and better in the other. Read it as
unchanged.

## What was slow, and what changed

Found with `py-spy` on the running processes under load, not guessed.

### Ingestion: a new database connection for every step of every document (2× faster)

Each Celery task ran its async code with `asyncio.run()`, which makes a new event loop. An
engine's connections belong to a loop, so each task also built a new engine without a
pool. As a result, every database session opened a new Postgres connection (TCP, TLS,
authentication, then closed), and indexing one document takes three or four sessions: claim
it, read its text, write its chunks.

Each worker process now keeps one event loop and one pooled engine for its whole life
(`_Runtime` in [`worker.py`](../backend/src/opspilot/worker.py)). They're kept per thread
and checked against the process id: a prefork child builds its own after the fork,
because a loop or connection inherited across `fork()` must never be used. The engine is
disposed when the worker process shuts down. A test checks that two tasks get the same
connection back from the pool, and that a new process id gets a new runtime.

### Search: less to load, fewer round trips, a cheaper middleware (+11% throughput, −11% p50)

- **Results loaded entire rows they didn't use.** The final query fetched full `Chunk` and
  `Document` rows: each chunk's embedding (parsed from Postgres's text form into a
  Python list of floats, which showed in the profile as `Vector._from_text`), its search
  vector, and the **whole text of each document** a result came from, to show a title and
  one chunk. Those three columns are now deferred.
- **Hybrid search made two trips for its candidates.** The vector and keyword candidate
  queries are now one statement: `UNION ALL` of the two, each still ordered and limited on
  its own, so each keeps its index (HNSW, GIN). The two `SET LOCAL`s for the HNSW scan are
  one `SELECT set_config(...)`. A hybrid search went from 5 statements to 3.
- **The request-id middleware** was Starlette's `BaseHTTPMiddleware`, which runs the rest of
  the app in a separate task and pipes the response through a memory stream, on every
  request. It's plain ASGI now, like the metrics middleware.

The retrieval evaluation (`python -m opspilot.evals.retrieval --check`) still passes every
threshold, so ranking is unchanged.

### What didn't help: a bigger connection pool

The pool was 5 + 10 overflow, hard-coded. It's now configurable (`DB_POOL_SIZE` 10,
`DB_MAX_OVERFLOW` 20), but on this machine the larger pool made no difference. With 15
connections and with 30, vector searches took the same time under load: the limit is
Postgres's CPU (an HNSW scan is about 13 ms of it), not waiting for a connection. On a
database with cores to spare, the larger default lets more searches run at once.

### Where the time goes now

In the search profile, the API process is mostly waiting: the event loop is idle about
10% of the time, and its CPU use is around 30%. The rest of the request time is Postgres
running the vector scan and the keyword ranking (`ts_rank_cd` over every matching chunk).
More search throughput now means more database CPU, or a cheaper scan (a lower
`hnsw.ef_search`, at some cost in recall, which the evaluation would show).

## Not calling paid APIs

Load tests must run with `EMBEDDING_PROVIDER=hashing` and `LLM_PROVIDER=none`. The first
runs here didn't. The API read `EMBEDDING_PROVIDER=gemini` from a `.env` file, so documents
were embedded through Google's API. Under a burst of 700 uploads it rate-limited, the
retries ran out, and 633 documents went to the dead-letter queue. That's a real finding
about bursts (ingestion backs off, but a 700-document burst outlasts its 3 attempts), but it
isn't something to measure on a paid API. The commands in the README set both variables
explicitly, and environment variables take precedence over `.env`.

## Running it

From `backend/`, with JMeter installed (`JMETER_HOME`), and the API and worker started
with the variables above:

```bash
uv run python ../loadtest/run.py setup --admin-token <ADMIN_TOKEN>
uv run python ../loadtest/run.py search --users 20 --duration 60 --label before
uv run python ../loadtest/run.py ingest --count 300 --users 8 --label before
# change something, restart the API and worker
uv run python ../loadtest/run.py search --users 20 --duration 60 --label after
uv run python ../loadtest/run.py ingest --count 300 --users 8 --label after
uv run python ../loadtest/run.py compare before after
```

Each run writes `results/<label>-<scenario>.json` (the summary) and a `.jtl` (every
sample, for JMeter's HTML report: `jmeter -g results/after-search.jtl -o report`).
