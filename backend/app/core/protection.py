"""Edge protections applied before request routing.

Both middlewares are pure ASGI (not ``BaseHTTPMiddleware``) so they can inspect the
raw request stream without buffering it twice.

- ``RateLimitMiddleware`` enforces a per-caller fixed window. Callers are keyed by a
  hash of their API key, falling back to the connecting host. Counters live in Redis
  when it is configured, so replicas share one budget; if Redis is unavailable the
  middleware falls back to a local in-process counter rather than failing requests.
- ``BodySizeLimitMiddleware`` rejects oversized bodies using the declared
  ``Content-Length`` first, then counting actual bytes so chunked requests cannot
  bypass the limit.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time

from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# After a failure, leave Redis alone for a moment: retrying on every request would add
# its whole connection timeout to each answer.
SHARED_RETRY_SECONDS = 10.0

logger = logging.getLogger("aether.protection")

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

# Atomic increment + first-hit expiry, returning the count and remaining TTL.
# The script keeps the fixed window consistent across replicas.
_RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
local ttl = redis.call('TTL', KEYS[1])
return {current, ttl}
"""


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


class InMemoryRateLimiter:
    """Process-local fixed-window counter used alone or as a Redis fallback."""

    def __init__(
        self,
        requests: int,
        window_seconds: int,
        max_tracked_callers: int = 10_000,
    ) -> None:
        self.requests = max(1, requests)
        self.window_seconds = max(1, window_seconds)
        self.max_tracked_callers = max_tracked_callers
        self._buckets: dict[str, tuple[float, int]] = {}

    def check(self, identity: str, now: float) -> tuple[bool, float]:
        window_start, count = self._buckets.get(identity, (now, 0))
        if now - window_start >= self.window_seconds:
            window_start, count = now, 0
        count += 1
        self._buckets[identity] = (window_start, count)
        allowed = count <= self.requests
        retry_after = max(0.0, self.window_seconds - (now - window_start))
        return allowed, retry_after

    def purge(self, now: float) -> None:
        if len(self._buckets) <= self.max_tracked_callers:
            return
        expired = [
            identity
            for identity, (window_start, _) in self._buckets.items()
            if now - window_start >= self.window_seconds
        ]
        for identity in expired:
            del self._buckets[identity]


class RedisRateLimiter:
    """Fixed-window counter shared by every replica through Redis."""

    def __init__(
        self,
        client: Redis,
        *,
        requests: int,
        window_seconds: int,
        prefix: str = "aether:ratelimit",
    ) -> None:
        self.client = client
        self.requests = max(1, requests)
        self.window_seconds = max(1, window_seconds)
        self.prefix = prefix

    @classmethod
    def from_url(
        cls,
        url: str,
        *,
        requests: int,
        window_seconds: int,
        prefix: str = "aether:ratelimit",
        timeout_seconds: float = 1.0,
    ) -> RedisRateLimiter:
        client: Redis = Redis.from_url(
            url,
            decode_responses=False,
            socket_timeout=timeout_seconds,
            socket_connect_timeout=timeout_seconds,
        )
        return cls(
            client,
            requests=requests,
            window_seconds=window_seconds,
            prefix=prefix,
        )

    async def check(self, identity: str) -> tuple[bool, float]:
        key = f"{self.prefix}:{identity}"
        count, ttl = await self.client.eval(_RATE_LIMIT_SCRIPT, 1, key, self.window_seconds)
        allowed = int(count) <= self.requests
        retry_after = float(ttl) if ttl and int(ttl) > 0 else float(self.window_seconds)
        return allowed, retry_after

    async def aclose(self) -> None:
        await self.client.aclose()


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
        shared_limiter: RedisRateLimiter | None = None,
    ) -> None:
        self.app = app
        self.enabled = enabled
        self.api_key_header = api_key_header
        self._local = InMemoryRateLimiter(requests, window_seconds, max_tracked_callers)
        self._shared = shared_limiter
        self._next_shared_warning = 0.0
        self._shared_retry_at = 0.0

    async def _consume(self, identity: str, now: float) -> tuple[bool, float]:
        if self._shared is not None and now >= self._shared_retry_at:
            try:
                return await self._shared.check(identity)
            except (RedisError, OSError, TimeoutError):
                # Do not take the API down with Redis: enforce a local budget and
                # warn at most once per window instead of on every request.
                self._shared_retry_at = now + SHARED_RETRY_SECONDS
                if now >= self._next_shared_warning:
                    logger.warning(
                        "shared rate limiter unavailable; falling back to local counter",
                        exc_info=True,
                    )
                    self._next_shared_warning = now + self._local.window_seconds
        self._local.purge(now)
        return self._local.check(identity, now)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.enabled or scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope.get("path") in EXEMPT_PATHS:
            await self.app(scope, receive, send)
            return

        now = time.monotonic()
        identity = _caller_identity(scope, self.api_key_header)
        allowed, retry_after = await self._consume(identity, now)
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
