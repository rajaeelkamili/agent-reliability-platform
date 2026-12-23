# ADR 0003 — Ingestion contract

- Status: Proposed for Phase 2
- Date: 2026-11-30

## Context

Agent traces arrive as nested, partial, and sometimes duplicated events. Provider calls can be slow
or fail. Ingestion must not lose data, must be idempotent, and must not let one tenant starve
another.

## Decision

### Contract

- `POST /api/v1/ingest/traces` accepts a batch of up to `MAX_INGEST_BATCH_SIZE` traces, each with
  spans. `Idempotency-Key` is required for retried batches.
- Spans are upserted by `(tenant_id, trace_id, span_id)`. A span may arrive before its trace or
  parent; it is stored and marked `incomplete` until the tree is resolvable.
- OTLP/HTTP receiver maps `gen_ai.*` semantic conventions into the same span model. OTLP is a
  transport adapter, not a second data model.
- Responses return per-item status: `accepted`, `duplicate`, `rejected` with a reason.

### Delivery

- v1: synchronous write in one transaction per batch, with a hard payload limit.
- Phase 2b: Redis Streams producer + worker pool when measured request latency or write contention
  requires it. The API returns `202` with a batch id; workers assemble traces.
- Backpressure: `429` with `Retry-After`; never unbounded in-memory queues.

### Idempotency

- `ingest_batches(tenant_id, idempotency_key)` unique; a replay returns the original result.
- Span upserts are natural-key based, so duplicate delivery is harmless even without the batch key.

### Redaction and retention

- A redaction policy runs before persistence for configured keys/patterns.
- Payload size is capped; oversized payloads move to object storage by reference.
- Retention deletes or downsamples telemetry after a configured window.

## Consequences

- Clients must tolerate `202` and retry with the same idempotency key.
- Trace assembly becomes a background concern; the read model must expose `incomplete` explicitly.
- The synchronous path remains available for local demos and tests.
