from __future__ import annotations


def _create_dataset(client, name: str) -> str:
    response = client.post(
        "/api/v1/evaluations/datasets", json={"name": name, "kind": "qa"}
    )
    assert response.status_code == 201
    return response.json()["id"]


def _add_item(client, dataset_id: str, prompt: str, answer: str) -> None:
    response = client.post(
        f"/api/v1/evaluations/datasets/{dataset_id}/items",
        json={"input": {"prompt": prompt}, "expected": {"answer": answer}},
    )
    assert response.status_code == 201


def _create_run(client, dataset_id: str, **overrides) -> dict:
    payload = {"dataset_id": dataset_id, "evaluator": "contains", **overrides}
    response = client.post("/api/v1/evaluations/runs", json=payload)
    assert response.status_code == 201
    return response.json()


def test_eval_run_scores_items_and_reports_uncertainty(client):
    dataset_id = _create_dataset(client, "capital-qa")
    _add_item(client, dataset_id, "capital of france", "Paris")
    _add_item(client, dataset_id, "capital of italy", "Rome")

    run = _create_run(client, dataset_id)
    assert run["evaluator_version_id"]
    assert run["dataset_hash"]

    executed = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute")
    assert executed.status_code == 200
    body = executed.json()
    metrics = body["metrics"]
    assert body["status"] == "completed"
    assert metrics["samples"] == 2
    assert metrics["scored"] == 2
    assert metrics["errors"] == 0
    assert metrics["score_mean"] == 0.5
    assert metrics["accuracy"] == 0.5
    assert metrics["simulation"] is True
    assert metrics["evaluator"] == "contains"
    assert metrics["evaluator_version"] == 1
    assert metrics["dataset_hash"] == run["dataset_hash"]
    assert 0.0 <= metrics["score_ci95_low"] <= metrics["score_ci95_high"] <= 1.0

    results = client.get(f"/api/v1/evaluations/runs/{run['id']}/results")
    assert results.status_code == 200
    body = results.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2
    assert {result["passed"] for result in body["items"]} == {True, False}


def test_eval_is_reproducible_with_the_same_seed(client):
    dataset_id = _create_dataset(client, "repro-qa")
    _add_item(client, dataset_id, "capital of france", "Paris")
    _add_item(client, dataset_id, "capital of japan", "Tokyo")

    run = _create_run(client, dataset_id, evaluator="token_f1", seed=7)
    first = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute").json()["metrics"]
    second = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute").json()["metrics"]

    assert first["score_mean"] == second["score_mean"]
    assert first["score_ci95_low"] == second["score_ci95_low"]
    assert first["score_ci95_high"] == second["score_ci95_high"]
    assert first["seed"] == 7


def test_changing_a_dataset_invalidates_an_existing_run(client):
    dataset_id = _create_dataset(client, "mutable-qa")
    _add_item(client, dataset_id, "capital of france", "Paris")
    run = _create_run(client, dataset_id)

    _add_item(client, dataset_id, "capital of japan", "Tokyo")

    executed = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute")
    assert executed.status_code == 200
    body = executed.json()
    assert body["status"] == "failed"
    assert "changed" in body["metrics"]["error"]


def test_item_without_expected_answer_is_reported_not_scored(client):
    dataset_id = _create_dataset(client, "unlabelled-qa")
    response = client.post(
        f"/api/v1/evaluations/datasets/{dataset_id}/items",
        json={"input": {"prompt": "capital of france"}},
    )
    assert response.status_code == 201

    run = _create_run(client, dataset_id)
    metrics = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute").json()["metrics"]
    assert metrics["scored"] == 0
    assert metrics["errors"] == 1
    assert metrics["coverage"] == 0.0

    results = client.get(f"/api/v1/evaluations/runs/{run['id']}/results").json()["items"]
    assert results[0]["error"]
    assert results[0]["passed"] is False


def test_evaluator_registry_versions_are_scoped_and_listed(client):
    created = client.post(
        "/api/v1/evaluations/evaluators",
        json={"name": "custom_rubric", "kind": "judge", "description": "internal rubric"},
    )
    assert created.status_code == 201
    evaluator_id = created.json()["id"]

    version = client.post(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions",
        json={"version": 1, "config": {"threshold": 0.7}, "calibration": {"n": 0}},
    )
    assert version.status_code == 201
    assert version.json()["code_hash"]

    listed = client.get(f"/api/v1/evaluations/evaluators/{evaluator_id}/versions")
    assert listed.status_code == 200
    assert [item["version"] for item in listed.json()] == [1]

    duplicate = client.post(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions",
        json={"version": 1, "config": {}},
    )
    assert duplicate.status_code == 409
