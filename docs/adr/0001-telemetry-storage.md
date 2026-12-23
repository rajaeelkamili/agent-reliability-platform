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

## Addendum (2026-12-12) — cold archive tier implemented

Retention now has a cold tier instead of a hard delete:

- When `ARCHIVE_ENABLED=true`, expired traces and spans are written to a compressed
  object (`ndjson.gz`, one JSON record per line) before the purge deletes them. The
  write and the delete share the retention transaction: a failed archive rolls the purge
  back.
- `telemetry_archives` is the append-only index (path, size, SHA-256, counts, window).
  The runtime role cannot update or delete a manifest, so the record that data was
  captured is itself tamper-evident.
- `archive_trace_entries` indexes each archived trace id to its object, so a single trace
  can be retrieved from cold storage without scanning the archive.
- Verification re-reads the object and compares checksum, size and counts; it is exposed
  as `POST /api/v1/admin/archive/{id}/verify`. Retrieval is
  `GET /api/v1/admin/archive/traces/{trace_id}`, and `python -m app.jobs.archive_verify`
  scans every object on a schedule and exits non-zero on damage.
- The store interface (`put_file`/`read`) has two implementations: local disk (default,
  `ARCHIVE_DIR`) and S3-compatible object storage (`ARCHIVE_BACKEND=s3`, bucket/prefix and
  the standard AWS credential chain, with an endpoint override for MinIO/R2). NDJSON keeps
  the archive portable and re-ingestable into a columnar engine.

This does **not** change the ClickHouse decision: the measured triggers above still gate
adoption, and no ClickHouse service is deployed. When a trigger is hit, the archive is
the backfill source for the columnar store and the manifest remains the index of record.
