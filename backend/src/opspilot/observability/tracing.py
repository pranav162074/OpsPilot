"""OpenTelemetry traces: one trace per request or task, spanning the API, the database,
Redis, outgoing HTTP, the Celery hop to the worker, and the agent's own steps.

Exported over OTLP/HTTP when OTEL_EXPORTER_OTLP_ENDPOINT is set (Jaeger from docker compose,
Grafana Tempo, Honeycomb...). Without it nothing is set up and the spans below cost nothing:
the OpenTelemetry API hands out no-op spans until a provider is installed.

Model and tool calls are recorded as spans after they finish, from the timings the agent's
trace already keeps, with the GenAI semantic convention attributes (gen_ai.*), so they show
in Jaeger as children of the investigation with their tokens.
"""

import logging
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
from opentelemetry.trace import Span, Status, StatusCode

from opspilot import __version__
from opspilot.config import Settings

logger = logging.getLogger(__name__)

tracer = trace.get_tracer("opspilot", __version__)

_installed: TracerProvider | None = None
_instrumented = False


def tracing_wanted(settings: Settings) -> bool:
    if settings.tracing_enabled is not None:
        return settings.tracing_enabled
    return settings.otel_exporter_otlp_endpoint is not None


def install(provider: TracerProvider) -> TracerProvider:
    """Makes provider the process's tracer provider. OpenTelemetry allows this once per
    process, so a second call keeps the first (tests install theirs before the app does)."""
    global _installed
    if _installed is None:
        trace.set_tracer_provider(provider)
        _installed = provider
    return _installed


def build_provider(settings: Settings, service: str, *processors: SpanProcessor) -> TracerProvider:
    resource = Resource.create(
        {
            "service.name": f"{settings.otel_service_name}-{service}",
            "service.namespace": settings.otel_service_name,
            "service.version": __version__,
            "deployment.environment.name": settings.environment,
        }
    )
    # ParentBased: a request that arrives already sampled (traceparent header) stays sampled,
    # so a trace is never cut in half between services
    provider = TracerProvider(
        resource=resource, sampler=ParentBased(TraceIdRatioBased(settings.tracing_sample_ratio))
    )
    for processor in processors:
        provider.add_span_processor(processor)
    if settings.otel_exporter_otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/") + "/v1/traces"
        # Batched in a background thread: a slow or missing collector never slows a request
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    return provider


def instrument_libraries() -> None:
    """Spans for every query, Redis command and outgoing HTTP request. Must run before the
    database engine is created. Once per process."""
    global _instrumented
    if _instrumented:
        return
    from opentelemetry.instrumentation.celery import CeleryInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.instrumentation.redis import RedisInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    HTTPXClientInstrumentor().instrument()
    RedisInstrumentor().instrument()
    # No SQL comments: they'd defeat Postgres' statement statistics
    SQLAlchemyInstrumentor().instrument(enable_commenter=False)
    # Queuing a task carries the trace along in the message headers (traceparent), and the
    # worker's task span continues it: one trace from upload to indexed
    CeleryInstrumentor().instrument()  # type: ignore[no-untyped-call]
    _instrumented = True


def configure_tracing(settings: Settings, service: str) -> bool:
    """Sets up tracing for this process ("api" or "worker"), if wanted. Returns whether it is on."""
    if not tracing_wanted(settings):
        return False
    install(build_provider(settings, service))
    instrument_libraries()
    logger.info(
        "Tracing on",
        extra={"fields": {"exporter": settings.otel_exporter_otlp_endpoint or "none"}},
    )
    return True


def current_ids() -> tuple[str, str] | None:
    """The current trace and span ids, as hex, for log lines and exemplars."""
    context = trace.get_current_span().get_span_context()
    if not context.is_valid:
        return None
    return format(context.trace_id, "032x"), format(context.span_id, "016x")


@contextmanager
def span(name: str, attributes: Mapping[str, Any] | None = None) -> Iterator[Span]:
    """A span around a block; an exception marks it failed and is re-raised."""
    with tracer.start_as_current_span(name, attributes=_clean(attributes)) as current:
        yield current


def record_finished(
    name: str, started_perf: float, attributes: Mapping[str, Any], ok: bool = True
) -> None:
    """A span for something that already happened, started at perf_counter() value
    started_perf and ending now. How model and tool calls become spans."""
    elapsed_ns = int((time.perf_counter() - started_perf) * 1e9)
    end = time.time_ns()
    recorded = tracer.start_span(name, start_time=end - elapsed_ns, attributes=_clean(attributes))
    if not ok:
        recorded.set_status(Status(StatusCode.ERROR))
    recorded.end(end_time=end)


def _clean(attributes: Mapping[str, Any] | None) -> dict[str, Any]:
    """Span attributes must be str, bool, int, float or lists of them; None is dropped."""
    clean: dict[str, Any] = {}
    for key, value in (attributes or {}).items():
        if value is None:
            continue
        if isinstance(value, str | bool | int | float):
            clean[key] = value
        elif isinstance(value, list | tuple):
            clean[key] = [str(v) for v in value]
        else:
            clean[key] = str(value)
    return clean
