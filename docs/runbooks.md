# Operational Runbooks

## Backup and restore

- Database: `pg_dump -Fc -h $PGHOST -U $PGUSER $PGDATABASE > aether.dump`
- Restore: `pg_restore -h $PGHOST -U $PGUSER -d $PGDATABASE aether.dump`
- Verify: run `alembic upgrade head` then `alembic check` against the restored DB.
- Object storage (if added later) is not covered by this dump.

## Key rotation

1. Create a new API key with the required scopes (`ingest`, `read`, `admin`).
2. Update clients to use the new key.
3. Revoke the old key (`revoked_at = now()`); revoked keys are rejected immediately.
4. Audit: `GET /api/v1/...` is not key-specific; check application logs for 401s.

## Incident response

- Check `/health/live` and `/health/ready`.
- Scrape `/metrics` (Prometheus) for `http_requests_total`, error rates, and latency.
- Inspect structured logs by `request_id` (propagated via `X-Request-ID`).
- For a bad deploy: roll back the container image; the DB schema is forward-only
  (use `alembic downgrade` only in emergencies, with a backup).

## Scaling notes

- Ingestion is synchronous batch; for high throughput add a worker queue (Redis/Postgres)
  in front of `ingest_batch` and keep the idempotency key per batch.
- The SDK buffers traces and flushes at `batch_size`; tune per workload.
- PostgreSQL partitioning is deferred (see ADR 0001); revisit at > 100M spans.

## Disaster recovery

- RPO: last successful `pg_dump` (schedule hourly).
- RTO: restore + `alembic upgrade head` + smoke test `/health/ready`.
- Tenant isolation is application-level today; PostgreSQL RLS is planned as
  defense-in-depth (see threat model).

## Security checklist

- `AUTH_REQUIRED=true` in production.
- Rotate `BOOTSTRAP_API_KEY` after creating scoped keys; remove static keys.
- Never log raw API keys or prompt/output payloads (redaction is enforced).
- Run `pytest` + `ruff` + `alembic check` in CI before deploy.
