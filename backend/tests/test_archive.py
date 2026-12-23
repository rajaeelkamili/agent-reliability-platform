from __future__ import annotations

import asyncio
import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import update

from app.config import settings
from app.db.session import SessionLocal
from app.models.trace import AgentTrace


def test_local_store_rejects_paths_outside_the_root(tmp_path):
    from app.services.archive import LocalArchiveStore

    store = LocalArchiveStore(tmp_path)
    for name in ("../escape", "/etc/passwd", "a/../../escape"):
        try:
            store.read(name)
        except ValueError:
            continue
        raise AssertionError(f"{name!r} was accepted")


def _create_trace(client, agent: str) -> str:
    response = client.post("/api/v1/traces", json={"agent_name": agent, "status": "completed"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _add_span(client, trace_id: str, name: str, payload: dict | None = None) -> dict:
    body = {
        "trace_id": trace_id,
        "name": name,
        "kind": "llm",
        "input": payload or {"prompt": "hello"},
        "output": {"text": "world"},
    }
    response = client.post("/api/v1/traces/spans", json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def _age_trace(trace_id: str, days: int) -> None:
    async with SessionLocal() as db:
        await db.execute(
            update(AgentTrace)
            .where(AgentTrace.id == trace_id)
            .values(started_at=datetime.now(UTC) - timedelta(days=days))
        )
        await db.commit()


def _enable_archive(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(settings, "archive_enabled", True)
    monkeypatch.setattr(settings, "archive_dir", str(tmp_path / "archive"))


def test_retention_archives_before_purging(client, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "archived-agent")
    _add_span(client, old_id, "plan")
    _add_span(client, old_id, "answer", {"prompt": "keep me"})
    recent_id = _create_trace(client, "recent-agent")
    _add_span(client, recent_id, "recent-span")
    asyncio.run(_age_trace(old_id, days=400))

    response = client.post("/api/v1/admin/retention/run", json={})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["purged"]["traces"] == 1
    archive = body["archive"]
    assert archive["trace_count"] == 1
    assert archive["span_count"] == 2
    assert archive["size_bytes"] > 0
    assert len(archive["sha256"]) == 64
    assert archive["window_started_at"] is not None

    # The archive is the proof the data was captured before deletion.
    assert client.get(f"/api/v1/traces/{old_id}").status_code == 404
    assert client.get(f"/api/v1/traces/{recent_id}").status_code == 200

    listed = client.get("/api/v1/admin/archive").json()
    assert listed["total"] == 1
    item = listed["items"][0]
    assert item["id"] == archive["id"]
    assert item["trace_count"] == 1
    assert item["span_count"] == 2

    stored = Path(settings.archive_dir) / item["path"]
    assert stored.exists()
    records = [
        json.loads(line)
        for line in gzip.decompress(stored.read_bytes()).decode("utf-8").splitlines()
    ]
    trace_records = [record for record in records if record["type"] == "trace"]
    span_records = [record for record in records if record["type"] == "span"]
    assert len(trace_records) == 1
    assert len(span_records) == 2
    assert trace_records[0]["record"]["agent_name"] == "archived-agent"
    assert span_records[1]["record"]["input"] == {"prompt": "keep me"}

    verified = client.post(f"/api/v1/admin/archive/{item['id']}/verify")
    assert verified.status_code == 200, verified.text
    assert verified.json()["ok"] is True
    assert verified.json()["trace_count_actual"] == 1


def test_dry_run_does_not_write_an_archive(client, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "dry-run-archive")
    _add_span(client, old_id, "span")
    asyncio.run(_age_trace(old_id, days=400))

    body = client.post("/api/v1/admin/retention/run", json={"dry_run": True}).json()
    assert body["dry_run"] is True
    assert body["purged"]["traces"] == 1
    assert body["archive"]["trace_count"] == 1
    assert body["archive"]["sha256"] is None
    assert body["archive"]["id"] is None

    assert client.get(f"/api/v1/traces/{old_id}").status_code == 200
    assert client.get("/api/v1/admin/archive").json()["total"] == 0
    archive_dir = Path(settings.archive_dir)
    assert not archive_dir.exists() or not any(archive_dir.rglob("*"))


def test_verify_reports_tampering(client, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "tamper-agent")
    _add_span(client, old_id, "span")
    asyncio.run(_age_trace(old_id, days=400))
    archive = client.post("/api/v1/admin/retention/run", json={}).json()["archive"]

    stored = Path(settings.archive_dir) / archive["path"]
    stored.write_bytes(b"not the archived bytes")

    result = client.post(f"/api/v1/admin/archive/{archive['id']}/verify")
    assert result.status_code == 200
    body = result.json()
    assert body["ok"] is False
    assert "sha256 mismatch" in body["problems"]
    assert "size mismatch" in body["problems"]


def test_verify_reports_a_missing_object(client, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "missing-object-agent")
    asyncio.run(_age_trace(old_id, days=400))
    archive = client.post("/api/v1/admin/retention/run", json={}).json()["archive"]

    (Path(settings.archive_dir) / archive["path"]).unlink()

    body = client.post(f"/api/v1/admin/archive/{archive['id']}/verify").json()
    assert body["ok"] is False
    assert "archive object missing" in body["problems"]


def test_verify_reports_malformed_records(client, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "malformed-archive-agent")
    asyncio.run(_age_trace(old_id, days=400))
    archive = client.post("/api/v1/admin/retention/run", json={}).json()["archive"]

    # Valid gzip, invalid archive: a record without a type or payload.
    (Path(settings.archive_dir) / archive["path"]).write_bytes(
        gzip.compress(b"{}\n", mtime=0)
    )

    body = client.post(f"/api/v1/admin/archive/{archive['id']}/verify").json()
    assert body["ok"] is False
    assert "unreadable archive" in body["problems"]
    assert client.get(f"/api/v1/admin/archive/traces/{old_id}").status_code == 503


def test_archived_trace_is_retrievable_by_id(client, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "retrievable-agent")
    _add_span(client, old_id, "plan")
    _add_span(client, old_id, "answer", {"prompt": "from cold storage"})
    asyncio.run(_age_trace(old_id, days=400))
    archive = client.post("/api/v1/admin/retention/run", json={}).json()["archive"]

    response = client.get(f"/api/v1/admin/archive/traces/{old_id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["archive"]["id"] == archive["id"]
    assert body["trace"]["agent_name"] == "retrievable-agent"
    assert body["trace"]["id"] == old_id
    assert [span["name"] for span in body["spans"]] == ["plan", "answer"]
    assert body["spans"][1]["input"] == {"prompt": "from cold storage"}


def test_unknown_archived_trace_returns_404(client, monkeypatch, tmp_path):
    import uuid

    _enable_archive(monkeypatch, tmp_path)
    response = client.get(f"/api/v1/admin/archive/traces/{uuid.uuid4()}")
    assert response.status_code == 404


def test_archived_trace_read_requires_enabled_storage(client):
    import uuid

    response = client.get(f"/api/v1/admin/archive/traces/{uuid.uuid4()}")
    assert response.status_code == 409
    assert "disabled" in response.json()["detail"]


def test_archived_trace_returns_503_when_the_object_is_missing(
    client, monkeypatch, tmp_path
):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "gone-object-agent")
    asyncio.run(_age_trace(old_id, days=400))
    archive = client.post("/api/v1/admin/retention/run", json={}).json()["archive"]
    (Path(settings.archive_dir) / archive["path"]).unlink()

    response = client.get(f"/api/v1/admin/archive/traces/{old_id}")
    assert response.status_code == 503


def test_archived_trace_is_tenant_scoped(client, tenant_b, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "scoped-retrieval-agent")
    asyncio.run(_age_trace(old_id, days=400))
    client.post("/api/v1/admin/retention/run", json={})

    response = client.get(f"/api/v1/admin/archive/traces/{old_id}", headers=tenant_b)
    assert response.status_code == 404


def test_archives_are_tenant_scoped(client, tenant_b, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "scoped-agent")
    asyncio.run(_age_trace(old_id, days=400))
    archive = client.post("/api/v1/admin/retention/run", json={}).json()["archive"]

    assert client.get("/api/v1/admin/archive", headers=tenant_b).json()["total"] == 0
    assert (
        client.get(f"/api/v1/admin/archive/{archive['id']}", headers=tenant_b).status_code
        == 404
    )
    # Tenant B's key has no admin scope, so verification is forbidden outright.
    assert (
        client.post(
            f"/api/v1/admin/archive/{archive['id']}/verify", headers=tenant_b
        ).status_code
        == 403
    )


def test_archive_is_skipped_when_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "archive_enabled", False)
    old_id = _create_trace(client, "no-archive-agent")
    asyncio.run(_age_trace(old_id, days=400))

    body = client.post("/api/v1/admin/retention/run", json={}).json()
    assert body["archive"] is None
    assert body["purged"]["traces"] == 1
    assert client.get("/api/v1/admin/archive").json()["total"] == 0


def test_legal_hold_does_not_archive(client, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    old_id = _create_trace(client, "held-archive-agent")
    asyncio.run(_age_trace(old_id, days=400))
    client.patch("/api/v1/admin/retention", json={"legal_hold": True})

    body = client.post("/api/v1/admin/retention/run", json={}).json()
    assert body["legal_hold"] is True
    assert body["archive"] is None
    assert body["purged"]["traces"] == 0
    assert client.get(f"/api/v1/traces/{old_id}").status_code == 200


def _scan_archives():
    from app.services.archive import LocalArchiveStore, verify_all_archives

    async def scan():
        async with SessionLocal() as db:
            return await verify_all_archives(db, LocalArchiveStore(settings.archive_dir))

    return asyncio.run(scan())


def test_verify_all_archives_scans_every_object(client, monkeypatch, tmp_path):
    _enable_archive(monkeypatch, tmp_path)
    first = _create_trace(client, "scan-agent-one")
    asyncio.run(_age_trace(first, days=400))
    first_archive = client.post("/api/v1/admin/retention/run", json={}).json()["archive"]

    second = _create_trace(client, "scan-agent-two")
    asyncio.run(_age_trace(second, days=400))
    second_archive = client.post("/api/v1/admin/retention/run", json={}).json()["archive"]

    healthy = _scan_archives()
    assert healthy == {"checked": 2, "failed": 0, "ok": True, "failures": []}

    damaged = Path(settings.archive_dir) / first_archive["path"]
    data = bytearray(damaged.read_bytes())
    data[-1] ^= 0xFF
    damaged.write_bytes(bytes(data))

    # One bad object is reported, but the scan still checks the other archive.
    summary = _scan_archives()
    assert summary["checked"] == 2
    assert summary["failed"] == 1
    assert summary["ok"] is False
    assert {item["id"] for item in summary["failures"]} == {first_archive["id"]}
    assert "sha256 mismatch" in summary["failures"][0]["problems"]
    assert second_archive["id"] not in {item["id"] for item in summary["failures"]}


def test_archive_verify_job_skips_when_disabled(monkeypatch):
    from app.jobs.archive_verify import _run

    monkeypatch.setattr(settings, "archive_enabled", False)
    result = asyncio.run(_run(None))
    assert result["enabled"] is False
    assert "ARCHIVE_ENABLED" in result["reason"]


def _aws_test_env(monkeypatch) -> None:
    for name, value in {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_EC2_METADATA_DISABLED": "true",
    }.items():
        monkeypatch.setenv(name, value)


def test_s3_backend_archives_verifies_and_retrieves(client, monkeypatch):
    moto = pytest.importorskip("moto")
    boto3 = pytest.importorskip("boto3")
    _aws_test_env(monkeypatch)

    with moto.mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="aether-test-archive")
        monkeypatch.setattr(settings, "archive_enabled", True)
        monkeypatch.setattr(settings, "archive_backend", "s3")
        monkeypatch.setattr(settings, "archive_s3_bucket", "aether-test-archive")
        monkeypatch.setattr(settings, "archive_s3_prefix", "cold")
        monkeypatch.setattr(settings, "archive_s3_region", "us-east-1")
        monkeypatch.setattr(settings, "archive_s3_endpoint_url", "")

        old_id = _create_trace(client, "s3-archive-agent")
        _add_span(client, old_id, "plan")
        asyncio.run(_age_trace(old_id, days=400))

        body = client.post("/api/v1/admin/retention/run", json={}).json()
        archive = body["archive"]
        assert archive["trace_count"] == 1
        assert archive["span_count"] == 1

        key = f"cold/{archive['path']}"
        stored = s3.get_object(Bucket="aether-test-archive", Key=key)["Body"].read()
        records = [
            json.loads(line)
            for line in gzip.decompress(stored).decode("utf-8").splitlines()
        ]
        assert {record["type"] for record in records} == {"trace", "span"}

        verified = client.post(f"/api/v1/admin/archive/{archive['id']}/verify")
        assert verified.status_code == 200, verified.text
        assert verified.json()["ok"] is True

        retrieved = client.get(f"/api/v1/admin/archive/traces/{old_id}")
        assert retrieved.status_code == 200, retrieved.text
        assert retrieved.json()["trace"]["agent_name"] == "s3-archive-agent"

        # A missing S3 object is reported as missing, not as a server error.
        s3.delete_object(Bucket="aether-test-archive", Key=key)
        missing = client.post(f"/api/v1/admin/archive/{archive['id']}/verify")
        assert missing.status_code == 200
        assert "archive object missing" in missing.json()["problems"]


def test_s3_store_rejects_traversal(tmp_path, monkeypatch):
    pytest.importorskip("moto")
    pytest.importorskip("boto3")
    _aws_test_env(monkeypatch)
    from app.services.archive import S3ArchiveStore

    store = S3ArchiveStore("bucket", prefix="cold")
    for name in ("../escape", "/etc/passwd", "a/../../escape"):
        try:
            store.read(name)
        except ValueError:
            continue
        raise AssertionError(f"{name!r} was accepted")
