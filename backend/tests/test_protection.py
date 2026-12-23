from __future__ import annotations

import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis.exceptions import RedisError

from app.core.protection import (
    BodySizeLimitMiddleware,
    RateLimitMiddleware,
    RedisRateLimiter,
)


def _client(middleware, **kwargs) -> TestClient:
    app = FastAPI()

    @app.get("/ping")
    async def ping():
        return {"ok": True}

    @app.post("/echo")
    async def echo(payload: dict):
        return {"bytes": len(str(payload))}

    app.add_middleware(middleware, **kwargs)
    return TestClient(app)


def test_rate_limit_rejects_after_budget_and_sets_retry_after():
    client = _client(
        RateLimitMiddleware,
        enabled=True,
        requests=2,
        window_seconds=60,
        api_key_header="X-API-Key",
    )
    headers = {"X-API-Key": "caller-a"}

    assert client.get("/ping", headers=headers).status_code == 200
    assert client.get("/ping", headers=headers).status_code == 200

    blocked = client.get("/ping", headers=headers)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.headers["content-type"] == "application/problem+json"
    assert blocked.json()["title"] == "Rate limit exceeded"


def test_rate_limit_buckets_are_per_caller():
    client = _client(
        RateLimitMiddleware,
        enabled=True,
        requests=1,
        window_seconds=60,
        api_key_header="X-API-Key",
    )
    assert client.get("/ping", headers={"X-API-Key": "a"}).status_code == 200
    assert client.get("/ping", headers={"X-API-Key": "a"}).status_code == 429
    assert client.get("/ping", headers={"X-API-Key": "b"}).status_code == 200


def test_rate_limit_can_be_disabled():
    client = _client(
        RateLimitMiddleware,
        enabled=False,
        requests=1,
        window_seconds=60,
    )
    for _ in range(5):
        assert client.get("/ping").status_code == 200


class _FakeRedis:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.count = 0

    async def eval(self, script: str, numkeys: int, key: str, window: int):
        self.calls.append(key)
        self.count += 1
        return [self.count, max(0, window - self.count)]

    async def aclose(self) -> None:  # pragma: no cover - parity with redis-py
        return None


def test_redis_rate_limiter_shares_one_budget_across_middlewares():
    fake = _FakeRedis()
    shared = RedisRateLimiter(fake, requests=2, window_seconds=60)

    first = _client(
        RateLimitMiddleware,
        enabled=True,
        requests=2,
        window_seconds=60,
        shared_limiter=shared,
    )
    second = _client(
        RateLimitMiddleware,
        enabled=True,
        requests=2,
        window_seconds=60,
        shared_limiter=shared,
    )

    assert first.get("/ping", headers={"X-API-Key": "shared"}).status_code == 200
    assert second.get("/ping", headers={"X-API-Key": "shared"}).status_code == 200

    blocked = first.get("/ping", headers={"X-API-Key": "shared"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert len(fake.calls) == 3
    assert all(call.startswith("aether:ratelimit:key:") for call in fake.calls)


class _BrokenLimiter:
    async def check(self, identity: str):
        raise RedisError("connection refused")


def test_rate_limit_falls_back_to_local_when_redis_fails():
    client = _client(
        RateLimitMiddleware,
        enabled=True,
        requests=1,
        window_seconds=60,
        shared_limiter=_BrokenLimiter(),
    )
    assert client.get("/ping", headers={"X-API-Key": "fallback"}).status_code == 200
    assert client.get("/ping", headers={"X-API-Key": "fallback"}).status_code == 429


def test_body_size_limit_rejects_declared_oversized_body():
    client = _client(BodySizeLimitMiddleware, max_bytes=100)
    response = client.post("/echo", json={"blob": "x" * 500})
    assert response.status_code == 413
    assert response.json()["title"] == "Request body too large"


def test_body_size_limit_allows_small_body():
    client = _client(BodySizeLimitMiddleware, max_bytes=10_000)
    assert client.post("/echo", json={"blob": "x"}).status_code == 200


def test_unavailable_redis_is_not_retried_on_every_request():
    class DownLimiter:
        calls = 0

        async def check(self, identity: str) -> tuple[bool, float]:
            self.calls += 1
            raise OSError("connection refused")

    async def scenario() -> tuple[int, int]:
        shared = DownLimiter()
        middleware = RateLimitMiddleware(app=None, requests=2, shared_limiter=shared)  # type: ignore[arg-type]
        # The local budget still applies while Redis is left alone.
        assert [(await middleware._consume("a", 100.0 + i))[0] for i in range(3)] == [
            True,
            True,
            False,
        ]
        during = shared.calls
        await middleware._consume("a", 111.0)
        return during, shared.calls

    assert asyncio.run(scenario()) == (1, 2)
