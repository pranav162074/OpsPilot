"""Request metrics for every HTTP request, and the /metrics endpoint Prometheus scrapes."""

import hmac
from time import perf_counter

from fastapi import APIRouter, Request, Response
from prometheus_client import REGISTRY, CollectorRegistry
from prometheus_client.exposition import choose_encoder
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from opspilot.api.errors import ApiError
from opspilot.config import Settings
from opspilot.observability.metrics import HTTP_DURATION, HTTP_IN_FLIGHT, HTTP_REQUESTS
from opspilot.observability.tracing import current_ids

# Requests that matched no route are one series, not one per URL a scanner tries
UNMATCHED = "unmatched"
SKIPPED_PATHS = frozenset({"/metrics"})


def route_of(scope: Scope) -> str:
    """The route template (/v1/documents/{document_id}), never the URL itself: a label per
    document id would grow without limit."""
    route = scope.get("route")
    path = getattr(route, "path", None)
    if isinstance(path, str):
        return path
    return UNMATCHED


class MetricsMiddleware:
    """Plain ASGI rather than BaseHTTPMiddleware, so streamed responses (SSE) aren't
    buffered, and the time measured runs to the last byte sent."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in SKIPPED_PATHS:
            await self.app(scope, receive, send)
            return

        started = perf_counter()
        status = 500  # what it counts as if the app raises before answering
        HTTP_IN_FLIGHT.inc()

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            HTTP_IN_FLIGHT.dec()
            method = str(scope.get("method", "GET"))
            route = route_of(scope)
            HTTP_REQUESTS.labels(method=method, route=route, status=str(status)).inc()
            ids = current_ids()
            # An exemplar ties this sample to its trace: click a slow bucket in Grafana and
            # open the request that landed in it
            HTTP_DURATION.labels(method=method, route=route).observe(
                perf_counter() - started, exemplar={"trace_id": ids[0]} if ids else None
            )


def metrics_router(settings: Settings, registry: CollectorRegistry = REGISTRY) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    @router.get("/metrics")
    async def metrics(request: Request) -> Response:
        if not settings.metrics_enabled:
            raise ApiError(404, "not_found", "Not found")
        token = settings.metrics_token
        if token is None:
            if settings.environment == "production":
                # Metrics name routes, models and volumes: not for the open internet
                raise ApiError(404, "not_found", "Not found")
        else:
            given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
            if not hmac.compare_digest(given.encode(), token.get_secret_value().encode()):
                raise ApiError(401, "unauthorized", "Metrics need the metrics token")
        # OpenMetrics when Prometheus asks for it: the format that carries exemplars
        encoder, content_type = choose_encoder(request.headers.get("accept", ""))
        return Response(encoder(registry), media_type=content_type)

    return router
