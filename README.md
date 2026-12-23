# AETHER

[![CI](https://github.com/rajaeelkamili/agent-reliability-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/rajaeelkamili/agent-reliability-platform/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

AETHER records what an AI agent did, scores its answers, and compares models on quality, latency and
cost. It is a portfolio project about one question: **how do you know that an agent's score can be
trusted?**

![Workspace with one agent selected on the network map: 8 of its runs stopped at the database step, and one of them is open beside the map](docs/screenshots/dashboard.webp)

*Synthetic demo data from [`scripts/seed_demo.py`](scripts/seed_demo.py), not measurements of real agents or models.*

## What it does

| Step | What you get |
|---|---|
| **Trace** | Agent runs sent by the Python SDK, REST or OpenTelemetry, drawn as a network: agents are lines, steps are stations, and a red station marks where runs stop. Select a line or station to filter everything, replay the period, and open a run beside the map |
| **Evaluate** | Versioned evaluators on frozen datasets, with per-item results and confidence intervals |
| **Compare** | Models on one score-against-cost chart, with 95% intervals and a verdict that says when there is no clear winner |
| **Decide** | Model routing that lists every candidate, why it was rejected, and whether its quality was measured |
| **Control** | SLOs, budgets that can block routing, and canary or shadow experiments behind an approval |

Operations are covered too: retention with legal holds, archiving, an audit trail, a restore drill and
a published [load test](docs/load-testing.md).

![Compare page refusing to rank models because the answers are simulated](docs/screenshots/compare.webp)

*The Compare page on the demo benchmark. Its answers are simulated, so it refuses to rank the models.*

## What makes the scores trustworthy

- **An LLM judge must be calibrated first.** Its runs fail until it agrees with a labelled set, and
  changing the judge model requires a new calibration.
- **Evaluators and datasets are versioned.** A run fails if its data changed after it was created.
- **Routing ignores simulations.** Without a provider key, a mock provider answers. Those results are
  labelled and never count as measured quality or latency.
- **Missing data stays visible.** An unmeasured model is reported as unmeasured, and it cannot pass a
  quality floor.

## Architecture

```mermaid
flowchart LR
  A[Agent + Python SDK] --> API[FastAPI]
  O[OpenTelemetry] --> API
  UI[React console] --> API
  API --> PG[(PostgreSQL)]
  API -. optional queue .-> R[(Redis)]
  R --> W[Worker]
  W --> PG
  API --> L[OpenAI-compatible provider]
  W --> L
```

Tenants are separated by application filters and by PostgreSQL row-level security. CI runs the
backend, SDK, console, browser and database-restore checks. More in
[Architecture](docs/architecture.md).

**Stack:** Python 3.12, FastAPI, SQLAlchemy, PostgreSQL, Redis, React 18, TypeScript, OpenTelemetry,
Prometheus, Grafana, Docker Compose.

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

With the stack running, `python scripts/seed_demo.py` adds 60 days of synthetic traces and a simulated benchmark.

## Free real evaluations with Groq

Set these in `backend/.env` (or a root `.env` for Docker) with your own Groq key:

```bash
OPENAI_API_KEY=<your Groq key>
OPENAI_BASE_URL=https://api.groq.com/openai/v1
DEFAULT_LLM_MODEL=openai/gpt-oss-20b
JUDGE_MODEL=openai/gpt-oss-120b
```

The free plan has low request and token limits, so start with small datasets. Costs shown in the
console use Groq's paid list prices.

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

See [Configuration](docs/CONFIGURATION.md) for every setting and [Testing](docs/TESTING.md) for the
test suites.

## Limits

- **No study on a real agent yet.** The platform is tested, but its usefulness is not measured.
- **Failure detection is rule-based.** It finds failed spans and runs, spans over 30 seconds, and
  uncertainty wording. It does not detect loops or empty outputs.
- **Root-cause analysis describes, it does not prove.** It points to failed or slow spans.
- **Experiments still accept simulated results.** An experiment run without a provider key can be
  promoted; its evidence is labelled as simulated.
- **Routing weights are preferences.** They are stored with each decision and were not tuned on data.
- **Row-level security needs `DATABASE_APP_URL`.** Docker Compose sets it. A local run with only
  `DATABASE_URL` connects as the owner and bypasses it.
- **Runs are synchronous by default.** Set `ASYNC_INGESTION` or `ASYNC_EXECUTION` to use the worker.

Langfuse and Arize Phoenix are mature products for tracing and evaluating LLM applications. AETHER
does not try to replace them; it explores calibrated judging and evidence-based decisions.

## Documentation

- [Architecture](docs/architecture.md)
- [Gap analysis](docs/GAP_ANALYSIS.md)
- [PRD](docs/PRD.md)
- [Implementation plan](docs/IMPLEMENTATION_PLAN.md)
- [Data model](docs/DATA_MODEL.md)
- [API](docs/API.md)
- [Configuration](docs/CONFIGURATION.md)
- [Testing](docs/TESTING.md)
- [Load testing](docs/load-testing.md)
- [Python SDK](docs/SDK.md)
- [Threat model](docs/THREAT_MODEL.md)
- ADRs: [storage](docs/adr/0001-telemetry-storage.md),
  [tenancy/auth](docs/adr/0002-tenancy-and-auth.md),
  [ingestion](docs/adr/0003-ingestion-contract.md),
  [evaluation](docs/adr/0004-evaluation-and-benchmarking.md),
  [routing/experiments](docs/adr/0005-routing-and-experiments.md)
