from __future__ import annotations

import re
import time
import uuid

import structlog
from prometheus_client import Counter, Histogram
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

HTTP_REQUESTS = Counter(
    "aether_http_requests_total",
    "HTTP requests processed by AETHER",
    ["method", "path", "status"],
)
HTTP_LATENCY = Histogram(
    "aether_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
)
INGESTED_SPANS = Counter(
    "aether_ingested_spans_total",
    "Spans accepted by the ingestion API",
    ["tenant_id"],
)

# Resource ids become `{id}` so metric label cardinality stays bounded. FastAPI
# 0.137 lazily includes routers and leaves `scope["route"].path` without the
# `/api/v1` prefix, so the URL path is normalized instead of trusting it.
_UUID_SEGMENT = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _metric_path(request: Request) -> str:
    if request.scope.get("route") is None:
        return "unmatched"
    parts = []
    for segment in request.url.path.split("/"):
        if _UUID_SEGMENT.fullmatch(segment) or segment.isdigit():
            parts.append("{id}")
        else:
            parts.append(segment)
    return "/".join(parts)

logger = structlog.get_logger("aether.http")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            duration = time.perf_counter() - started
            path = _metric_path(request)
            HTTP_REQUESTS.labels(request.method, path, str(status_code)).inc()
            HTTP_LATENCY.labels(request.method, path).observe(duration)
            if duration > 5:
                logger.warning(
                    "slow request",
                    method=request.method,
                    path=path,
                    status=status_code,
                    duration_ms=round(duration * 1000, 2),
                )
            structlog.contextvars.clear_contextvars()
