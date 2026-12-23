from __future__ import annotations

from datetime import UTC, datetime, timedelta


def _trace(agent: str, steps: list[tuple[str, str, str]], status: str, hours_ago: float = 1):
    started = datetime.now(UTC) - timedelta(hours=hours_ago)
    spans = [
        {
            "name": name,
            "kind": kind,
            "status": outcome,
            "started_at": (started + timedelta(seconds=index)).isoformat(),
            "ended_at": (started + timedelta(seconds=index + 1)).isoformat(),
            "latency_ms": 1000,
        }
        for index, (name, kind, outcome) in enumerate(steps)
    ]
    return {
        "agent_name": agent,
        "status": status,
        "started_at": started.isoformat(),
        "ended_at": (started + timedelta(seconds=len(steps))).isoformat(),
        "spans": spans,
    }


def _network(client, traces: list[dict], window: str = "24h"):
    response = client.post(
        "/api/v1/ingest/traces", json={"traces": traces}, headers={"Idempotency-Key": "network"}
    )
    assert response.status_code == 202, response.text
    ids = [trace["trace_id"] for trace in response.json()["traces"]]
    response = client.get("/api/v1/analytics/network", params={"window": window})
    assert response.status_code == 200, response.text
    return ids, {line["agent_name"]: line for line in response.json()["lines"]}


def test_failed_runs_are_counted_where_they_stopped(client):
    wrapped = [("agent_run", "agent", "error"), ("plan", "llm", "ok"), ("query", "tool", "error")]
    ids, lines = _network(
        client,
        [
            _trace("support", wrapped, "failed", hours_ago=3),
            _trace("support", wrapped, "failed", hours_ago=2),
            _trace("support", [("plan", "llm", "ok"), ("query", "tool", "ok")], "completed"),
            _trace("support", [("query", "tool", "error")], "failed", hours_ago=60),
        ],
    )
    support = lines["support"]
    assert (support["runs"], support["failed"], support["unlocated"]) == (3, 2, 0)
    # The wrapper is not a step, and steps keep the order in which they run.
    assert [(stop["name"], stop["runs"], stop["stopped"]) for stop in support["stops"]] == [
        ("plan", 3, 0),
        ("query", 3, 2),
    ]
    assert support["stops"][1]["last_stopped_trace_id"] == ids[1]
    assert support["stops"][1]["latency_p95_ms"] == 1000


def test_a_recovered_error_is_not_a_stop(client):
    _, lines = _network(
        client,
        [
            _trace("a", [("search", "tool", "error"), ("reply", "llm", "ok")], "completed"),
            _trace("a", [("search", "tool", "error"), ("reply", "llm", "error")], "failed"),
        ],
    )
    assert {stop["name"]: stop["stopped"] for stop in lines["a"]["stops"]} == {
        "search": 0,
        "reply": 1,
    }


def test_missing_steps_are_reported(client):
    many = [(f"step_{index:02}", "tool", "ok") for index in range(14)]
    _, lines = _network(
        client,
        [
            _trace("silent", [("answer", "llm", "ok")], "failed"),
            _trace("wrapper-only", [("graph", "chain", "error")], "failed"),
            _trace("long", many, "completed"),
        ],
    )
    assert lines["silent"]["unlocated"] == 1
    assert [stop["name"] for stop in lines["wrapper-only"]["stops"]] == ["graph"]
    assert len(lines["long"]["stops"]) == 12
    assert lines["long"]["hidden_stops"] == 2


def test_buckets_add_up_to_the_totals(client):
    failed = [("plan", "llm", "ok"), ("query", "tool", "error")]
    _, lines = _network(
        client,
        [
            _trace("a", failed, "failed", hours_ago=1.5),
            _trace("a", failed, "failed", hours_ago=20.5),
            _trace("a", [("plan", "llm", "ok")], "completed", hours_ago=20.5),
        ],
    )
    line = lines["a"]
    assert len(line["runs_by_bucket"]) == 24
    assert (line["runs_by_bucket"][3], line["runs_by_bucket"][22]) == (2, 1)
    assert sum(line["failed_by_bucket"]) == line["failed"] == 2
    query = line["stops"][1]
    assert query["stopped_by_bucket"] == line["failed_by_bucket"] == query["runs_by_bucket"]


def test_runs_and_overview_follow_the_selection(client):
    failed = [("plan", "llm", "ok"), ("query", "tool", "error")]
    ids, _ = _network(
        client,
        [
            _trace("a", failed, "failed", hours_ago=2),
            _trace("a", [("plan", "llm", "ok"), ("query", "tool", "ok")], "completed"),
            _trace("a", [("plan", "llm", "error")], "failed", hours_ago=3),
            _trace("b", [("query", "tool", "ok")], "completed", hours_ago=4),
        ],
    )

    def runs(**params) -> list[dict]:
        response = client.get("/api/v1/analytics/runs", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    assert [run["id"] for run in runs()] == [ids[1], ids[0], ids[2], ids[3]]
    assert [run["id"] for run in runs(step="query")] == [ids[1], ids[0], ids[3]]
    assert [run["id"] for run in runs(agent="a", failed_only=True)] == [ids[0], ids[2]]
    stopped = runs(step="query", failed_only=True)
    assert [(run["id"], run["stopped_at"]) for run in stopped] == [(ids[0], "query")]
    # A failed run that reached "plan" but stopped later did not stop there.
    assert [run["id"] for run in runs(step="plan", failed_only=True)] == [ids[2]]
    until = (datetime.now(UTC) - timedelta(hours=2.5)).isoformat()
    assert [run["id"] for run in runs(until=until)] == [ids[2], ids[3]]
    assert len(runs(limit=1)) == 1

    def finished(**params) -> tuple[int, int]:
        body = client.get("/api/v1/analytics/overview", params=params).json()
        return body["current"]["completed"], body["current"]["failed"]

    assert finished() == (2, 2)
    assert finished(agent="b") == (1, 0)
    assert finished(step="query") == (2, 1)
    assert finished(agent="a", step="query") == (1, 1)
    assert finished(until=until) == (1, 1)
    assert finished(until="2020-01-01T00:00:00Z") == (0, 0)


def test_network_rejects_an_unknown_window(client):
    assert client.get("/api/v1/analytics/network", params={"window": "1h"}).status_code == 422
