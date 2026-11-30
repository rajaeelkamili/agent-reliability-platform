# ADR 0002 — Tenancy and authentication

- Status: Accepted, implemented in Phase 1
- Date: 2026-11-30

## Context

The original code had no tenant concept and an API-key dependency that no route used. A monitoring
product that stores prompts and tool outputs must isolate tenants and authenticate every request.

## Decision

- Domain hierarchy: `Tenant -> Project -> (Agent, Trace, Span, Dataset, ...)`.
- Every tenant-owned row carries `tenant_id`; every service query filters on it.
- API keys are random 256-bit secrets. Only a SHA-256 hash and a short display prefix are stored.
- Scopes: `ingest` (write telemetry), `read` (query), `admin` (control-plane mutations). `admin`
  implies all scopes.
- The principal is resolved per request and passed explicitly to services; routers never accept a
  `tenant_id` from the request body.
- `AUTH_REQUIRED=false` is allowed only for local development. Shared environments must set it to
  `true`.
- A bootstrap tenant/project/key is created idempotently at startup from environment configuration.
  The raw bootstrap key is never logged.

## Why not JWT/OIDC now

The first consumers are SDKs and services, not interactive users. Scoped API keys are simpler to
rotate and audit. OIDC for the console can be added later without changing the principal model.

## Why not PostgreSQL RLS yet

Application-level filtering is implemented and tested now. RLS is defense in depth and is planned
once all queries are centralized. A missed predicate remains a residual risk until then.

## Consequences

- Rotating a key means creating a new row and revoking the old one; `last_used_at` supports
  detection of stale keys.
- Cross-tenant reads return 404 (not 403) to avoid confirming resource existence.
- The bootstrap key is a deployment secret; compose defaults are for local demos only.
