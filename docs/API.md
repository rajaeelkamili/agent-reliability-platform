# API Specification (v1)

Base path: `/api/v1`. Interactive OpenAPI: `/docs`, schema: `/openapi.json`.

## Authentication

Send one of:

```
Authorization: Bearer <api-key>
X-API-Key: <api-key>
```

Scopes:

| Scope | Grants |
|---|---|
| `ingest` | Create/update traces and spans |
| `read` | Query traces, analytics, models, evaluations, decisions |
| `admin` | All of the above plus model/dataset/benchmark/routing/cost mutations |

`AUTH_REQUIRED=false` resolves unauthenticated requests to the bootstrap tenant. Never use that in
a shared environment.

The console prompts for a key when `/auth/me` returns `401` and keeps it in browser storage only.
Keys are stored server-side as SHA-256 hashes plus a display prefix; the raw key is returned once at
creation or rotation.

### Authentication and key management

| Method | Path | Scope | Description |
|---|---|---|---|
| GET | `/auth/me` | read | Tenant, project, scopes and auth mode for the caller |
| GET | `/auth/keys` | admin | List the tenant's keys (prefix only, paginated) |
| POST | `/auth/keys` | admin | Create a key; response includes the raw `key` once |
| DELETE | `/auth/keys/{id}` | admin | Revoke a key immediately |
| POST | `/auth/keys/{id}/rotate` | admin | Revoke the old key and return a replacement with the same scopes |

## Errors

Errors use `application/problem+json`:

```json
{
  "type": "about:blank",
  "title": "trace not found",
  "status": 404,
  "detail": "trace not found",
  "instance": "/api/v1/traces/...",
  "request_id": "5f0c..."
}
```

`X-Request-ID` is returned on every response and included in logs.

## Pagination

Every list endpoint accepts `limit` (1–500, default 50) and `offset` (>= 0) and returns the same
envelope:

```json
{ "items": [], "total": 0, "limit": 50, "offset": 0 }
```

`total` is the count for the current filters, independent of `limit`/`offset`. Cursor pagination is
planned for traces once volume requires it.

## Limits

- Request bodies larger than `MAX_PAYLOAD_BYTES` (default 2,000,000 bytes) are rejected with `413`.
- Callers are rate limited per API key (falling back to client host) to
  `RATE_LIMIT_REQUESTS` per `RATE_LIMIT_WINDOW_SECONDS` (default 300 per 60s) and receive `429`
  with a `Retry-After` header. Health and metrics endpoints are exempt. Counters are shared
  through Redis (`RATE_LIMIT_REDIS_ENABLED`, default on) so replicas enforce one budget; if Redis
  is unreachable the API falls back to a local counter instead of failing requests.


## Endpoints

### Health

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | none | Legacy status |
| GET | `/health/live` | none | Process liveness |
| GET | `/health/ready` | none | PostgreSQL readiness; 503 when unavailable |

### Traces

| Method | Path | Scope | Description |
|---|---|---|---|
| POST | `/traces` | ingest | Create a trace |
| GET | `/traces` | read | List traces (`agent_name`, `status`, `limit`, `offset`) |
| GET | `/traces/{trace_id}` | read | Trace with spans |
| PATCH | `/traces/{trace_id}` | ingest | Update status/totals/metadata |
| POST | `/traces/{trace_id}/finalize` | ingest | Aggregate spans and close the trace |
| POST | `/traces/spans` | ingest | Add a span to an existing trace |
| GET | `/traces/{trace_id}/timeline` | read | Tree, critical path, self-time attribution |
| POST | `/traces/{trace_id}/detect-failures` | admin | Run failure detection |

### Ingestion

| Method | Path | Scope | Description |
|---|---|---|---|
| POST | `/ingest/traces` | ingest | Idempotent batch ingest of traces and spans |
| GET | `/ingest/batches/{batch_id}` | read | Status and result of a queued or completed batch |

`Idempotency-Key` is required. A replay with the same key and payload returns the original result
with `replay: true`; reusing a key with a different payload returns `409`. Batches above
`MAX_INGEST_BATCH_SIZE` return `413`.

With `ASYNC_INGESTION=true` the request returns `202` with `status: "queued"` and no trace results.
The validated payload is persisted on the batch, the queue carries only its id, and a worker applies
it. Poll `GET /ingest/batches/{batch_id}` for `queued`, `completed` or `failed` (with `error`). A
failed batch keeps its payload for worker retries but rejects API replays with `409`; retry with a new
key. If the queue is unavailable the API discards the batch and returns `503`, so the same key can be
retried once Redis recovers. The default remains synchronous.

```bash
curl -X POST http://localhost:8000/api/v1/ingest/traces \
  -H "X-API-Key: $AETHER_API_KEY" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{
    "traces": [{
      "id": "7f3d0e5a-3b9a-4f1c-9d1e-2b8a6c4d5e6f",
      "agent_name": "support-agent",
      "status": "completed",
      "spans": [
        {"name": "plan", "kind": "chain", "tokens_input": 120, "tokens_output": 30},
        {"name": "call-model", "kind": "llm", "model": "gpt-4o-mini",
         "tokens_input": 800, "tokens_output": 220, "cost_usd": 0.0009}
      ]
    }]
  }'
```

Spans are upserted by id, may arrive before their parent (the parent reference is logical, not a
foreign key), and a missing parent is reported as an orphan rather than failing the batch.

The timeline response includes `wall_clock_ms`, `critical_path`, `critical_path_ms`, per-span
`self_ms` and `percent_of_trace`, `orphans`, and `warnings` (incomplete trace, missing parent,
overlapping siblings).

Example:

```bash
curl -X POST http://localhost:8000/api/v1/traces \
  -H "X-API-Key: $AETHER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"agent_name":"support-agent","status":"running","metadata":{"env":"demo"}}'
```

### OpenTelemetry (OTLP/HTTP)

| Method | Path | Scope | Description |
|---|---|---|---|
| POST | `/otlp/v1/traces` | ingest | OTLP/HTTP JSON trace export (`ExportTraceServiceRequest`) |

AETHER accepts the OpenTelemetry JSON encoding of `ExportTraceServiceRequest` at
`/api/v1/otlp/v1/traces` and answers with an `ExportTraceServiceResponse`, so stock
OpenTelemetry exporters can point at `{base_url}/api/v1/otlp` without a sidecar. Protobuf
encoding is not accepted; send `Content-Type: application/json`. Resource attributes map
`service.name` to the agent name, span attributes map `gen_ai.*`/`llm.*` to model, tokens,
cost, and input/output payloads, and `traceloop.span.kind`/`openinference.span.kind` override
the span kind. Invalid trace or span ids are reported in `partialSuccess.rejectedSpans` rather
than failing the whole batch. The Python SDK ships `AetherSpanExporter` for the
`opentelemetry-sdk` tracer provider (`pip install aether-sdk[otel]`).

### Models

| Method | Path | Scope | Description |
|---|---|---|---|
| GET | `/models` | read | List registry models (seeds defaults for the tenant) |
| POST | `/models` | admin | Register a model |
| GET | `/models/{model_id}` | read | Get a model |

### Evaluations

| Method | Path | Scope | Description |
|---|---|---|---|
| POST | `/evaluations/datasets` | admin | Create a dataset |
| GET | `/evaluations/datasets` | read | List datasets |
| POST | `/evaluations/datasets/{id}/items` | admin | Add an item; increments the dataset version |
| POST | `/evaluations/datasets/{id}/versions` | admin | Snapshot the current content as an immutable version (idempotent) |
| GET | `/evaluations/datasets/{id}/versions` | read | List dataset versions, newest first |
| GET | `/evaluations/datasets/{id}/versions/{version_id}` | read | Get one dataset version |
| POST | `/evaluations/evaluators` | admin | Register an evaluator |
| GET | `/evaluations/evaluators` | read | List evaluators |
| POST | `/evaluations/evaluators/{id}/versions` | admin | Register an evaluator version |
| GET | `/evaluations/evaluators/{id}/versions` | read | List evaluator versions |
| POST | `/evaluations/evaluators/{id}/versions/{version_id}/calibrate` | admin | Calibrate a judge version against labelled items |
| POST | `/evaluations/runs` | admin | Create a run |
| POST | `/evaluations/runs/{id}/execute` | admin | Execute; `202 queued` when `ASYNC_EXECUTION=true` |
| GET | `/evaluations/runs` | read | List runs |
| GET | `/evaluations/runs/{id}` | read | Get a run |
| GET | `/evaluations/runs/{id}/results` | read | Per-item results |

Built-in evaluators:

| Evaluator | Kind | Required item data | Score |
|---|---|---|---|
| `exact_match` | deterministic | `expected.answer` | 1 when normalized strings match |
| `contains` | reference | `expected.answer` | 1 when the reference appears as whole words, or as an equal number |
| `numeric` | deterministic | numeric `expected.answer` | 1 when the last number in the output equals the reference |
| `token_f1` | reference | `expected.answer` | token-level F1 |
| `judge` | judge | `expected.answer` | rubric score mapped to 0–1; requires calibration |
| `groundedness` | grounding | `input.context` or `expected.context` | fraction of output tokens supported by context |
| `retrieval` | retrieval | `expected.documents`/`expected.relevant_ids` + `input.retrieved`/`metadata.retrieved` | set-based precision, recall, or F1 (default F1) |
| `safety` | safety | none | 1 when no secret/PII heuristic matches, else 0 |

`contains` is at version 2. Version 1 matched any substring, so `14` passed when `4` was expected.
Existing runs keep version 1; request it with `evaluator_version: 1` to reproduce an old score, and
do not compare scores across the two versions.

A run stores the evaluator version, seed, temperature, and dataset hash. Execution fails if the
dataset changed after the run was created. `metrics` includes `score_mean`, `accuracy`,
`score_ci95_low`, `score_ci95_high`, `confidence_method`, `samples`, `scored`, `errors`,
`error_rate`, `coverage`, `simulation`, `evaluator`, `evaluator_version`, `evaluator_calibration`,
`dataset_hash`, and `limitations`.

The `judge` evaluator calls the configured provider with a rubric and parses a numeric score. It is
not trusted by default: an uncalibrated judge run fails with an error that points at the calibration
endpoint. Calibration items must provide a candidate (`input.answer`, `input.output`, or
`input.response`), a reference (`expected.answer`), and a boolean/0-1 label (`expected.label` or
`metadata.label`). Calibration returns and persists `calibrated`, `agreement`, `precision`,
`recall`, `f1`, `confusion`, `threshold`, `min_samples`, and sample counts on the evaluator version.
`JUDGE_MODEL` sets the model that grades. When it is empty, the tested model grades its own answers
and each result is marked `self_graded: true`. A calibration only counts for the judge model it was
measured with, so changing `JUDGE_MODEL` requires a new calibration. Run cost covers the tested
model, not the judge.
`calibrated` is true only when `scored >= min_samples` and no item errored. The `safety` evaluator
records only matched categories and counts, never the matched value.

### Experiments

| Method | Path | Scope | Description |
|---|---|---|---|
| POST | `/experiments` | admin | Create an experiment (draft) |
| GET | `/experiments` | read | List experiments |
| GET | `/experiments/{experiment_id}` | read | Get one |
| GET | `/experiments/{experiment_id}/events` | read | Audit event trail (newest first, capped at 100) |
| POST | `/experiments/{experiment_id}/submit` | admin | `draft -> pending_approval` |
| POST | `/experiments/{experiment_id}/approve` | admin | `pending_approval -> approved` (optional note body) |
| POST | `/experiments/{experiment_id}/reject` | admin | `pending_approval -> rejected` (optional note body) |
| POST | `/experiments/{experiment_id}/start` | admin | `approved -> running` |
| POST | `/experiments/{experiment_id}/evaluate` | admin | Run baseline vs candidate evaluation (`running` only) |
| POST | `/experiments/{experiment_id}/rollback` | admin | Manual rollback (`running`/`completed`/`approved`) |
| GET | `/experiments/{experiment_id}/assignment?subject_id=...` | read | Deterministic canary assignment |

Lifecycle: `draft -> pending_approval -> approved -> running -> completed|rolled_back`, plus
`rejected`. Start before approval returns `409`; evaluate before start returns `409`. Evaluating a
running experiment executes baseline and candidate benchmark runs against the bound dataset and
compares `score_mean`: a regression beyond `max_regression` sets status to `rolled_back` and records
the decision in `evidence`; otherwise status is `completed` with outcome `promoted` or `inconclusive`.

### Benchmarks

| Method | Path | Scope | Description |
|---|---|---|---|
| POST | `/benchmarks/runs` | admin | Create a run |
| POST | `/benchmarks/runs/{id}/execute` | admin | Execute; `202 queued` when `ASYNC_EXECUTION=true` |
| GET | `/benchmarks/runs` | read | List runs |
| GET | `/benchmarks/runs/{id}/results` | read | Results |

`config` accepts `model_ids`, `evaluator`, `evaluator_version`, `seed`, `temperature`, and `trials`.
A run stores the dataset hash and fails if the dataset changed. Results include `score_mean`,
`score_ci95_low`, `score_ci95_high`, `latency_ms_p50`, `latency_ms_p95`, `latency_ms_p99`,
`trials`, `errors`, `simulation`, and `details` (coverage, error rate, provider mode, evaluator).

### Routing

| Method | Path | Scope | Description |
|---|---|---|---|
| POST | `/routing/decide` | admin | Evaluate constraints and record a decision |
| GET | `/routing/decisions` | read | List decisions |

The request accepts `task`, `agent_name`, and `constraints`. Decision response includes
`policy_version`, `reason`, and `evidence.candidates` with `quality_source`, `latency_source`,
`score`, and rejection reasons. Only benchmark results from real provider calls count as measured;
simulated runs leave quality `unmeasured`. `evidence.score_policy` holds the weights used. If nothing matches, the chosen model is `null` and
`constraint_relaxation` is `none`. An exceeded hard-stop budget blocks every candidate and adds the
budget to `evidence.budget`.

### SLOs and budgets

| Method | Path | Scope | Description |
|---|---|---|---|
| POST | `/slos` | admin | Create an SLO |
| GET | `/slos` | read | List SLOs |
| GET | `/slos/status` | read | Compute status from traces |
| POST | `/budgets` | admin | Create a budget |
| GET | `/budgets` | read | List budgets |
| GET | `/budgets/status` | read | Spend, utilization, and alert status |

SLO status reports success/error rate, p95 latency, burn rate, breach reasons, and the evidence
counts. Budget status reports spend, remaining budget, utilization, and `ok`/`warning`/`exceeded`.

### Costs

| Method | Path | Scope | Description |
|---|---|---|---|
| POST | `/costs/recommendations/generate` | admin | Generate evidence-based recommendations |
| GET | `/costs/recommendations` | read | List recommendations |

### Failures

| Method | Path | Scope | Description |
|---|---|---|---|
| GET | `/failures` | read | List failures (`type`, `limit`, `offset`) |
| POST | `/failures/detect-all` | admin | Detect failures for the tenant |

### Audit trail

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/audit` | read | List the tenant's audit events; filters `action`, `resource_type`, `resource_id`; paginated |

Events are append-only and written in the same transaction as the change. Recorded actions:
`api_key.created`, `api_key.rotated`, `api_key.revoked`, `retention.policy_updated` and
`retention.run` (admin or scheduled job). The runtime database role can only `SELECT` and
`INSERT` on `audit_events`.

### Administration

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/admin/retention` | read | Tenant retention overrides, effective windows and legal-hold state |
| PATCH | `/admin/retention` | admin | Update overrides or legal hold; omitted fields are unchanged, `null` clears an override, `0` keeps a table forever |
| POST | `/admin/retention/run` | admin | Apply the tenant's effective retention; `{ "dry_run": true }` counts only |

A legal hold makes `run` delete nothing and returns `legal_hold=true`. The scheduled
`python -m app.jobs.retention` job applies the same per-tenant resolution.

With `ASYNC_EXECUTION=true`, run execution returns `202` and `status="queued"`, and a
`python -m app.workers.worker` process consumes the job. The default remains synchronous so the
v1 contract is unchanged.

### Analytics

| Method | Path | Scope | Description |
|---|---|---|---|
| GET | `/analytics/summary` | read | Success/error rate, latency, cost, tokens, failure counts, model usage |
| GET | `/analytics/network` | read | Steps of each agent in the same windows, in order, with the failed runs that stopped at each step, in total and per time bucket |
| GET | `/analytics/runs` | read | Latest runs in the window, with the step where failed ones stopped. Filters: `agent`, `step`, `failed_only`, `until`, `limit` |
| GET | `/analytics/overview` | read | Window health against the previous window (`window`: `24h`, `7d` or `30d`): totals, time series, agents, failures, model spend. Filters: `agent`, `step`, `until` |
| GET | `/analytics/rca` | read | Ranked trace or tenant hypotheses with evidence (`trace_id`, `window_hours`) |

Overview latency is the end-to-end duration of finished traces, while `/analytics/summary` averages
span latency. Rates are `null` when a window has no finished trace.

The RCA response lists hypotheses with a category, confidence, score, evidence, and an explicit
caveat that associations are not causal. Tenant scope ranks elevated agent failure rates and model
span error rates against the window baseline; trace scope links failed/slow spans and recorded
failures to the trace.

## Versioning policy

- Breaking changes require a new path version (`/api/v2`).
- Additive fields are allowed in v1.
- Deprecations are announced in the OpenAPI description and docs before removal.
- `docs/openapi.json` is a committed snapshot of the live schema.
- `backend/tests/test_contract_openapi.py` fails when the live schema drifts from the snapshot.
  Regenerate it after an intentional change with `cd backend && python scripts/dump_openapi.py`.
- `backend/tests/test_contracts.py` pins the response keys the console reads.
