# AETHER

[![CI](https://github.com/rajaeelkamili/agent-reliability-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/rajaeelkamili/agent-reliability-platform/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

AETHER is an observability, evaluation, reliability and cost-optimization control plane for AI
agents and LLM applications. It is built to explain *why* an execution failed, whether a change
improved quality, what a run cost, and why a model was selected — with evidence, not decoration.

> **Status:** Phases 1–8 are implemented to varying depth: tenancy/auth, idempotent ingestion,
> trace timelines, versioned evaluators, reproducible benchmarking, SLOs, budgets with hard-stop
> routing, controlled experiments with approval gates and regression rollback, and a Python SDK for
> trace ingestion, OTLP/HTTP ingestion at `/api/v1/otlp/v1/traces` (plus the SDK's
> `AetherSpanExporter`), a Redis-backed worker for ingestion, evaluation and benchmark runs with
> retries and a dead-letter stream, a configurable
> retention job with per-tenant overrides and legal holds, an append-only audit trail,
> immutable dataset versions pinned per evaluation run, a Redis-shared rate limiter,
> a cold telemetry archive that writes expired traces to compressed objects before deletion
> and retrieves them by trace id,
> a restore drill that verifies RLS and append-only grants,
> PostgreSQL row-level security with a non-owner runtime role, and a full React
> console with server and client pagination. Synchronous execution remains the default. See
> [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md). Simulations are labelled; no
> performance numbers are fabricated.

## What works today

- Versioned REST API (`/api/v1`) with OpenAPI docs at `/docs`.
- Tenant/project isolation and hashed, scoped API keys (`ingest`, `read`, `admin`).
- Idempotent batch ingestion (`/api/v1/ingest/traces`) with replay and conflict detection.
- Trace/span ingestion with parent-child relationships and cost/token aggregation.
- Trace timeline API with self-time attribution, critical path, and orphan/incomplete warnings.
- Model registry, datasets, and a versioned evaluator registry (`exact_match`, `contains`,
  `numeric`, `token_f1`, `judge`, `groundedness`, `retrieval`, `safety`) with per-item results, seeded
  bootstrap confidence intervals, and a judge calibration report.
- Reproducible benchmarks with immutable dataset hashes, repeated trials, p50/p95/p99, coverage,
  error rates, and confidence intervals.
- SLOs computed from traces with burn rate and breach evidence.
- RCA endpoint with trace- and tenant-scoped hypotheses, evidence, and non-causal caveats.
- Budgets per agent/project with spend, utilization, alerts, and hard-stop routing enforcement.
- Controlled experiments: baseline/candidate runs, canary traffic splits, shadow evaluation, guardrail
  thresholds (`min_improvement`, `max_regression`), regression-triggered rollback, and an approval
  event trail (`draft -> pending_approval -> approved -> running -> completed|rolled_back`).
- Failure detection with deterministic fingerprints (idempotent).
- Routing decisions that list candidates, rejection reasons, policy version, and whether quality
  is measured or unmeasured. Constraints are never silently relaxed.
- Cost recommendations backed by a price counterfactual or an explicit upper bound.
- Analytics: success/error rate, latency average, cost, tokens, failure counts, model usage.
- Deterministic mock provider when `OPENAI_API_KEY` is empty (`simulation: true`).
- Python SDK (`sdk/python`) with nested trace/span contexts, buffered batching, idempotent retries,
  and secret redaction.
- Alembic migrations, readiness checks, structured JSON logs with redaction, Prometheus metrics.
- Queued ingestion and evaluation/benchmark runs on a Redis Streams worker with retries,
  dead-lettering, and worker metrics; synchronous execution remains the default.
- Retention with per-tenant overrides and legal holds; expired traces are archived to compressed
  objects behind an append-only manifest, verified by a scheduled integrity job and retrievable
  by trace id.
- Provisioned Prometheus + Grafana stack with the AETHER overview dashboard, plus a reproducible
  load-test script with a published local baseline (`docs/load-testing.md`).
- React/TypeScript console: sign-in with a scoped key, API-key lifecycle, dashboard, traces with
  waterfall, models, evaluations, benchmarks,
  routing, costs, experiments, failures, and a governance view for SLOs and budgets. Every view is
  driven by the REST API; empty and loading states are explicit.
- OpenAPI snapshot (`docs/openapi.json`) and response-shape contract tests.

## Screenshots

![Dashboard with traces, success rate, latency, cost and failures](docs/screenshots/dashboard.webp)

![Failure detection page](docs/screenshots/failures.webp)

*Synthetic demo data from [`scripts/seed_demo.py`](scripts/seed_demo.py), not measurements of real agents or models.*

## Stack

- Backend: Python 3.12, FastAPI, SQLAlchemy async, PostgreSQL, Alembic.
- Frontend: React 18, TypeScript, Vite, Tailwind, Recharts.
- Observability: OpenTelemetry export, Prometheus, Grafana, OTel Collector.
- Deployment: Docker Compose.

## Quick start (Docker)

```bash
docker compose up --build
```

- Console: http://localhost:5173
- API docs: http://localhost:8000/docs
- Readiness: http://localhost:8000/api/v1/health/ready
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000

The backend container runs `alembic upgrade head` before starting. Compose defaults are for local
development: change `POSTGRES_PASSWORD`, `BOOTSTRAP_API_KEY`, and `GRAFANA_ADMIN_PASSWORD` before
using it anywhere shared. Set `AUTH_REQUIRED=true` and the console will prompt for a key; set
`VITE_AETHER_API_KEY` instead for an unattended deployment.

## Local development

```bash
docker run -d --name aether-pg -e POSTGRES_USER=arp -e POSTGRES_PASSWORD=arp \
  -e POSTGRES_DB=arp -p 5432:5432 postgres:16

cd backend
cp .env.example .env
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload
```

```bash
cd frontend
npm install
npm run dev
```

### Demo data (optional)

With the backend running, from the repository root:

```bash
python scripts/seed_demo.py
```

This adds 60 synthetic traces to the database it points to.

## Configuration

See `backend/.env.example`. Important settings:

| Setting | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string (owner; used for migrations) |
| `DATABASE_APP_URL` | Optional non-owner runtime role; set it to enforce RLS |
| `AUTH_REQUIRED` | Enforce API keys (true in shared environments) |
| `BOOTSTRAP_API_KEY` | Raw key created for the bootstrap tenant; never logged |
| `OPENAI_API_KEY` | Empty => deterministic mock provider |
| `OPENAI_BASE_URL` | OpenAI-compatible endpoint; a Groq URL switches the built-in models to Groq |
| `DEFAULT_LLM_MODEL` | Model used when a run does not name one |
| `JUDGE_MODEL` | Model that grades `judge` runs; empty => the tested model grades itself |
| `LLM_MAX_RETRIES` | Provider retries, including on rate limits |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP export for backend self-telemetry |
| `MAX_INGEST_BATCH_SIZE` | Batch limit for ingestion |
| `MAX_PAYLOAD_BYTES` | Request-body ceiling (413 above it) |
| `RATE_LIMIT_REQUESTS` | Per-caller requests per window |
| `RATE_LIMIT_WINDOW_SECONDS` | Rate-limit window length |
| `RATE_LIMIT_REDIS_ENABLED` | Share rate-limit counters across replicas through Redis |
| `ASYNC_EXECUTION` | Queue evaluation/benchmark runs instead of running in the request |
| `ASYNC_INGESTION` | Queue batch ingestion behind the worker (payload stored in PostgreSQL) |
| `WORKER_MAX_ATTEMPTS` | Attempts before a failed job goes to the dead-letter stream |
| `RETENTION_ENABLED` | Gate the scheduled retention job |
| `RETENTION_*_DAYS` | Per-table retention windows (non-positive keeps forever) |
| `ARCHIVE_ENABLED` | Archive expired traces/spans before retention deletes them |
| `ARCHIVE_BACKEND` | `local` (default) or `s3` for S3/MinIO/R2 |
| `ARCHIVE_DIR` | Durable directory (or mounted volume) for local objects |
| `ARCHIVE_S3_BUCKET` / `ARCHIVE_S3_PREFIX` | Bucket and optional key prefix for the S3 backend |
| `ARCHIVE_S3_ENDPOINT_URL` | Custom endpoint for MinIO/R2 (empty for AWS S3) |
| `ARCHIVE_S3_REGION` | Region for the S3 client; credentials use the AWS chain |
| `RETENTION_INTERVAL_SECONDS` | Cadence of the scheduled retention job (`0` disables) |
| `ARCHIVE_VERIFY_INTERVAL_SECONDS` | Cadence of the cold-archive integrity scan (`0` disables) |
| `SCHEDULER_RUN_ON_START` | Run due jobs immediately when the scheduler starts |

### Free real evaluations with Groq

Set these in `backend/.env` (or a root `.env` for Docker) with your own Groq key:

```bash
OPENAI_API_KEY=<your Groq key>
OPENAI_BASE_URL=https://api.groq.com/openai/v1
DEFAULT_LLM_MODEL=openai/gpt-oss-20b
JUDGE_MODEL=openai/gpt-oss-120b
```

The free plan has low request and token limits, so start with small datasets. Costs shown in the
console use Groq's paid list prices.

## Tests

```bash
cd backend
pytest
ruff check app tests
alembic check
```

Tests create an isolated `<database>_test` database, run migrations, truncate between tests, and
cover health, traces, tenancy isolation, scopes, routing evidence, cost evidence, failure
idempotency, batch-ingest idempotency, partial traces, timeline/critical-path reconstruction,
evaluator reproducibility, benchmark trials/confidence intervals, SLOs, RCA, budget
enforcement, retention, worker dispatch, edge protections and pagination.
`test_contracts.py` pins the response shapes the console reads and
`test_contract_openapi.py` fails when `docs/openapi.json` drifts from the live schema.
They require a running PostgreSQL.

```bash
cd sdk/python
pip install -e ".[dev]"
pytest
ruff check aether_sdk tests
```

The SDK tests use `httpx.MockTransport`, so they need no server or database.

```bash
cd frontend
npm run build
npm test
```

Unit tests cover formatting, API/error handling, the sign-in gate and the key-management view
(Vitest + Testing Library, no server needed).

```bash
cd frontend
npm run test:e2e
```

Playwright drives the real console against a running API. Start the backend with
`AUTH_REQUIRED=true` and a known bootstrap key, then point the suite at it:

```bash
export E2E_API_KEY=<bootstrap-key>      # defaults to dev-admin-key-change-me
export E2E_API_URL=http://127.0.0.1:8000
npm run test:e2e
```

The suite signs in, creates and revokes a key, and walks every route. It starts Vite on port 5174
unless `E2E_BASE_URL` is set. Set `E2E_AUTH_REQUIRED=false` to skip the sign-in spec when testing an
open local backend.

## Documentation

- [Architecture](docs/architecture.md)
- [Gap analysis](docs/GAP_ANALYSIS.md)
- [PRD](docs/PRD.md)
- [Implementation plan](docs/IMPLEMENTATION_PLAN.md)
- [Data model](docs/DATA_MODEL.md)
- [API](docs/API.md)
- [Load testing](docs/load-testing.md)
- [Python SDK](docs/SDK.md)
- [Threat model](docs/THREAT_MODEL.md)
- ADRs: [storage](docs/adr/0001-telemetry-storage.md),
  [tenancy/auth](docs/adr/0002-tenancy-and-auth.md),
  [ingestion](docs/adr/0003-ingestion-contract.md),
  [evaluation](docs/adr/0004-evaluation-and-benchmarking.md),
  [routing/experiments](docs/adr/0005-routing-and-experiments.md)

## Known limitations

- Ingestion and evaluation/benchmark runs are synchronous by default. Set `ASYNC_INGESTION=true` or
  `ASYNC_EXECUTION=true` to queue them. Queued ingestion keeps the request payload in PostgreSQL;
  retries are at-least-once and dead-lettered after `WORKER_MAX_ATTEMPTS`.
- Retention uses global `RETENTION_*` defaults; each tenant can override any window or set a legal
  hold through `GET/PATCH /api/v1/admin/retention` and the Settings console. The scheduled job and
  the admin run both apply the tenant's effective policy. With `ARCHIVE_ENABLED=true`, expired
  traces are written to a compressed object and indexed by an append-only manifest before they are
  deleted; `POST /api/v1/admin/archive/{id}/verify` re-checks the stored checksum and counts, and
  `GET /api/v1/admin/archive/traces/{trace_id}` retrieves an archived trace with its spans.
- The judge evaluator is uncalibrated by default and its runs fail until the evaluator version is
  calibrated against a labelled set (candidate answer, reference answer, and 0/1 label per item).
- Tenant isolation is enforced in application filters and by PostgreSQL RLS on every tenant table.
  RLS only takes effect when `DATABASE_APP_URL` connects as a non-owner role; Compose provisions
  `aether_app`, while local runs that only set `DATABASE_URL` connect as the owner and bypass it.
- All list endpoints are paginated (`limit`/`offset`, `{items,total,limit,offset}`); the console
  paginates server-backed tables and locally filtered lists through shared controls.
- Archiving writes to local disk by default; `ARCHIVE_BACKEND=s3` targets S3/MinIO/R2 with
  the optional `[s3]` extra. The archive is not a queryable analytical store — ClickHouse remains
  gated by the triggers in ADR 0001. Retrieval reads and scans one archive object, so a single huge
  archive object takes longer to search than a columnar index would.
