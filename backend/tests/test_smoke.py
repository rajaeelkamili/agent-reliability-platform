import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://arp:arp@localhost:5433/arp")

from fastapi.testclient import TestClient

from app.main import app


def test_health():
    with TestClient(app) as client:
        r = client.get("/api/v1/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_create_trace_and_span():
    with TestClient(app) as client:
        t = client.post("/api/v1/traces", json={"agent_name": "test-agent", "status": "running"})
        assert t.status_code == 201
        tid = t.json()["id"]
        s = client.post("/api/v1/traces/spans", json={"trace_id": tid, "name": "llm", "kind": "llm", "status": "ok"})
        assert s.status_code == 201
        f = client.post(f"/api/v1/traces/{tid}/finalize")
        assert f.status_code == 200
        assert f.json()["total_tokens"] >= 0
