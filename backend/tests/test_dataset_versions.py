from __future__ import annotations


def _dataset(client, name: str) -> str:
    response = client.post(
        "/api/v1/evaluations/datasets", json={"name": name, "kind": "qa"}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _item(client, dataset_id: str, prompt: str, answer: str) -> None:
    response = client.post(
        f"/api/v1/evaluations/datasets/{dataset_id}/items",
        json={"input": {"prompt": prompt}, "expected": {"answer": answer}},
    )
    assert response.status_code == 201, response.text


def _run(client, dataset_id: str, **overrides) -> dict:
    response = client.post(
        "/api/v1/evaluations/runs",
        json={"dataset_id": dataset_id, "evaluator": "contains", **overrides},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _snapshot(client, dataset_id: str) -> dict:
    response = client.post(f"/api/v1/evaluations/datasets/{dataset_id}/versions")
    assert response.status_code == 201, response.text
    return response.json()


def test_run_creation_pins_a_reusable_snapshot(client):
    dataset_id = _dataset(client, "pinned-qa")
    _item(client, dataset_id, "capital of france", "Paris")

    first = _run(client, dataset_id)
    second = _run(client, dataset_id)

    assert first["dataset_version_id"] == second["dataset_version_id"]
    assert first["dataset_hash"] == second["dataset_hash"]
    assert first["config"]["dataset_version"] == 1

    versions = client.get(f"/api/v1/evaluations/datasets/{dataset_id}/versions").json()
    assert versions["total"] == 1
    assert versions["items"][0]["item_count"] == 1
    assert versions["items"][0]["content_hash"] == first["dataset_hash"]


def test_a_run_can_pin_an_older_version_after_the_dataset_changes(client):
    dataset_id = _dataset(client, "older-version-qa")
    _item(client, dataset_id, "capital of france", "Paris")
    v1 = _snapshot(client, dataset_id)

    _item(client, dataset_id, "capital of japan", "Tokyo")
    v2 = _snapshot(client, dataset_id)
    assert v2["version"] == 2
    assert v2["item_count"] == 2

    run = _run(client, dataset_id, dataset_version_id=v1["id"])
    body = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute").json()
    assert body["status"] == "completed"
    assert body["metrics"]["samples"] == 1
    assert body["metrics"]["dataset_version"] == 1
    assert body["metrics"]["dataset_hash"] == v1["content_hash"]


def test_explicit_snapshot_is_audited_and_listed(client):
    dataset_id = _dataset(client, "audited-versions")
    _item(client, dataset_id, "prompt", "answer")

    version = _snapshot(client, dataset_id)
    assert version["version"] == 1
    assert version["item_count"] == 1

    detail = client.get(
        f"/api/v1/evaluations/datasets/{dataset_id}/versions/{version['id']}"
    )
    assert detail.status_code == 200
    assert detail.json()["content_hash"] == version["content_hash"]

    events = client.get(
        "/api/v1/audit?action=dataset.snapshot_requested"
    ).json()
    assert events["total"] == 1
    assert events["items"][0]["resource_id"] == version["id"]
    assert events["items"][0]["metadata"]["version"] == 1


def test_unknown_version_and_foreign_dataset_are_rejected(client, tenant_b):
    dataset_id = _dataset(client, "scoped-versions")
    _item(client, dataset_id, "prompt", "answer")

    missing = client.post(
        "/api/v1/evaluations/runs",
        json={
            "dataset_id": dataset_id,
            "dataset_version_id": "00000000-0000-0000-0000-000000000000",
        },
    )
    assert missing.status_code == 404

    foreign = client.get(
        f"/api/v1/evaluations/datasets/{dataset_id}/versions", headers=tenant_b
    )
    assert foreign.status_code == 404
