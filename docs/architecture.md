# Architecture

## High-level
- Frontend (React/TS) communicates with FastAPI backend via REST.
- Backend persists data in PostgreSQL (traces, spans, models, benchmarks, evals, failures, routing, cost recs).
- Redis used for caching/queues (optional).
- OpenTelemetry SDK exports traces/metrics to collector; Prometheus scrapes `/metrics`; Grafana visualizes.

## Data flow
1. Agents/SDKs POST traces and spans to `/api/v1/traces`.
2. Backend stores and aggregates; analytics computed on demand.
3. Failure detector scans spans for errors/timeouts/hallucination heuristics.
4. Benchmarking & evaluation runners call LLM providers and store metrics.
5. Router scores candidate models by quality/cost/latency under constraints.
6. Cost optimizer analyzes usage and emits recommendations.

## Key components
- `app/models`: SQLAlchemy ORM models
- `app/services`: business logic
- `app/api/v1`: REST routers
- `frontend/src/pages`: dashboard modules
