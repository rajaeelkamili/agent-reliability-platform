from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.protection import BodySizeLimitMiddleware, RateLimitMiddleware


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


def test_body_size_limit_rejects_declared_oversized_body():
    client = _client(BodySizeLimitMiddleware, max_bytes=100)
    response = client.post("/echo", json={"blob": "x" * 500})
    assert response.status_code == 413
    assert response.json()["title"] == "Request body too large"


def test_body_size_limit_allows_small_body():
    client = _client(BodySizeLimitMiddleware, max_bytes=10_000)
    assert client.post("/echo", json={"blob": "x"}).status_code == 200
