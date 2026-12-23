from __future__ import annotations

from prometheus_client import REGISTRY


def _requests(method: str, path: str, status: str) -> float:
    return (
        REGISTRY.get_sample_value(
            "aether_http_requests_total",
            {"method": method, "path": path, "status": status},
        )
        or 0.0
    )


def test_http_metrics_use_the_route_template(client):
    before = _requests("GET", "/api/v1/health/ready", "200")

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert _requests("GET", "/api/v1/health/ready", "200") == before + 1


def test_unmatched_paths_share_one_label(client):
    before = _requests("GET", "unmatched", "404")

    assert client.get("/api/v1/not-a-real-route").status_code == 404
    assert client.get("/also-not-a-route").status_code == 404

    assert _requests("GET", "unmatched", "404") == before + 2


def test_resource_ids_are_collapsed_to_a_placeholder(client):
    import uuid

    path = "/api/v1/traces/{id}"
    before = _requests("GET", path, "404")

    assert client.get(f"/api/v1/traces/{uuid.uuid4()}").status_code == 404

    assert _requests("GET", path, "404") == before + 1

