# AI Agent Reliability & Cost Optimization Platform

[![CI](https://github.com/rajaeelkamili/agent-reliability-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/rajaeelkamili/agent-reliability-platform/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> **Status: work in progress.** The API, models and CI are in place. Some quality scores and routing rules are still rule-based placeholders rather than measured results.

A production-oriented platform to monitor, evaluate, and optimize the reliability, performance, and cost of AI agents and LLM applications.

## Stack
- Backend: Python, FastAPI, SQLAlchemy (async), PostgreSQL, Redis
- AI: LangGraph, OpenAI-compatible APIs
- Evaluation: custom pipelines (RAGAS/DeepEval optional)
- Observability: OpenTelemetry, Prometheus, Grafana
- Frontend: React, TypeScript, Vite, Tailwind, Recharts
- Infra: Docker, docker-compose

## Quick start (local)

### Backend
```bash
cd backend
cp .env.example .env
# start postgres (docker)
docker run -d --name arp-pg -e POSTGRES_USER=arp -e POSTGRES_PASSWORD=arp -e POSTGRES_DB=arp -p 5432:5432 postgres:16
pip install -e .
uvicorn app.main:app --reload
```
API docs: http://localhost:8000/docs

### Frontend
```bash
cd frontend
npm install
npm run dev
```
App: http://localhost:5173

### Full stack via Docker
```bash
docker compose up --build
```

## Modules
- `/api/v1/traces` observability traces & spans
- `/api/v1/models` LLM model registry
- `/api/v1/benchmarks` LLM benchmarking
- `/api/v1/evaluations` quality evaluation datasets & runs
- `/api/v1/routing` intelligent model routing
- `/api/v1/costs` cost optimization recommendations
- `/api/v1/failures` failure detection
- `/api/v1/analytics` reliability analytics

## Tests
```bash
cd backend
pytest
```
