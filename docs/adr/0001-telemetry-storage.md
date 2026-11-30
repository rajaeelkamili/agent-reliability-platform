# ADR 0001 — Telemetry storage strategy

- Status: Accepted for v1, revisit on measured thresholds
- Date: 2026-11-30

## Context

AETHER stores two very different workloads:

1. Control-plane metadata (tenants, projects, keys, datasets, evaluators, policies, budgets,
   experiments, audit events) with transactional updates and joins.
2. High-volume append-only telemetry (traces, spans, events, model/tool calls) with time-window
   queries, aggregation, and retention.

The original repository put both in unpartitioned PostgreSQL JSONB tables and had no retention.

## Decision

- **PostgreSQL is the system of record for the control plane.**
- **PostgreSQL is also the v1 telemetry store**, with time-based partitioning on
  `agent_traces.started_at` and `spans.started_at`, tenant-leading indexes, and a retention job.
- **Do not add ClickHouse in v1.** Introduce it only when a measured trigger is hit.
- Large prompt/completion payloads are moved to object storage (S3/MinIO) behind a content
  reference when they exceed a configured size; the database stores the reference and a hash.

## Measured triggers for ClickHouse (or equivalent)

Adopt a columnar store when any of the following holds for two consecutive weeks:

- Sustained ingest above 2,000 spans/s, or bursts above 10,000 spans/s.
- p95 trace-list/timeline query above 2 seconds over a 30-day window.
- Telemetry table size above 500 GB or vacuum/autovacuum cannot keep up.
- Retention requires downsampling and cross-tenant analytical scans.

The decision must be backed by a load test and published numbers, not vendor benchmarks.

## Consequences

Positive: one operational database, transactional tenancy, simple deployment, easy local demo.

Negative: JSONB and row storage are inefficient for wide analytical scans; partitioning and
retention must be operated carefully; a future migration to a columnar store is expected.

## Alternatives considered

- ClickHouse from day one: rejected until measured; adds operational surface without evidence.
- Elasticsearch/OpenSearch: rejected for trace analytics; weaker relational tenancy.
- Object storage only: rejected; poor interactive query latency.
