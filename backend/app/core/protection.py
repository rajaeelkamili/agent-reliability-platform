"""Edge protections applied before request routing.

Both middlewares are pure ASGI (not ``BaseHTTPMiddleware``) so they can inspect the
raw request stream without buffering it twice.

- ``RateLimitMiddleware`` enforces a per-caller fixed window. Callers are keyed by a
  hash of their API key, falling back to the connecting host. The counter is
  in-process: a multi-replica deployment needs a shared store (Redis) and is listed
  as follow-up work in ``docs/IMPLEMENTATION_PLAN.md``.
- ``BodySizeLimitMiddleware`` rejects oversized bodies using the declared
  ``Content-Length`` first, then counting actual bytes so chunked requests cannot
  bypass the limit.
"""

from __future__ import annotations

import hashlib
import json
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

EXEMPT_PATHS = frozenset(
    {
        "/metrics",
        "/metrics/",
        "/docs",
        "/openapi.json",
        "/api/v1/health",
        "/api/v1/health/ready",
    }
)


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode("latin-1")
    return None


def _client_host(scope: Scope) -> str:
    client = scope.get("client")
    if client:
        return client[0]
    return "unknown"


def _caller_identity(scope: Scope, api_key_header: str) -> str:
    """Return a stable, non-reversible identifier used only for counting."""
    raw = _header(scope, api_key_header.lower().encode("latin-1"))
    if raw is None:
        authorization = _header(scope, b"authorization")
        if authorization and authorization.lower().startswith("bearer "):
            raw = authorization[7:].strip()
    if raw:
        return "key:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return "host:" + _client_host(scope)


async def _send_problem(
    send: Send,
    status: int,
    title: str,
    detail: str,
    extra_headers: dict[str, str] | None = None,
) -> None:
    body = json.dumps(
        {
            "type": "about:blank",
            "title": title,
            "status": status,
            "detail": detail,
        }
    ).encode("utf-8")
    headers = [
        (b"content-type", b"application/problem+json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    for key, value in (extra_headers or {}).items():
        headers.append((key.lower().encode("latin-1"), value.encode("latin-1")))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body, "more_body": False})


class RateLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        enabled: bool = True,
        requests: int = 300,
        window_seconds: int = 60,
        api_key_header: str = "X-API-Key",
        max_tracked_callers: int = 10_000,
    ) -> None:
        self.app = app
        self.enabled = enabled
        self.requests = max(1, requests)
        self.window_seconds = max(1, window_seconds)
        self.api_key_header = api_key_header
        self.max_tracked_callers = max_tracked_callers
        self._buckets: dict[str, tuple[float, int]] = {}

    def _consume(self, identity: str, now: float) -> tuple[bool, float]:
        window_start, count = self._buckets.get(identity, (now, 0))
        if now - window_start >= self.window_seconds:
            window_start, count = now, 0
        count += 1
        self._buckets[identity] = (window_start, count)
        allowed = count <= self.requests
        retry_after = max(0.0, self.window_seconds - (now - window_start))
        return allowed, retry_after

    def _purge(self, now: float) -> None:
        if len(self._buckets) <= self.max_tracked_callers:
            return
        expired = [
            identity
            for identity, (window_start, _) in self._buckets.items()
            if now - window_start >= self.window_seconds
        ]
        for identity in expired:
            del self._buckets[identity]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.enabled or scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope.get("path") in EXEMPT_PATHS:
            await self.app(scope, receive, send)
            return

        now = time.monotonic()
        self._purge(now)
        identity = _caller_identity(scope, self.api_key_header)
        allowed, retry_after = self._consume(identity, now)
        if allowed:
            await self.app(scope, receive, send)
            return

        await _send_problem(
            send,
            429,
            "Rate limit exceeded",
            f"Too many requests. Retry in {int(retry_after) + 1} seconds.",
            {"Retry-After": str(int(retry_after) + 1)},
        )


class _BodyTooLarge(Exception):
    pass


class BodySizeLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        max_bytes: int = 2_000_000,
        enabled: bool = True,
    ) -> None:
        self.app = app
        self.max_bytes = max(1, max_bytes)
        self.enabled = enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.enabled or scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = _header(scope, b"content-length")
        if declared is not None:
            try:
                length = int(declared)
            except ValueError:
                await _send_problem(
                    send, 400, "Invalid Content-Length", "Content-Length must be an integer."
                )
                return
            if length > self.max_bytes:
                await self._reject(send)
                return

        received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge()
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not response_started:
                await self._reject(send)

    async def _reject(self, send: Send) -> None:
        await _send_problem(
            send,
            413,
            "Request body too large",
            f"Request bodies are limited to {self.max_bytes} bytes.",
        )
