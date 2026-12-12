# Gap Analysis

This document records the difference between the original repository and the AETHER brief. It is
the audit that justified the migration rather than a rewrite.

Status legend: **Implemented**, **Partial**, **Missing**.

## Original state (commit `ec439d2`)

The repository was an early MVP: FastAPI routers, SQLAlchemy models, a React shell, and two smoke
tests. It did not implement most of the brief and contained fabricated metrics.

Verified at audit time:

- `pytest` had 2 smoke tests.
- `npm run build` passed.
- `pip install ./backend` failed with `Multiple top-level packages discovered in a flat-layout`.
- `backend/alembic/versions/` was empty; schema came from `create_all`.
- `require_api_key` was defined but never used by a route.
- No tenant/project model, SDK, retention, queue, or experiments.
- Routing shipped a hardcoded quality table.
- Cost recommendations were emitted unconditionally with `$0.00` savings.
- "Hallucination" detection was substring matching for uncertainty phrases.

## Requirement gaps after Phase 1

| Area | Status | Notes |
|---|---|---|
| Vendor-neutral SDK | Implemented | Sync + async Python SDK, OTel exporter, OpenAI/LangChain helpers |
| Batch/async ingestion | Partial | Batch endpoint implemented; queue/worker still missing |
| Idempotent ingestion | Implemented | `Idempotency-Key`, replay, and conflict detection |
| Trace reconstruction | Partial | Timeline, self-time, critical path, orphan warnings; no UI |
| OTLP ingestion | Implemented | `/api/v1/otlp/v1/traces` accepts OTLP/HTTP JSON; SDK `AetherSpanExporter` |
| Multi-dimensional evaluation | Partial | exact/contains/token-F1/judge; no groundedness/retrieval/safety |
| Evaluator versioning/uncertainty | Implemented | Versions, config/code hashes, per-item results, bootstrap CIs |
| Reproducible benchmarking | Implemented | Dataset hashes, trials, CIs, p50/p95/p99, mock/real manifest |
| Intelligent routing | Partial | Measured quality, evidence, hard budgets; no fallback chain |
| Root-cause analysis | Partial | Trace/tenant hypotheses with evidence; no config correlation |
| Controlled experiments | Partial | Canary + shadow + regression gate + rollback + approval implemented; sequential A/B and human-in-the-loop workflow open |
| Budget governance | Implemented | Budgets, status, alerts, hard-stop routing enforcement |
| Reliability analytics/SLOs | Partial | SLOs with burn/breach evidence and ranked RCA; no deployment correlation |
| Developer SDK/console/integrations | Partial | Python SDK + REST + OTel exporter; console shell; no framework integrations |
| Domain models/versioned APIs | Partial | `/api/v1`, explicit models; no OpenAPI snapshot/contract tests |
| Tenancy/authz | Implemented | Tenant/project rows, scoped hashed keys, tests |
| Migrations | Implemented | Initial migration + `alembic check` in CI |
| Async processing separation | Missing | Provider calls still run inside HTTP handlers |
| Secrets/prompt redaction | Partial | Log redaction implemented; payload retention policy missing |
| Tests | Partial | 51 backend + 21 SDK tests; no load, contract, or e2e suites |
| Health/metrics/CI/compose | Partial | Readiness, Prometheus, CI, compose; no worker or Grafana provisioning |
| Seeded demo data | Missing | Only model registry seed; no realistic scenario |
| Documentation set | Implemented | Architecture, ADRs, data model, API, threat model, PRD, plan, runbooks |

## Current state (after Phase 8 and the console redesign)

This table supersedes the Phase 1 snapshot above.

| Area | Status | Notes |
|---|---|---|
| Vendor-neutral SDK | Implemented | Sync + async clients, OTel exporter, OpenAI/LangChain helpers, 17 SDK tests |
| Batch/async ingestion | Partial | Batch endpoint, idempotency, OTLP/JSON, edge limits; eval/benchmark worker exists, ingestion queue does not |
| Trace reconstruction | Implemented | Timeline API with self-time/critical path; console waterfall view |
| OTLP ingestion | Implemented | OTLP/HTTP JSON at `/api/v1/otlp/v1/traces`; protobuf returns 415 |
| Evaluation | Implemented | exact/contains/token-F1/judge plus groundedness/retrieval/safety; judges require calibration before scoring |
| Evaluator versioning/uncertainty | Implemented | Versions, hashes, per-item results, seeded bootstrap CIs |
| Reproducible benchmarking | Implemented | Dataset hashes, trials, CIs, p50/p95/p99, simulation flag |
| Dataset versions | Implemented | Immutable per-dataset snapshots pinned by each eval run; RLS, SELECT/INSERT-only grants |
| Intelligent routing | Partial | Measured quality, evidence, hard budgets; no fallback chain or availability probe |
| Root-cause analysis | Partial | Trace/tenant hypotheses with evidence; no deployment correlation |
| Controlled experiments | Partial | Canary, shadow, regression rollback, approval trail; no sequential A/B |
| Budget governance | Implemented | Budgets, status, alerts, hard-stop routing enforcement |
| Reliability analytics/SLOs | Partial | SLOs with burn/breach evidence and ranked RCA |
| Console | Implemented | Eleven views including sign-in and API-key management, server/client pagination, audit trail and retention controls; real API data only |
| Audit and retention | Implemented | Append-only `audit_events`, per-tenant retention overrides and legal holds, scheduled and manual runs |
| Domain models/versioned APIs | Implemented | `/api/v1`, OpenAPI snapshot, response-shape contract tests |
| Tenancy/authz | Implemented | DB-backed scoped keys, key lifecycle, console sign-in, application filters + PostgreSQL RLS with a non-owner runtime role |
| Migrations | Implemented | Alembic chain + `alembic check` in CI |
| Disaster recovery | Implemented | `dr_drill.py` restores a dump and verifies Alembic head, RLS, append-only grants and row parity; CI job |
| Telemetry cold storage | Implemented | Archive-before-purge to gzip NDJSON behind local or S3-compatible storage, append-only manifest with checksum, scheduled integrity scan and trace-id retrieval; ClickHouse remains trigger-gated |
| Async processing separation | Partial | Redis Streams worker for ingest, eval and benchmark runs with retries/dead-letter and metrics; synchronous by default |
| Secrets/prompt redaction | Partial | Log/SDK redaction, request-body ceiling and scheduled retention; field-level redaction missing |
| Tests | Partial | 125 backend + 17 SDK + 29 frontend unit + 3 Playwright e2e; load script with a published local baseline |
| Health/metrics/CI/compose | Implemented | Readiness, Prometheus API/worker metrics, provisioned Grafana dashboard, CI, compose with worker |
| Seeded demo data | Implemented | Idempotent `examples/seeded_demo.py` with traces, runs, SLOs, budgets |
| Documentation set | Implemented | Architecture, ADRs, data model, API, threat model, PRD, plan, runbooks |

## Why migration, not rewrite

The trace/span schema, async SQLAlchemy setup, settings, React shell, and Compose scaffolding are
reusable. Phase 1 extended them in place and kept the public `/api/v1` paths. The remaining work is
additive: new tables, workers, evaluators, and console views.

## Risks carried into Phase 2

1. Batch ingestion is synchronous; evaluation and benchmarks can be queued, but a slow provider can
   still exhaust request workers on the ingestion path.
2. Trace/span payloads are capped per request but remain unbounded JSONB rows once stored; retention
   limits their lifetime.
3. RLS depends on the runtime connecting as a non-owner role; an owner/superuser `DATABASE_APP_URL`
   bypasses it and leaves only application filters.
4. The dev bootstrap key is a known secret if the compose defaults are deployed unchanged.
5. Rate limiting is shared through Redis with a local fallback; when Redis is down, budgets are
   enforced per replica until it recovers.
