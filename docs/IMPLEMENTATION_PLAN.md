# Implementation Plan

The plan is phased so each phase has verifiable acceptance criteria. A phase is not complete until
its tests pass and its migration check is clean.

## Phase 0 — Audit and blueprint (complete)

Deliverables: gap analysis, PRD, ADRs, data model, API spec, threat model, architecture, plan.

Acceptance: documents exist and describe the implemented state honestly.

## Phase 1 — Foundations (complete)

Scope:

- Fix packaging (`pyproject.toml` build system and package discovery).
- Add tenant/project/API-key models; scope every row and service query.
- Hashed API keys with `ingest`, `read`, `admin` scopes; auth dependency wired to routes.
- Alembic initial migration; remove `create_all`; readiness probe.
- Request IDs, problem+json errors, structured log redaction, HTTP metrics.
- Deterministic mock provider labelled `simulation`.
- Remove fabricated routing quality and decorative cost recommendations.
- Tenant-scoped analytics, failures, routing, costs, evaluations, benchmarks.
- Tests: health, traces, tenancy/isolation, scopes, routing evidence, costs, failure idempotency.
- CI: install, migrations, `alembic check`, ruff, pytest, frontend build.
- Compose: healthchecks, bootstrap key, migration-on-start.

Acceptance (verified):

- `pytest` 17 passed against an isolated `arp_test` database.
- `ruff check` clean.
- `alembic check` reports no pending operations.
- `pip install ./backend` resolves as `aether-platform-0.2.0`.
- `npm run build` passes.

## Phase 2 — Ingestion and trace reconstruction (core complete)

Implemented:

- `POST /api/v1/ingest/traces` batch endpoint with a required `Idempotency-Key`; replays return
  the stored result, conflicting payloads return `409`, oversized batches return `413`.
- Span upsert by id; spans may arrive before their parent because the parent reference is logical.
- `ingest_batches` table stores the idempotency key, request hash, and result.
- `is_complete`, `otel_trace_id`, and `otel_span_id` columns for partial and OTLP-shaped traces.
- `GET /api/v1/traces/{id}/timeline`: tree depth, self time, percent of trace, critical path, and
  explicit warnings for incomplete traces, orphans, and overlapping siblings.

Verified by tests: duplicate delivery creates no duplicate rows; a child span can arrive before its
parent; an orphan is flagged; critical path and self time match a fixture trace.

Edge protections, retention, the async run worker, and queued ingestion were added in Phase 10
(10.2, 10.3, 10.7). Ingestion supports both synchronous and queued modes.

Still open in this phase:

- Sustained capacity on the reference Compose stack (for example 500 spans/s). The published
  numbers are a single-process local baseline, not a capacity claim. See
  [load-testing.md](load-testing.md).

## Phase 3 — Evaluation engine (core complete)

Implemented:

- `evaluators` and `evaluator_versions` tables with code/config hashes and calibration storage.
- Built-in deterministic/reference evaluators (`exact_match`, `contains`, `token_f1`), a
  provider-backed `judge` with rubric, scale, seed, and temperature, plus `groundedness`,
  `retrieval`, and `safety` evaluators.
- Judge calibration endpoint that scores a labelled dataset and persists agreement, precision,
  recall, F1, and confusion counts on the evaluator version; uncalibrated judge runs fail.
- `safety` records matched categories/counts only, never the matched secret or PII value.
- Per-item `eval_results` rows with score, pass/fail, error, and details.
- Seeded bootstrap confidence intervals over scores.
- Dataset content hashes and versions; a run fails if the dataset changed after creation.
- Explicit errors for missing expected answers, context, retrieved ids, and provider failures;
  coverage is reported.

Still open: human feedback ingestion and a format/JSON-schema evaluator. The async evaluator worker
landed in Phase 10.3.

## Phase 4 — Reproducible benchmarking (core complete)

Implemented:

- Dataset hash manifest, evaluator version, seed, temperature, trials, and provider mode stored on
  each run.
- Repeated trials per item; per-item mean scores; seeded bootstrap confidence intervals.
- Nearest-rank p50/p95/p99 latency, token and cost totals, coverage, and error rate.
- Reruns are deterministic under the mock provider and fail if the dataset changed.
- Results expose `score_mean`, confidence bounds, p99, trials, errors, and simulation.

Still open: report export, a provider error taxonomy, and a published real-provider benchmark.
The worker-based runner landed in Phase 10.3.

## Phase 5 — Reliability analytics, SLOs, RCA (core complete)

Implemented:

- SLOs per tenant/agent with objective, window, latency target, and error-rate target.
- SLO status computed from traces: success/error rate, p95 latency, burn rate, breach reasons, and
  evidence counts. No-data is reported as `no_data`, never as meeting.
- RCA endpoint with trace scope (failed/slow spans, recorded failures, incomplete data) and tenant
  scope (elevated agent failure rate, model span error rate). Hypotheses carry evidence,
  confidence, and an explicit non-causal caveat.
- Existing analytics summary remains trace-derived.

Still open: retry/timeout effectiveness and config-change/deployment correlation.

## Phase 6 — Routing, budgets, policies (core complete)

Implemented:

- Routing policy version, candidate evidence, measured/unmeasured quality, and explicit
  non-relaxation.
- Budgets per agent/project with daily/weekly/monthly periods, spend, utilization, remaining
  budget, alert threshold, and `ok`/`warning`/`exceeded` status.
- Hard-stop budgets block every routing candidate and record the budget in decision evidence.
- Budget status and SLO status endpoints.

Still open: per-task-class measured model statistics, fallback chains, availability probes, and
immutable audit records for budget/policy changes.

## Phase 7 — Experiments and approvals (core complete)

Implemented:

- Experiments with baseline/candidate models, dataset binding, and guardrail thresholds
  (`min_improvement`, `max_regression`).
- Canary modes with traffic percentage (`canary`) or shadow evaluation (`shadow`).
- Stateful lifecycle with approval gates: `draft -> pending_approval -> approved|rejected`,
  `approved -> running`, `running -> completed|rolled_back`, plus `rolled_back` terminal state.
- Approval transitions are recorded as `experiment_events` audit rows with actor and note.
- Regression-triggered rollback: evaluation compares baseline vs candidate `score_mean` and rolls the
  experiment back when the candidate regresses beyond `max_regression`.
- Canary assignment is deterministic per `(experiment, subject)` and bounded by traffic percentage.

Verified by tests: unapproved start returns `409`; approval is required before start; a canary
regression triggers rollback with the decision recorded in `evidence`; assignments stay within the
configured traffic split.

Still open: sequential A/B tests, shadow traffic wired into the routing layer, and a human-in-the-loop
approval workflow outside the admin API.

Acceptance: a canary regression triggers rollback; approval is required and recorded.

## Phase 8 — SDK, docs, demo, hardening (SDK core + OTel bridge complete)

Implemented:

- Synchronous and asynchronous Python SDK (`aether_sdk`, `aether_sdk.async_client`) with nested
  trace/span contexts and automatic parent references.
- Buffered batching, `Idempotency-Key` per flush with retry reuse, and `4xx` fail-fast semantics.
- Recursive secret redaction and field truncation; prompt content stored by default.
- OpenTelemetry exporter bridge (`AetherSpanExporter`) and OpenAI/LangChain auto-instrumentation
  helpers.
- SDK unit tests (`httpx.MockTransport`) and a CI job; live SDK → API → timeline check passed
  locally.

Still open: deeper framework auto-instrumentation, load/security/DR tests, and tested operational
runbooks.

Acceptance: SDK produces an end-to-end trace — met locally; demo and runbooks remain.

## Phase 9 - Console and API contracts (complete)

Implemented:

- Shared design system (`components/ui.tsx`, `lib/format.ts`) with tokens, typography, and
  primitives used by every page.
- Console views for dashboard, traces (waterfall), models, evaluations, benchmarks, routing,
  costs, experiments, failures, and governance (SLOs and budgets).
- Route-level code splitting so the initial bundle stays small.
- Committed OpenAPI snapshot (`docs/openapi.json`) and a test that fails on schema drift.
- Response-shape contract tests pinning the keys the console reads.

Acceptance (verified): `npm run build` passes, the console renders every route with no browser
console errors, `ruff check app tests` passes, `pytest` passes, and `alembic check` is clean.

## Phase 10 - Hardening

Ordered by impact.

### 10.1 Pagination (complete)

Every list endpoint now shares one envelope (`items`, `total`, `limit`, `offset`) via
`app/schemas/pagination.py` and `app/core/pagination.py`. The console unwraps it through
`apiList()` in `frontend/src/lib/api.ts`. Contract tests cover the envelope, `limit`/`offset`
windows, and validation errors.

The console now exposes page controls: `usePagedQuery` follows the server envelope for history
tables (keys, audit, evaluation/benchmark runs, routing decisions), and `useClientPagination`
pages locally filtered collections (traces, failures, experiments, cost recommendations). The
shared `Pagination` component shows the visible range, current page, and disabled edge controls.

### 10.2 Edge protections (complete)

- `RateLimitMiddleware`: per-caller fixed window keyed by a SHA-256 of the API key (falling back to
  client host), `429` with `Retry-After`, health/metrics exempt.
- The window is enforced through Redis (`INCR`+`EXPIRE` in one Lua script) so replicas share a
  single budget. If Redis is unreachable the middleware logs once and falls back to a local counter
  instead of failing requests.
- `BodySizeLimitMiddleware`: `Content-Length` fast path plus streamed byte counting, `413` above
  `MAX_PAYLOAD_BYTES`.
- Both are pure ASGI in `app/core/protection.py` and covered by `tests/test_protection.py`
  (in-process budget, shared Redis budget, fallback, disabled mode, body limits).

### 10.3 Worker and retention (complete)

- `app/workers/queue.py` implements a Redis Streams producer/consumer with a consumer group.
  Jobs carry IDs only; PostgreSQL stays the source of truth.
- `app/workers/runner.py` reuses `evaluation.run_eval` and `benchmarking.run_benchmark`, so
  synchronous and queued executions share one code path.
- `/evaluations/runs/{id}/execute` and `/benchmarks/runs/{id}/execute` return `202` with
  `status=queued` when `ASYNC_EXECUTION=true`; the default remains synchronous.
- `python -m app.workers.worker` runs the consumer; Compose gains a `worker` service.
- `app/services/retention.py` purges traces (cascading spans/failures), eval/benchmark runs,
  routing decisions, idempotency batches and resolved cost recommendations per tenant.
- `python -m app.jobs.retention [--dry-run] [--tenant ID]` runs the scheduled job, gated by
  `RETENTION_ENABLED`; `POST /api/v1/admin/retention/run` is the explicit admin trigger.
- Verified end-to-end with Redis: execute returned `202 queued`, the worker consumed the job,
  and the run finished `completed` with metrics. Covered by `tests/test_worker.py` and
  `tests/test_retention.py`.

### 10.4 API-key management and console sign-in (complete)

- `/auth/me` reports tenant, project, scopes and auth mode; the console prompts for a key when it
  returns `401` and stores it in browser storage only.
- `/auth/keys` supports create (raw key returned once), list (prefix only), revoke and rotate.
  Every operation is admin-scoped and tenant-confined.
- Bootstrap static keys keep working, and the created `bootstrap` row appears in the key list.
- The Settings view manages the lifecycle, shows the current session, and can sign out.
- Covered by `tests/test_auth.py`; verified in the browser against `AUTH_REQUIRED=true`.

### 10.5 Row-level security (complete)

- Migration `4f6a7b8c9d10` enables and forces RLS on all 19 tenant-scoped domain tables with a
  `tenant_id = current_setting('app.tenant_id')` policy; control-plane tables (`tenants`,
  `projects`, `api_keys`) stay outside so authentication can resolve a key first.
- `app.db.session.set_tenant_context()` sets the session value after authentication, and `get_db`
  clears it before and after each request so pooled connections cannot leak a tenant.
- Startup seeding, the worker and the retention job set the context explicitly.
- Runtime traffic uses `DATABASE_APP_URL` when set; Compose provisions a non-owner `aether_app`
  role through `docker/postgres-init.sh`. Owners and superusers bypass RLS, so this matters.
- Covered by `tests/test_rls.py` (read isolation, empty context, cross-tenant write rejection) and
  verified live with the API connected as `aether_app`.

### 10.6 Frontend unit and end-to-end tests (complete)

- Vitest with jsdom and Testing Library covers `lib/format`, `lib/api` (auth header, problem+json
  errors, paginated unwrapping, storage helpers), the `SignIn` gate and the `Settings` key view
  (create, secret-once panel, read-only state). 24 tests, no server needed.
- `vitest.config.ts` is separate from the app build; `tsconfig` type-checks the test files and
  `npm run build` still succeeds.
- Playwright (`frontend/e2e`) signs in with a real key, creates and revokes a key, and walks all
  eleven routes asserting headings and no uncaught page errors. The sign-in spec is skipped when
  `E2E_AUTH_REQUIRED=false`.
- `playwright.config.ts` starts Vite on 5174 and proxies to `E2E_API_URL`; CI gains a unit-test step
  and an `e2e` job with PostgreSQL, a key-enforcing backend and a failure-report artifact.

### 10.7 Queued ingestion and worker delivery (complete)

- `ASYNC_INGESTION=true` makes `POST /ingest/traces` persist the validated payload on the batch and
  enqueue only its id; the response is `202` with `status=queued`.
- `GET /ingest/batches/{id}` reports `queued`, `completed` or `failed` (with `error`), scoped to the
  caller's tenant. Replays while queued return the queue state without enqueueing twice.
- The worker handles `ingest_batch` with the same `process_batch` used synchronously. Batches lock
  their row, record `attempts`, clear the payload on completion and retain it for retries.
- Failed deliveries are re-published with an incremented attempt count; after `WORKER_MAX_ATTEMPTS`
  they are copied to `WORKER_DEAD_LETTER_STREAM` and acknowledged. `aether_worker_jobs_total` and
  `aether_worker_job_duration_seconds` expose outcomes and latency; the worker serves them on
  `WORKER_METRICS_PORT` (9100) and Prometheus scrapes it directly.
- If Redis is unavailable at submit time the API discards the batch and returns `503`, so the same
  `Idempotency-Key` can be retried. Covered by async queue/worker, failure-recording, retry and
  dead-letter tests.

### 10.8 Measured load test and observability dashboard (complete)

- `backend/scripts/load_test.py` is a closed-loop generator for `read`, `ingest` and `mixed` traffic
  with JSON output and an optional error-rate gate.
- [load-testing.md](load-testing.md) publishes the reference environment, raw runs in `docs/load/`,
  and per-mode regression gates. The baseline is explicitly a single-process local measurement, not
  a production capacity claim.
- HTTP metrics now normalise resource ids to `{id}` and collapse unmatched paths to `unmatched`, so
  label cardinality stays bounded. This also fixes labels dropping the `/api/v1` prefix under
  FastAPI's lazy router.
- Compose runs Prometheus and Grafana with provisioning; the **AETHER overview** dashboard charts
  request rate by path, p95 latency, 5xx ratio, worker outcomes and duration, and process memory.
  The worker serves its metrics on `WORKER_METRICS_PORT` (9100).

### 10.10 Per-tenant retention and legal holds (complete)

- Migration `9c1d2e3f4a56` adds `retention_policies`, one row per tenant, with RLS and the same
  `aether_app` grant as the other domain tables.
- Each operational table has an optional day override. `null` inherits the global `RETENTION_*`
  value, `0` keeps that table forever, and a positive value is the tenant window.
- `GET/PATCH /api/v1/admin/retention` read and update the policy; the effective policy resolves
  override over global. The scheduled job and admin run both apply it per tenant.
- Legal hold records reason, actor and timestamp and makes every purge a no-op until released.
- The Settings console shows global/effective windows, edits overrides, previews or runs retention,
  and applies/releases the hold.
- Covered by `tests/test_retention.py` (override extend/shorten, keep-forever, hold, tenant
  scoping, patch semantics, scheduled job).

### 10.11 Immutable audit trail (complete)

- Migration `3f8a1b2c4d57` adds `audit_events` (tenant-scoped, RLS) and revokes `UPDATE`/`DELETE`
  from the `aether_app` runtime role, so history is append-only at the database layer.
- `app/services/audit.py` writes events in the caller's transaction; actors are described as
  `api_key:<id>`, `bootstrap` or `system:retention-job` without exposing key material.
- Recorded: API-key create/rotate/revoke, retention policy updates, and every retention run
  (manual or scheduled) with dry-run, legal-hold and per-table counts.
- `GET /api/v1/audit` lists events newest first with `action`, `resource_type` and `resource_id`
  filters; the Settings console shows the latest ten.
- Covered by `tests/test_audit.py` (key lifecycle, policy/run events, system actor, tenant
  scoping, pagination).

### 10.12 Immutable dataset versions (complete)

- Migration `5a7c9e2b4d61` adds `dataset_versions` (tenant-scoped, RLS, runtime role limited to
  SELECT/INSERT) and links `eval_runs.dataset_version_id`.
- `POST /evaluations/datasets/{id}/versions` snapshots the current items; unchanged content returns
  the existing version, so repeated runs reuse one hash. Listing and detail endpoints are paginated.
- `create_run` always pins a version (the newest by default, or an explicit `dataset_version_id`) and
  `run_eval` reads the snapshot instead of live items, so editing a dataset no longer invalidates or
  changes an in-flight or historical run. `metrics` reports the version and hash used.
- Covered by `tests/test_dataset_versions.py` and the updated `tests/test_evaluation.py`.

### 10.13 Disaster-recovery drill (complete)

- `backend/scripts/dr_drill.py` dumps the source database, restores into a scratch database, and
  verifies the copy: Alembic head, RLS enabled/forced with the `tenant_isolation` policy on every
  tenant table (and detection of uncatalogued `tenant_id` tables), append-only grants for
  `audit_events`/`dataset_versions`, and row-count parity.
- Supports local `pg_dump`/`pg_restore` or Docker (`--container`), a `--verify-only` mode for a
  restored copy, `--keep` for inspection, and `--role` for the runtime role.
- `tests/test_dr.py` covers row parity, a healthy migrated database, and a wrong revision.
- CI's `dr` job provisions the runtime role, migrates, and runs the full dump → restore → verify
  path against a disposable PostgreSQL service.

### 10.14 Cold telemetry archive (complete)

- Migration `c7d8e9f0a1b2` adds append-only `telemetry_archives` (RLS; runtime role limited to
  SELECT/INSERT) storing the object path, gzip size, SHA-256, window and trace/span counts.
- With `ARCHIVE_ENABLED=true`, retention writes expired traces and their spans to
  `<tenant>/dt=<YYYY-MM>/<archive-id>.ndjson.gz` **before** deleting them, in the same
  transaction. A failed write rolls the purge back.
- `GET /api/v1/admin/archive`, `GET /api/v1/admin/archive/{id}` and
  `POST /api/v1/admin/archive/{id}/verify` expose manifests and checksum/count verification.
- `LocalArchiveStore` is the default (`ARCHIVE_DIR`, mounted as the `archives` volume in
  Compose); `put_file`/`read` is the seam for S3/MinIO. ClickHouse remains gated by ADR 0001's
  measured triggers.
- Covered by `tests/test_archive.py` (archive-before-purge, dry run, tamper detection, tenant
  scoping, disabled storage, legal hold) and the Settings console lists and verifies archives.
- The DR drill now also checks `telemetry_archives` RLS and append-only grants.

### 10.15 Archived trace retrieval (complete)

- Migration `d8e9f0a1b2c3` adds append-only `archive_trace_entries` (RLS; runtime role limited to
  SELECT/INSERT) indexing `(archive_id, trace_id)` with the tenant and start time.
- Archiving writes the index rows with the manifest, so a trace id resolves to exactly one object.
- `GET /api/v1/admin/archive/traces/{trace_id}` reads that object and returns the trace plus its
  spans in the same shape as the hot endpoints. Unknown traces return `404`; a missing or corrupt
  object returns `503`; disabled storage returns `409`.
- Covered by `tests/test_archive.py` (retrieval, unknown trace, disabled storage, missing object,
  tenant scoping). The DR drill verifies the new table's RLS and append-only grants.

### 10.16 Scheduled archive integrity scan (complete)

- `app/services/archive.py` exposes `verify_all_archives`, which checks every manifest and keeps
  going past a damaged object; `verify_archive` shares the same row-level check. A valid gzip with
  malformed records is reported as unreadable instead of raising.
- `python -m app.jobs.archive_verify [--tenant ID]` re-reads each object, compares size, SHA-256
  and trace/span counts, prints a JSON summary, and exits `1` when anything is missing or damaged.
  It exits `0` with `{"enabled": false}` when archiving is off.
- `aether_archive_verifications_total{outcome}` records healthy and damaged objects.
- Covered by `tests/test_archive.py` (two archives, one corrupted, scan continues and reports it;
  malformed records are rejected; disabled job skips cleanly).

### 10.17 Console cold-archive retrieval (complete)

- The Settings **Cold archive** card is always visible to read scope, shows an empty state when no
  manifests exist, and keeps the admin checksum verification action.
- A trace-id field validates UUIDs client-side and calls
  `GET /api/v1/admin/archive/traces/{trace_id}`; the result shows agent/status, tokens, cost,
  archive size and time, and the first spans from the object.
- API errors (disabled storage, missing object, unknown trace) render inline instead of a blank
  drawer.
- Covered by `Settings.test.tsx` (lookup enables only for a valid UUID, result renders, checksum
  verification still works).

### 10.18 S3-compatible archive backend (complete)

- `ARCHIVE_BACKEND=s3` selects `S3ArchiveStore`: AWS S3, MinIO or R2 through `boto3`
  (optional `[s3]` extra), bucket + optional prefix, endpoint override and standard AWS
  credential chain. Object names stay tenant-relative in manifests, so the bucket/prefix is
  deployment configuration rather than archive data.
- `boto3`/`moto` are test dependencies; `tests/test_archive.py` runs the full retention →
  upload → verify → retrieve path against an in-process S3 mock and checks missing objects
  map to `archive object missing`. Path traversal is rejected before any request.
- Read failures distinguish missing (`FileNotFoundError`) from unreadable (`OSError`);
  verification and retrieval return the same shapes for local and S3.
- Compose and `.env.example` expose the backend, bucket, prefix, endpoint and region; the
  local `archives` volume remains the default.

### 10.19 Scheduled maintenance process (complete)

- `python -m app.jobs.scheduler` runs retention and the cold-archive integrity scan on
  `RETENTION_INTERVAL_SECONDS` / `ARCHIVE_VERIFY_INTERVAL_SECONDS` (default 86400, `0` disables).
- Jobs still honour their own gates (`RETENTION_ENABLED`, `ARCHIVE_ENABLED`); a failing run is
  logged and does not stop the loop or the other job.
- `SCHEDULER_RUN_ON_START` runs due jobs immediately, otherwise the first run waits one interval.
- Compose gains a `scheduler` service with the archive volume and S3/retention env; the loop
  remains usable under cron or systemd outside Compose.
- Covered by `tests/test_scheduler.py` (disabled intervals, due-time math, failure logging).

### 10.20 Measured columnar-store trigger report (complete)

- `app/services/capacity.py` encodes ADR 0001's thresholds; the ingest trigger requires 14
  observed days, so a short spike is reported without counting as sustained.
- `scripts/clickhouse_trigger_report.py` measures telemetry bytes, spans over 14 days, the
  observed window, ingest rate and a p95 sample of the trace-list query, then prints the
  decision as JSON. It never contacts ClickHouse.
- Covered by `tests/test_capacity.py` (below thresholds, short vs. sustained ingest, latency
  and size triggers).

### Remaining

None in the current Phase 10 scope.
