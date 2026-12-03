from __future__ import annotations


def _model_id(client) -> str:
    response = client.get("/api/v1/models")
    assert response.status_code == 200
    return response.json()["items"][0]["id"]


def _dataset(client, name: str) -> str:
    response = client.post(
        "/api/v1/evaluations/datasets", json={"name": name, "kind": "qa"}
    )
    assert response.status_code == 201
    dataset_id = response.json()["id"]
    for prompt, answer in (
        ("capital of france", "Paris"),
        ("capital of italy", "Rome"),
    ):
        item = client.post(
            f"/api/v1/evaluations/datasets/{dataset_id}/items",
            json={"input": {"prompt": prompt}, "expected": {"answer": answer}},
        )
        assert item.status_code == 201
    return dataset_id


def _run(client, name: str, model_id: str, **config) -> dict:
    response = client.post(
        "/api/v1/benchmarks/runs",
        json={
            "name": name,
            "dataset": name,
            "config": {"model_ids": [model_id], "evaluator": "contains", **config},
        },
    )
    assert response.status_code == 201
    return response.json()


def test_benchmark_reports_trials_percentiles_and_confidence(client):
    model_id = _model_id(client)
    _dataset(client, "bench-qa")
    run = _run(client, "bench-qa", model_id, trials=2, seed=11)
    assert run["dataset_hash"]

    executed = client.post(f"/api/v1/benchmarks/runs/{run['id']}/execute")
    assert executed.status_code == 200
    assert executed.json()["status"] == "completed"

    results = client.get(f"/api/v1/benchmarks/runs/{run['id']}/results")
    assert results.status_code == 200
    result = results.json()[0]
    assert result["trials"] == 2
    assert result["samples"] == 2
    assert result["score_mean"] == 0.5
    assert result["accuracy"] == 0.5
    assert result["simulation"] is True
    assert result["latency_ms_p99"] >= result["latency_ms_p95"] >= result["latency_ms_p50"]
    assert 0.0 <= result["score_ci95_low"] <= result["score_ci95_high"] <= 1.0
    assert result["details"]["dataset_hash"] == run["dataset_hash"]
    assert result["details"]["provider_mode"] == "simulation"
    assert result["details"]["evaluator_version"] == 1


def test_benchmark_rerun_is_reproducible(client):
    model_id = _model_id(client)
    _dataset(client, "bench-repro")
    run = _run(client, "bench-repro", model_id, trials=2, seed=3)

    first = client.post(f"/api/v1/benchmarks/runs/{run['id']}/execute").json()
    first_result = client.get(f"/api/v1/benchmarks/runs/{run['id']}/results").json()[0]
    second = client.post(f"/api/v1/benchmarks/runs/{run['id']}/execute").json()
    second_result = client.get(f"/api/v1/benchmarks/runs/{run['id']}/results").json()[0]

    assert first["status"] == second["status"] == "completed"
    assert first_result["score_mean"] == second_result["score_mean"]
    assert first_result["score_ci95_low"] == second_result["score_ci95_low"]
    assert first_result["score_ci95_high"] == second_result["score_ci95_high"]


def test_benchmark_fails_when_dataset_changes(client):
    model_id = _model_id(client)
    dataset_id = _dataset(client, "bench-mutable")
    run = _run(client, "bench-mutable", model_id)

    added = client.post(
        f"/api/v1/evaluations/datasets/{dataset_id}/items",
        json={"input": {"prompt": "capital of japan"}, "expected": {"answer": "Tokyo"}},
    )
    assert added.status_code == 201

    executed = client.post(f"/api/v1/benchmarks/runs/{run['id']}/execute").json()
    assert executed["status"] == "failed"
    assert "changed" in executed["config"]["error"]
