from __future__ import annotations

import asyncio


def test_routing_marks_unmeasured_quality(client):
    response = client.post(
        "/api/v1/routing/decide", json={"task": "summarize", "constraints": {}}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["policy_version"] == "routing-v2"
    assert body["chosen_model_id"] is not None
    assert body["evidence"]["constraint_relaxation"] == "none"
    sources = {candidate["quality_source"] for candidate in body["evidence"]["candidates"]}
    assert sources == {"unmeasured"}


def test_quality_floor_without_measurement_does_not_select(client):
    response = client.post(
        "/api/v1/routing/decide",
        json={"task": "critical", "constraints": {"min_quality": 0.9}},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["chosen_model_id"] is None
    assert "not relaxed" in body["reason"].lower()
    assert all(not candidate["eligible"] for candidate in body["evidence"]["candidates"])


def test_context_window_constraint_is_explained(client):
    response = client.post(
        "/api/v1/routing/decide",
        json={"task": "long-context", "constraints": {"context_tokens": 500000}},
    )
    body = response.json()
    assert response.status_code == 200
    ineligible = [
        candidate
        for candidate in body["evidence"]["candidates"]
        if "context window exceeded" in candidate["reasons"]
    ]
    assert ineligible


def _benchmark(client) -> str:
    model_id = client.get("/api/v1/models").json()["items"][0]["id"]
    dataset = client.post(
        "/api/v1/evaluations/datasets", json={"name": "routing-qa", "kind": "qa"}
    ).json()
    client.post(
        f"/api/v1/evaluations/datasets/{dataset['id']}/items",
        json={"input": {"prompt": "capital of france"}, "expected": {"answer": "Paris"}},
    )
    run = client.post(
        "/api/v1/benchmarks/runs",
        json={
            "name": "routing-qa",
            "dataset": "routing-qa",
            "config": {"model_ids": [model_id], "evaluator": "contains"},
        },
    ).json()
    executed = client.post(f"/api/v1/benchmarks/runs/{run['id']}/execute")
    assert executed.json()["status"] == "completed"
    return model_id


async def _mark_results_as_real() -> None:
    from sqlalchemy import update

    from app.db.session import SessionLocal
    from app.models.entities import BenchmarkResult

    async with SessionLocal() as session:
        await session.execute(update(BenchmarkResult).values(simulation=False))
        await session.commit()


def _candidate(client, model_id: str, constraints: dict) -> dict:
    body = client.post(
        "/api/v1/routing/decide", json={"task": "qa", "constraints": constraints}
    ).json()
    return next(c for c in body["evidence"]["candidates"] if c["model_id"] == model_id)


def test_simulated_benchmarks_are_not_routing_evidence(client):
    model_id = _benchmark(client)

    simulated = _candidate(client, model_id, {"min_quality": 0.0})
    assert simulated["quality"] is None
    assert simulated["quality_source"] == "unmeasured"
    assert simulated["latency_source"] == "tag_heuristic"
    assert simulated["eligible"] is False

    asyncio.run(_mark_results_as_real())

    measured = _candidate(client, model_id, {"min_quality": 0.0})
    assert measured["quality"] is not None
    assert measured["quality_source"] == "benchmark"
    assert measured["latency_source"] == "benchmark_p50"
    assert measured["eligible"] is True


def test_decision_records_the_score_policy(client):
    evidence = client.post(
        "/api/v1/routing/decide", json={"task": "qa", "constraints": {}}
    ).json()["evidence"]
    policy = evidence["score_policy"]
    selected = evidence["selected"]
    expected = (
        policy["unmeasured_quality"]
        - policy["cost_weight"]
        * min(selected["estimated_cost_usd"] / policy["cost_reference_usd"], 1)
        - policy["latency_weight"]
        * min(selected["estimated_latency_ms"] / policy["latency_reference_ms"], 1)
    )
    assert abs(selected["score"] - expected) < 0.001
