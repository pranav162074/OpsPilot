"""The worker's metrics and traces: a span and a duration per task, its own /metrics port.

Celery runs tasks in a different process from the API, so the worker serves its own metrics
(WORKER_METRICS_PORT, default 9101). With the solo pool (Windows) or threads that's one
process and it just works. A prefork pool forks children, each with its own counters: set
PROMETHEUS_MULTIPROC_DIR to an empty directory and the children write their metrics there,
and the server adds them up.
"""

import logging
import os
from time import perf_counter
from typing import Any

from celery.signals import task_postrun, task_prerun, worker_init, worker_process_init
from prometheus_client import REGISTRY, CollectorRegistry, multiprocess, start_http_server

from opspilot.config import get_settings
from opspilot.observability import metrics
from opspilot.observability.tracing import configure_tracing

logger = logging.getLogger(__name__)

# Task id -> when it started. Celery runs the pre- and post-run signals in the process (and
# thread) that runs the task, so a plain dict is enough
_started: dict[str, float] = {}

# Celery's states, as the outcome label
_OUTCOMES = {"SUCCESS": "success", "RETRY": "retry", "FAILURE": "failure"}


def _is_prefork(worker: Any) -> bool:
    pool = getattr(worker, "pool_cls", "")
    name = pool if isinstance(pool, str) else getattr(pool, "__module__", "")
    return "prefork" in str(name)


def _setup_tracing() -> None:
    # Includes Celery's instrumentation: a span per task, continuing the trace of the
    # request that queued it
    configure_tracing(get_settings(), "worker")


def serve_metrics(port: int, host: str) -> None:
    registry: CollectorRegistry = REGISTRY
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)  # type: ignore[no-untyped-call]
    start_http_server(port, addr=host, registry=registry)
    logger.info("Worker metrics on http://%s:%s/metrics", host, port)


@worker_init.connect
def _on_worker_init(sender: Any = None, **_: Any) -> None:
    settings = get_settings()
    if settings.metrics_enabled and settings.worker_metrics_port:
        try:
            serve_metrics(settings.worker_metrics_port, settings.worker_metrics_host)
        except OSError:
            # A second worker on the same machine: it still works, just isn't scraped
            logger.warning("Worker metrics port %s is taken", settings.worker_metrics_port)
    # Forked children set tracing up themselves: the exporter's thread doesn't survive fork
    if not _is_prefork(sender):
        _setup_tracing()


@worker_process_init.connect
def _on_worker_process_init(**_: Any) -> None:
    _setup_tracing()


@task_prerun.connect
def _on_task_start(task_id: str | None = None, **_: Any) -> None:
    if task_id:
        _started[task_id] = perf_counter()


@task_postrun.connect
def _on_task_end(
    task_id: str | None = None, task: Any = None, state: str | None = None, **_: Any
) -> None:
    started = _started.pop(task_id or "", None)
    name = str(getattr(task, "name", "unknown"))
    metrics.TASKS.labels(task=name, outcome=_OUTCOMES.get(state or "", "failure")).inc()
    if started is not None:
        metrics.TASK_DURATION.labels(task=name).observe(perf_counter() - started)
