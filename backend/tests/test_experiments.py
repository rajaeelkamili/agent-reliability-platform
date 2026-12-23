from __future__ import annotations


def _models(client) -> tuple[str, str, str, str]:
    response = client.get("/api/v1/models")
    assert response.status_code == 200
    models = response.json()["items"]
    return models[0]["id"], models[0]["model_id"], models[1]["id"], models[1]["model_id"]


def _dataset(client, name: str, items: list[tuple[str, str]]) -> str:
    response = client.post("/api/v1/evaluations/datasets", json={"name": name, "kind": "qa"})
    assert response.status_code == 201
    dataset_id = response.json()["id"]
    for prompt, answer in items:
        item = client.post(
            f"/api/v1/evaluations/datasets/{dataset_id}/items",
            json={"input": {"prompt": prompt}, "expected": {"answer": answer}},
        )
        assert item.status_code == 201
    return dataset_id


def _create_experiment(
    client,
    name: str,
    baseline_model_id: str,
    candidate_model_id: str,
    dataset_id: str,
    **over,
) -> dict:
    payload = {
        "name": name,
        "baseline_model_id": baseline_model_id,
        "candidate_model_id": candidate_model_id,
        "dataset_id": dataset_id,
        "mode": "canary",
        "traffic_percent": 10,
        "metric": "score_mean",
        "evaluator": "exact_match",
        "min_improvement": 0.0,
        "max_regression": 0.0,
        "trials": 1,
        "seed": 0,
        "temperature": 0.0,
    }
    payload.update(over)
    response = client.post("/api/v1/experiments", json=payload)
    assert response.status_code == 201
    return response.json()


def test_experiment_requires_approval_before_start(client):
    baseline_model_id, _baseline_str, candidate_model_id, _candidate_str = _models(client)
    dataset_id = _dataset(client, "exp-approve", [("capital of france", "Paris")])
    experiment = _create_experiment(
        client,
        "exp-approve",
        baseline_model_id,
        candidate_model_id,
        dataset_id,
        max_regression=0.0,
    )

    started = client.post(f"/api/v1/experiments/{experiment['id']}/start")
    assert started.status_code == 409
    assert "approved" in started.json()["detail"].lower()

    submitted = client.post(f"/api/v1/experiments/{experiment['id']}/submit")
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "pending_approval"

    approved = client.post(f"/api/v1/experiments/{experiment['id']}/approve", json={"note": "ok"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["approved_by"]

    started = client.post(f"/api/v1/experiments/{experiment['id']}/start")
    assert started.status_code == 200
    assert started.json()["status"] == "running"

    events = client.get(f"/api/v1/experiments/{experiment['id']}/events")
    assert events.status_code == 200
    assert events.json()["total"] >= 3


def test_canary_regression_triggers_rollback(client):
    baseline_model_id, baseline_model_str, candidate_model_id, candidate_model_str = _models(client)
    prompt = "explain the nature of dark matter"
    expected = f"[simulation:{baseline_model_str}] deterministic response for: {prompt}"

    dataset_id = _dataset(client, "exp-regression", [(prompt, expected)])
    experiment = _create_experiment(
        client,
        "exp-regression",
        baseline_model_id,
        candidate_model_id,
        dataset_id,
        evaluator="exact_match",
        max_regression=0.0,
        min_improvement=0.0,
        traffic_percent=10,
    )

    client.post(f"/api/v1/experiments/{experiment['id']}/submit")
    client.post(f"/api/v1/experiments/{experiment['id']}/approve", json={})
    client.post(f"/api/v1/experiments/{experiment['id']}/start")
    executed = client.post(f"/api/v1/experiments/{experiment['id']}/evaluate", json={})
    assert executed.status_code == 200
    assert executed.json()["status"] == "rolled_back"

    body = executed.json()
    assert body["evidence"]["baseline"]["score_mean"] == 1.0
    assert body["evidence"]["candidate"]["score_mean"] == 0.0
    assert body["evidence"]["delta"] < 0.0
    assert body["evidence"]["outcome"] == "rolled_back"

    evaluated_events = client.get(f"/api/v1/experiments/{experiment['id']}/events").json()
    actions = [event["action"] for event in evaluated_events["items"]]
    assert "evaluated" in actions
    assert "rolled_back" in actions


def test_canary_assignment_is_deterministic_and_bounded(client):
    baseline_model_id, _baseline_str, candidate_model_id, _candidate_str = _models(client)
    dataset_id = _dataset(client, "exp-assign", [("capital of france", "Paris")])
    experiment = _create_experiment(
        client,
        "exp-assign",
        baseline_model_id,
        candidate_model_id,
        dataset_id,
        traffic_percent=50,
    )
    client.post(f"/api/v1/experiments/{experiment['id']}/submit")
    client.post(f"/api/v1/experiments/{experiment['id']}/approve", json={})
    client.post(f"/api/v1/experiments/{experiment['id']}/start")

    assignments = [
        client.get(
            f"/api/v1/experiments/{experiment['id']}/assignment",
            params={"subject_id": s},
        ).json()
        for s in range(50)
    ]
    variants = {assignment["variant"] for assignment in assignments}
    assert variants <= {"baseline", "candidate"}
    for assignment in assignments:
        assert 0 <= int(assignment["traffic_percent"]) <= 100
        assert assignment["status"] == "running"
    assert any(assignment["variant"] == "candidate" for assignment in assignments)


def test_evaluate_requires_running_experiment(client):
    baseline_model_id, _baseline_str, candidate_model_id, _candidate_str = _models(client)
    dataset_id = _dataset(client, "exp-notrunning", [("capital of france", "Paris")])
    experiment = _create_experiment(
        client, "exp-notrunning", baseline_model_id, candidate_model_id, dataset_id
    )
    response = client.post(f"/api/v1/experiments/{experiment['id']}/evaluate", json={})
    assert response.status_code == 409
    assert "running" in response.json()["detail"].lower()
