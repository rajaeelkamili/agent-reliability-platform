# Operational Runbooks

## Backup and restore

- Database: `pg_dump -Fc -h $PGHOST -U $PGUSER $PGDATABASE > aether.dump`
- Restore: `pg_restore -h $PGHOST -U $PGUSER -d $PGDATABASE aether.dump`
- Verify: run `alembic upgrade head` then `alembic check` against the restored DB.
- Object storage (if added later) is not covered by this dump.

## Key rotation

1. Rotate from the console (**Workspace → API keys**) or `POST /api/v1/auth/keys/{id}/rotate`.
   The old key is revoked immediately and the new raw key is returned once.
2. Or create a new key with the required scopes (`ingest`, `read`, `admin`), update clients, then
   revoke the old key.
3. Revoked keys are rejected immediately; expired keys (`expires_at`) are rejected too.
4. Audit: `POST /auth/keys` returns the prefix only after creation; watch application logs for 401s
   and the `last_used_at` column for stale keys.
5. Treat the raw key as a secret: the server stores only its SHA-256 hash and display prefix.

## Incident response

- Check `/health/live` and `/health/ready`.
- Scrape `/metrics` (Prometheus) for `http_requests_total`, error rates, and latency.
- Inspect structured logs by `request_id` (propagated via `X-Request-ID`).
- For a bad deploy: roll back the container image; the DB schema is forward-only
  (use `alembic downgrade` only in emergencies, with a backup).

## Worker operations

- Start: `python -m app.workers.worker` (Compose service `worker`).
- Inspect the stream: `redis-cli XINFO STREAM aether:jobs` and
  `redis-cli XPENDING aether:jobs aether-workers`.
- A failed job is re-published with an incremented attempt count and acknowledged after the retry is
  queued. After `WORKER_MAX_ATTEMPTS` it is copied to `WORKER_DEAD_LETTER_STREAM` with the error and
  the original entry is acknowledged. Inspect with `redis-cli XRANGE aether:jobs:dead - +`.
- Retries are at-least-once. Ingest batches and run ids are idempotent, so duplicates are safe; a
  crash between re-publishing and acknowledging can duplicate a job.
- Metrics: the worker serves `/metrics` on `WORKER_METRICS_PORT` (9100). Watch
  `aether_worker_jobs_total{outcome="dead_letter"}` and job duration.
- The worker reuses the API services, so a stuck `status=running` row means the process died mid-run;
  re-execute the run after confirming it is not still processing.

## Retention operations

- Preview: `python -m app.jobs.retention --dry-run` or `POST /api/v1/admin/retention/run`
  with `{ "dry_run": true }`.
- Apply: set `RETENTION_ENABLED=true` and run the job on a schedule (daily recommended).
  Compose includes a `scheduler` service that runs retention and the archive scan on
  `RETENTION_INTERVAL_SECONDS` / `ARCHIVE_VERIFY_INTERVAL_SECONDS` (default daily; `0`
  disables a job). Outside Compose, point cron or a systemd timer at the same modules.
- Global defaults come from `RETENTION_*` (`RETENTION_TRACE_DAYS`, `RETENTION_EVAL_RUN_DAYS`, ...);
  a value `<= 0` keeps that table forever. A tenant can override any window through
  `PATCH /api/v1/admin/retention`; `null` inherits the global value and `0` keeps forever.
- The Settings console exposes the same overrides, a preview, a run-now action and the legal hold.
- Legal hold blocks every deletion for that tenant until released and records the reason, actor and
  timestamp. `run` reports `legal_hold=true` and zero counts.
- Registry and governance rows (models, datasets, evaluators, SLOs, budgets) are never purged.
- Deleting a trace cascades its spans and failures.
- Every retention run and policy change is written to `audit_events` and is never purged.
  `GET /api/v1/audit` lists the tenant's history; the runtime role cannot update or delete it.

### Cold archive

- Set `ARCHIVE_ENABLED=true` and `ARCHIVE_DIR` to a durable path (Compose mounts the
  `archives` volume at `/data/archive` for the API and worker). With archiving on, an
  expired-trace purge first writes the traces and their spans to
  `<tenant>/dt=<YYYY-MM>/<archive-id>.ndjson.gz`, then deletes them in the same
  transaction. If the write fails, the purge is rolled back — data is never deleted
  without a recorded copy.
- Every archive has one append-only manifest in `telemetry_archives` with the object
  path, gzip size, SHA-256 and trace/span counts. The runtime role can insert and read
  manifests but cannot update or delete them.
- `GET /api/v1/admin/archive` lists manifests; `GET /api/v1/admin/archive/{id}` returns
  one. `POST /api/v1/admin/archive/{id}/verify` re-reads the object and compares the
  checksum, size and record counts — use it after a restore or storage move.
- `GET /api/v1/admin/archive/traces/{trace_id}` retrieves a trace and its spans from cold
  storage after it has left the hot tables. The append-only `archive_trace_entries` index
  resolves the trace to one archive object, so retrieval does not scan the archive. A
  missing object returns `503` rather than a false `404`. The Settings console exposes the
  same lookup by full trace UUID, with tokens, cost, archive size and the first spans.
- `POST /api/v1/admin/retention/run` with `dry_run=true` reports the number of traces and
  spans that would be archived without writing an object.
- `ARCHIVE_BACKEND=local` (default) writes under `ARCHIVE_DIR` and Compose mounts the
  `archives` volume. `ARCHIVE_BACKEND=s3` writes to `ARCHIVE_S3_BUCKET` under
  `ARCHIVE_S3_PREFIX` through the AWS credential chain (`AWS_*`, profile or instance role);
  set `ARCHIVE_S3_ENDPOINT_URL` for MinIO/R2 and install the extra with
  `pip install '.[s3]'`. Manifests store tenant-relative paths, so changing the bucket or
  prefix does not rewrite history.
- The storage interface (`put_file`/`read`) keeps the retention flow independent of the
  backend; the manifest table remains the index of record.
- Run `python -m app.jobs.archive_verify` (optionally `--tenant <id>`) on a schedule to
  detect bit rot or a bad storage move. It re-reads every object and compares checksum,
  size, record shape and counts with the manifest, prints a JSON summary, and exits `1`
  if any archive is missing, malformed or damaged. Counters are exposed as
  `aether_archive_verifications_total{outcome="ok"|"damaged"}`. The job returns
  `{"enabled": false}` and exits `0` when archiving is disabled.
- ClickHouse is still gated by the measured triggers in ADR 0001. The archive is the
  supported cold tier until then, and it can be re-ingested into a columnar store
  without changing the retention contract.

## Columnar-store decision

- Run `python scripts/clickhouse_trigger_report.py` (from `backend`) to measure the current
  load: telemetry bytes, spans over 14 days, observed window, ingest rate and a p95 sample of
  the trace-list query. It evaluates the ADR thresholds and prints JSON; it does not deploy
  or contact ClickHouse.
- The ingest trigger counts only when the database holds at least two consecutive weeks of
  evidence. A short burst is reported but does not justify migration.
- Any hit still needs a published load test (`docs/load-testing.md`) before adoption. The
  archive is the backfill source and `telemetry_archives` stays the index of record.

## Monitoring stack

- Compose runs Prometheus (`:9090`) and Grafana (`:3000`). The Grafana admin password comes from
  `GRAFANA_ADMIN_PASSWORD` (default `admin`; change it outside local dev).
- The **AETHER overview** dashboard is provisioned from
  `infra/grafana/dashboards/aether-overview.json`. It shows request rate by normalized path, p95
  latency, 5xx ratio, worker outcomes and duration, and process memory.
- Prometheus scrapes the API at `backend:8000/metrics` and the worker at `worker:9100/metrics`.
- Worker alerts worth setting: any `aether_worker_jobs_total{outcome="dead_letter"}` increase, and a
  sustained rise in `aether_worker_job_duration_seconds` p95.
- Capacity measurements: see [load-testing.md](load-testing.md).

## Scaling notes

- Ingestion and evaluation/benchmark runs are synchronous by default. Set `ASYNC_INGESTION=true`
  and/or `ASYNC_EXECUTION=true` to queue them; scale workers with distinct `WORKER_CONSUMER` names
  sharing the same group.
- The SDK buffers traces and flushes at `batch_size`; tune per workload.
- PostgreSQL partitioning is deferred (see ADR 0001); revisit at > 100M spans.
- Rate limits are shared through Redis (`RATE_LIMIT_REDIS_*`). A log line
  `shared rate limiter unavailable; falling back to local counter` means Redis is unreachable and
  each replica is enforcing its own budget until it recovers; check `REDIS_URL` and Redis health.

## Disaster recovery

We drill the restore path instead of trusting a backup that was never opened.

- RPO: last successful `pg_dump` (schedule hourly).
- RTO: restore + `alembic upgrade head` + smoke test `/api/v1/health/ready`.
- `backend/scripts/dr_drill.py` dumps the source database, restores it into a scratch
  `<db>_dr_drill` database, and verifies the copy before dropping it:
  - `alembic_version` matches the current head;
  - every tenant table has RLS enabled, forced, and carries the `tenant_isolation` policy,
    and any new `tenant_id` table that is not covered is reported;
  - `aether_app` has only `SELECT`/`INSERT` on `audit_events` and `dataset_versions`;
  - row counts match the source for every table.
- Run it locally with `python backend/scripts/dr_drill.py` (Docker container mode by default,
  `--container <name>` to override) or against an existing restored copy with
  `--verify-only postgresql://...`. CI runs the full dump → restore → verify path.
- Tenant isolation uses application filters plus PostgreSQL RLS. RLS is enforced only when
  `DATABASE_APP_URL` is a non-owner role; Compose provisions `aether_app` for this. The drill
  reports `SKIP` for the privilege checks when that role is absent.

## Security checklist

- `AUTH_REQUIRED=true` in production.
- Rotate `BOOTSTRAP_API_KEY` after creating scoped keys; remove static keys.
- Never log raw API keys or prompt/output payloads (redaction is enforced).
- Run `pytest` + `ruff` + `alembic check` in CI before deploy.
