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


def test_dataset_edits_do_not_change_a_pinned_run(client):
    dataset_id = _create_dataset(client, "mutable-qa")
    _add_item(client, dataset_id, "capital of france", "Paris")
    run = _create_run(client, dataset_id)
    assert run["dataset_version_id"]

    _add_item(client, dataset_id, "capital of japan", "Tokyo")

    executed = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute")
    assert executed.status_code == 200
    body = executed.json()
    # The run evaluates its immutable snapshot, not the edited dataset.
    assert body["status"] == "completed"
    assert body["metrics"]["samples"] == 1
    assert body["metrics"]["dataset_version"] == 1
    assert body["metrics"]["dataset_hash"] == run["dataset_hash"]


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


def _create_judge(client, config: dict | None = None) -> tuple[str, str]:
    evaluator = client.post(
        "/api/v1/evaluations/evaluators",
        json={"name": "judge", "kind": "judge", "description": "calibration test judge"},
    )
    assert evaluator.status_code == 201
    evaluator_id = evaluator.json()["id"]
    version = client.post(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions",
        json={
            "version": 1,
            "config": {
                "scale": 5,
                "threshold": 0.6,
                "calibration_min_samples": 2,
                **(config or {}),
            },
        },
    )
    assert version.status_code == 201
    return evaluator_id, version.json()["id"]


def _calibration_dataset(client, name: str = "judge-calibration") -> str:
    dataset_id = _create_dataset(client, name)
    for candidate, reference, label in (
        ("Paris", "Paris", 1),
        ("London", "Paris", 0),
    ):
        response = client.post(
            f"/api/v1/evaluations/datasets/{dataset_id}/items",
            json={
                "input": {"answer": candidate},
                "expected": {"answer": reference, "label": label},
            },
        )
        assert response.status_code == 201
    return dataset_id


def test_groundedness_run_does_not_require_a_reference_answer(client):
    dataset_id = _create_dataset(client, "grounding-qa")
    response = client.post(
        f"/api/v1/evaluations/datasets/{dataset_id}/items",
        json={
            "input": {
                "prompt": "capital of france",
                "context": "Paris is the capital of France.",
            }
        },
    )
    assert response.status_code == 201

    run = _create_run(client, dataset_id, evaluator="groundedness")
    body = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute").json()
    assert body["status"] == "completed"
    assert body["metrics"]["scored"] == 1
    assert body["metrics"]["score_mean"] == 1.0
    assert body["metrics"]["evaluator"] == "groundedness"


def test_retrieval_run_scores_against_expected_documents(client):
    dataset_id = _create_dataset(client, "retrieval-qa")
    response = client.post(
        f"/api/v1/evaluations/datasets/{dataset_id}/items",
        json={
            "input": {"prompt": "find documents", "retrieved": ["doc-a", "doc-b"]},
            "expected": {"documents": ["doc-a", "doc-c"]},
        },
    )
    assert response.status_code == 201

    run = _create_run(client, dataset_id, evaluator="retrieval")
    body = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute").json()
    assert body["status"] == "completed"
    assert body["metrics"]["scored"] == 1
    assert body["metrics"]["score_mean"] == 0.5

    results = client.get(f"/api/v1/evaluations/runs/{run['id']}/results").json()["items"]
    assert results[0]["details"]["relevant_retrieved"] == 1
    assert results[0]["details"]["f1"] == 0.5


def test_uncalibrated_judge_run_fails_with_a_clear_error(client):
    _create_judge(client)
    dataset_id = _create_dataset(client, "uncalibrated-judge")
    _add_item(client, dataset_id, "capital of france", "Paris")

    run = _create_run(client, dataset_id, evaluator="judge")
    body = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute").json()

    assert body["status"] == "failed"
    assert "not calibrated" in body["metrics"]["error"]
    assert "calibrate" in body["metrics"]["error"]
    assert body["metrics"]["evaluator_calibration"] == {}


def test_judge_calibration_persists_metrics_and_enables_runs(client):
    evaluator_id, version_id = _create_judge(client)
    calibration_dataset = _calibration_dataset(client)

    too_few = client.post(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions/{version_id}/calibrate",
        json={"dataset_id": calibration_dataset, "min_samples": 5},
    )
    assert too_few.status_code == 200
    assert too_few.json()["calibrated"] is False
    assert too_few.json()["scored"] == 2

    calibrated = client.post(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions/{version_id}/calibrate",
        json={"dataset_id": calibration_dataset, "min_samples": 2},
    )
    assert calibrated.status_code == 200
    summary = calibrated.json()
    assert summary["calibrated"] is True
    assert summary["scored"] == 2
    assert summary["errors"] == 0
    assert summary["confusion"] == {
        "true_positive": 1,
        "false_positive": 1,
        "true_negative": 0,
        "false_negative": 0,
    }
    assert summary["agreement"] == 0.5
    assert summary["precision"] == 0.5
    assert summary["recall"] == 1.0

    versions = client.get(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions"
    ).json()
    assert versions[0]["calibration"]["calibrated"] is True

    dataset_id = _create_dataset(client, "calibrated-judge-run")
    _add_item(client, dataset_id, "capital of france", "Paris")
    run = _create_run(client, dataset_id, evaluator="judge")
    body = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute").json()

    assert body["status"] == "completed"
    assert body["metrics"]["evaluator"] == "judge"
    assert body["metrics"]["evaluator_calibration"]["calibrated"] is True


def test_calibration_is_rejected_for_non_judge_evaluators(client):
    evaluator = client.post(
        "/api/v1/evaluations/evaluators",
        json={"name": "contains", "kind": "reference", "description": "deterministic"},
    )
    assert evaluator.status_code == 201
    evaluator_id = evaluator.json()["id"]
    version = client.post(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions",
        json={"version": 1, "config": {}},
    )
    assert version.status_code == 201
    dataset_id = _calibration_dataset(client)

    response = client.post(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions/"
        f"{version.json()['id']}/calibrate",
        json={"dataset_id": dataset_id},
    )
    assert response.status_code == 400
    assert "judge" in response.json()["detail"]


def test_evaluator_registry_versions_are_scoped_and_listed(client):
    created = client.post(
        "/api/v1/evaluations/evaluators",
        json={"name": "custom_rubric", "kind": "judge", "description": "internal rubric"},
    )
    assert created.status_code == 201
    evaluator_id = created.json()["id"]

    version = client.post(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions",
        json={
            "version": 1,
            "config": {"threshold": 0.7},
            "calibration": {"calibrated": True, "agreement": 1.0},
        },
    )
    assert version.status_code == 201
    assert version.json()["code_hash"]
    # Calibration is only writable through the calibration endpoint; a client cannot
    # declare a version calibrated.
    assert version.json()["calibration"] == {}

    listed = client.get(f"/api/v1/evaluations/evaluators/{evaluator_id}/versions")
    assert listed.status_code == 200
    assert [item["version"] for item in listed.json()] == [1]

    duplicate = client.post(
        f"/api/v1/evaluations/evaluators/{evaluator_id}/versions",
        json={"version": 1, "config": {}},
    )
    assert duplicate.status_code == 409
