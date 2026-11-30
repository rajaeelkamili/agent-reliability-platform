# AETHER Architecture

AETHER is an observability, evaluation, reliability and cost-optimization control plane for AI
agents and LLM applications. It is deliberately split into an ingestion plane, a processing plane,
a control plane, and a presentation plane.

## Current implementation (Phase 1)

```
SDK / HTTP client
      │  REST (API key, tenant scoped)
      ▼
FastAPI API  ──────────────►  PostgreSQL
      │                         ├─ tenants / projects / api_keys
      │                         ├─ traces / spans
      │                         ├─ model registry
      │                         ├─ benchmarks / evaluations
      │                         └─ failures / routing decisions / cost recommendations
      ├── /metrics (Prometheus)
      ├── OTLP export (backend self-telemetry)
      └── React console (Vite + TypeScript)
```

Implemented:

- Versioned REST API under `/api/v1`.
- Idempotent batch ingestion (`POST /api/v1/ingest/traces`) with stored replay results.
- Trace timeline with self-time attribution, critical path, and orphan/incomplete warnings.
- Tenant/project scoping on every domain row and every service query.
- Hashed API keys with scopes (`ingest`, `read`, `admin`).
- Alembic migrations; schema is no longer created with `create_all`.
- Liveness and readiness checks (readiness probes PostgreSQL).
- Structured JSON logs with request IDs and payload redaction.
- Prometheus HTTP metrics and span-ingestion counter.
- Deterministic mock provider when `OPENAI_API_KEY` is empty; results are labelled
  `simulation: true`.
- Deterministic failure fingerprints so repeated detection does not duplicate rows.
- Versioned evaluators with per-item results, dataset hashes, and seeded bootstrap intervals.
- Reproducible benchmarks with repeated trials, confidence intervals, and p50/p95/p99.
- SLOs computed from traces with burn rate and breach evidence.
- Budgets with hard-stop routing enforcement and explicit budget evidence.
- Routing decisions record policy version, candidate evidence, and explicit non-relaxation.

Not implemented yet (see the phased plan):

- Asynchronous ingestion queue (Redis Streams worker).
- OTLP trace ingestion into AETHER's own trace store.
- Console waterfall view (the timeline API exists).
- Judge calibration workflow and groundedness/retrieval/safety evaluators.
- Ranked RCA hypotheses and config-change correlation.
- Experiments (baseline/candidate, canary, shadow, rollback, approval).
- Retention jobs and object-storage offload for large payloads.
- Async SDK client, OTel bridge, and framework auto-instrumentation (the synchronous SDK exists).

## Target architecture

```
Agent SDK / OTel Collector
        │  OTLP + REST batch, Idempotency-Key
        ▼
Ingestion API ──► Queue (Redis Streams / Kafka) ──► Worker pool
                                                        │
                        ┌───────────────────────────────┼──────────────────────┐
                        ▼                               ▼                      ▼
                 Trace assembler                 Cost & failure          Evaluation /
                 (partial traces,                classifiers             benchmark runner
                  critical path)
                        │                               │                      │
                        └───────────────┬───────────────┴──────────────────────┘
                                        ▼
                 PostgreSQL control plane + telemetry store (partitioned)
                                        │
                                        ▼
                         React console + versioned REST API
```

Storage is selected from measured requirements, not fashion. See
`docs/adr/0001-telemetry-storage.md`.

## Layer boundaries

| Layer | Responsibility | Must not |
|---|---|---|
| Ingestion | Auth, validation, idempotency, backpressure, redaction | Run evaluations or block on provider calls |
| Processing | Trace assembly, cost, failure classification, RCA, retention | Serve UI-specific shapes |
| Evaluation | Versioned evaluators, datasets, judge calibration, CIs | Hide provider errors or fabricate scores |
| Optimization | Routing, budgets, experiments, approvals, rollback | Mutate production without an audit trail |
| Presentation | React console, API clients | Contain business rules |

## Operational invariants

1. Every tenant-owned row carries `tenant_id`, and every query filters on it.
2. Raw API keys are never stored or logged; only a SHA-256 hash and a display prefix.
3. Provider failures are recorded as data (`errors`, `error_rate`, `coverage`), never silently
   dropped.
4. A routing decision must list every candidate and the reason it was rejected.
5. A benchmark or evaluation is reproducible from its dataset version, model id, evaluator
   version, seed, and temperature.
6. A feature is not "done" until its tests and migration checks pass.
