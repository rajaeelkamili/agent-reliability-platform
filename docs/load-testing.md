# Load testing

`backend/scripts/load_test.py` is a closed-loop HTTP load generator for a running AETHER API. It is a
measurement tool, not a unit test: it reports what one deployment actually did, with no simulated or
extrapolated numbers.

## What it measures

- Throughput (requests/second) and wall-clock duration.
- Status-code distribution and network errors.
- Latency min / mean / p50 / p95 / p99 / max in milliseconds.
- Per-run JSON output (`--json`) for storing a baseline or comparing two builds.

Modes:

| Mode | Requests |
|---|---|
| `read` | `GET /api/v1/traces?limit=N` |
| `ingest` | `POST /api/v1/ingest/traces` with one trace and two spans |
| `mixed` | Alternates ingest and read per request index |

Ingestion requests use a unique `Idempotency-Key` per request, so the run measures the insert path
rather than idempotent replays.

## Running a measurement

Use a disposable database. The runs below disable the edge rate limiter and use synchronous
ingestion, so they measure the API and database rather than the queue or the limiter.

```bash
docker compose up -d postgres redis
cd backend
alembic upgrade head

RATE_LIMIT_ENABLED=false \
ASYNC_INGESTION=false \
AUTH_REQUIRED=true \
BOOTSTRAP_API_KEY=dev-admin-key-change-me \
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another shell:

```bash
cd backend
python scripts/load_test.py --requests 2000 --concurrency 20 --mode read \
    --api-key dev-admin-key-change-me --json ../docs/load/local-read-baseline.json

python scripts/load_test.py --requests 1000 --concurrency 20 --mode ingest \
    --api-key dev-admin-key-change-me --json ../docs/load/local-ingest-baseline.json

python scripts/load_test.py --requests 1000 --concurrency 20 --mode mixed \
    --api-key dev-admin-key-change-me --json ../docs/load/local-mixed-baseline.json
```

The script exits non-zero on any failure unless `--max-error-rate` allows some. Use that in a manual
capacity gate.

## Reference baseline

Measured on 2026-12-06 against the working tree that includes queued ingestion and the
observability changes in this step, on:

| Component | Value |
|---|---|
| CPU | 11th Gen Intel Core i5-1135G7 @ 2.40 GHz |
| Memory | 16 GB |
| OS | Windows 11 26H2 |
| Python | 3.14.3 |
| PostgreSQL | 16.16 (Docker Desktop, same host) |
| API process | one Uvicorn worker, access logging enabled |
| Ingestion | synchronous (`ASYNC_INGESTION=false`) |
| Rate limiting | disabled (`RATE_LIMIT_ENABLED=false`) |
| Auth | enabled (`AUTH_REQUIRED=true`) |
| Concurrency | 20 |

`docs/load/` contains the raw JSON for these runs.

| Mode | Requests | Throughput | p50 | p95 | p99 | Failed |
|---|---:|---:|---:|---:|---:|---:|
| read | 2000 | 115.43 rps | 157 ms | 282 ms | 395 ms | 0 |
| ingest | 1000 | 48.47 rps | 385 ms | 668 ms | 866 ms | 0 |
| mixed | 1000 | 67.89 rps | 270 ms | 480 ms | 603 ms | 0 |

These numbers are a single-process local development baseline, not a production capacity claim. A
Compose deployment adds container networking and Redis; a real capacity test should run against the
Compose stack on the target host.

## Baseline gates

For the reference environment above, treat these as regression thresholds (roughly 10–15% headroom
over the measured envelope):

| Mode | Throughput floor | p95 ceiling | Error rate |
|---|---:|---:|---:|
| read | 100 rps | 300 ms | any failure fails |
| ingest | 40 rps | 700 ms | any failure fails |
| mixed | 60 rps | 500 ms | any failure fails |

A drop below a floor, or a p95 above a ceiling with the same request shape, is a regression worth
investigating before shipping. Re-measure on the same machine and with the same flags; absolute
numbers are not portable across hosts.

## Monitoring the run

The Compose stack provisions Prometheus and Grafana:

- Prometheus: <http://localhost:9090>.
- Grafana: <http://localhost:3000> (admin password from `GRAFANA_ADMIN_PASSWORD`, default `admin`).
- Grafana dashboard: **AETHER overview** (auto-provisioned from
  `infra/grafana/dashboards/aether-overview.json`). It charts request rate by path, p95 API latency,
  5xx ratio, worker job outcomes and duration, and process memory.
- Prometheus scrapes the API at `backend:8000/metrics/` and the worker at `worker:9100/metrics`.

The HTTP metrics label `path` uses the normalized URL (`/api/v1/traces/{id}`), so resource ids and
unmatched 404s do not create unbounded label cardinality.
