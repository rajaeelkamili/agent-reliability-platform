from __future__ import annotations

from datetime import UTC, datetime, timedelta


def _trace(agent: str, hours_ago: float, seconds: float, status: str = "completed") -> dict:
    started = datetime.now(UTC) - timedelta(hours=hours_ago)
    ended = started + timedelta(seconds=seconds)
    return {
        "agent_name": agent,
        "status": status,
        "started_at": started.isoformat(),
        "ended_at": ended.isoformat(),
        "spans": [
            {
                "name": "answer",
                "kind": "llm",
                "model": "gpt-4o",
                "status": "error" if status == "failed" else "ok",
                "started_at": started.isoformat(),
                "ended_at": ended.isoformat(),
                "tokens_input": 10,
                "tokens_output": 5,
                "cost_usd": 0.01,
            }
        ],
    }


def _ingest(client, traces: list[dict]) -> list[str]:
    response = client.post(
        "/api/v1/ingest/traces",
        json={"traces": traces},
        headers={"Idempotency-Key": "overview"},
    )
    assert response.status_code == 202, response.text
    return [trace["trace_id"] for trace in response.json()["traces"]]


def _overview(client, window: str = "24h") -> dict:
    response = client.get("/api/v1/analytics/overview", params={"window": window})
    assert response.status_code == 200, response.text
    return response.json()


def test_overview_compares_with_the_previous_window(client):
    ids = _ingest(
        client,
        [
            _trace("alpha", 1.5, 1),
            _trace("alpha", 2.5, 3, "failed"),
            _trace("alpha", 5.5, 2, "failed"),
            _trace("beta", 3.5, 2),
            _trace("alpha", 30, 1),
            _trace("gone", 40, 1, "failed"),
            _trace("alpha", 60, 1, "failed"),
        ],
    )
    client.post("/api/v1/failures/detect-all")
    body = _overview(client)

    assert body["current"]["traces"] == 4
    assert body["current"]["success_rate"] == 0.5
    assert body["current"]["latency_p50_ms"] == 2000
    assert body["current"]["cost_usd"] == 0.04
    assert body["current"]["tokens"] == 60
    assert body["previous"]["traces"] == 2
    assert body["previous"]["success_rate"] == 0.5

    assert [agent["agent_name"] for agent in body["agents"]] == ["alpha", "beta"]
    alpha = body["agents"][0]
    assert alpha["failed"] == 2
    assert alpha["success_rate"] == 0.3333
    assert alpha["previous_success_rate"] == 1.0
    assert alpha["last_failed_trace_id"] == ids[1]
    assert body["agents"][1]["previous_success_rate"] is None

    assert body["failure_counts"]["agent_failure"] == 2
    assert body["models"] == [{"model": "gpt-4o", "calls": 4, "cost_usd": 0.04}]


def test_overview_series_covers_the_whole_window(client):
    _ingest(client, [_trace("alpha", 1.5, 1), _trace("alpha", 5.5, 2, "failed")])
    for window, buckets in (("24h", 24), ("7d", 14), ("30d", 30)):
        body = _overview(client, window)
        assert len(body["series"]) == buckets
        assert sum(point["completed"] for point in body["series"]) == 1
        assert sum(point["failed"] for point in body["series"]) == 1
    hourly = _overview(client)["series"]
    assert hourly[22]["completed"] == 1
    assert hourly[18]["failed"] == 1
    assert hourly[0]["latency_p95_ms"] is None


def test_empty_overview_has_no_invented_rates(client):
    body = _overview(client)
    assert body["current"]["success_rate"] is None
    assert body["current"]["latency_p95_ms"] is None
    assert body["agents"] == []
    assert client.get("/api/v1/analytics/overview?window=5h").status_code == 422
