# Threat Model

## Assets

- Raw API keys and provider credentials.
- Prompt/completion content, tool arguments, retrieval documents, and agent metadata.
- Tenant identities and cross-tenant resource boundaries.
- Evaluation datasets and benchmark results (potential IP).
- Routing policies, budgets, experiment assignments, and audit records.
- Availability of ingestion and the control plane.

## Actors

- Tenant developer (legitimate, scoped key).
- Tenant administrator (control-plane mutations).
- Platform operator (deployment, database).
- External attacker (stolen key, malicious payload, scraping).
- Misbehaving SDK or provider (duplicates, malformed data, timeouts).

## Trust boundaries

1. Client/SDK -> ingestion API (untrusted payload, authenticated tenant).
2. API -> PostgreSQL (trusted network, non-owner runtime role, RLS).
3. API -> LLM provider (external network, secrets, prompt content).
4. Console -> API (browser, key in build/local storage).
5. Operator -> infrastructure (secrets, backups).

## STRIDE summary

| Threat | Example | Mitigation | Status |
|---|---|---|---|
| Spoofing | Forged API key | SHA-256 hashed keys, revocation, expiry, scopes | Implemented |
| Tampering | Cross-tenant trace edit | Tenant predicate in every query; 404 on foreign ids | Implemented |
| Repudiation | Denied routing/experiment action | Audit log for API keys, retention, archiving and dataset snapshots; experiments keep their own event trail; other mutations are not audited yet | Partial |
| Information disclosure | Prompt bodies in logs | Structlog redaction processor; no payload logging | Implemented (logs) |
| Information disclosure | Cross-tenant reads | Application tenant predicates + PostgreSQL RLS on every tenant table | Implemented |
| Denial of service | Huge span payload / hot loop | Payload caps, batch limits, per-caller rate limits, backpressure | Partial |
| Elevation of privilege | `ingest` key calls admin route | Scope dependency on every route | Implemented |
| Secret leakage | Raw key stored in DB | Only hash + prefix stored | Implemented |
| Supply chain | Malicious dependency | Pinned ranges, CI, lockfile for frontend | Partial |

## Key handling

- Keys are generated with `secrets.token_urlsafe(32)`.
- Only the SHA-256 hash and a display prefix are persisted.
- The bootstrap key comes from the environment and is never logged.
- Provider keys live only in backend configuration; they are never sent to the browser.

## Prompt and PII handling

- Logs redact `prompt`, `messages`, `input`, `output`, `content`, `authorization`, and key fields.
- Payload retention is configurable (`RETENTION_*`) and applied by the scheduled job or admin
  endpoint. Field-level redaction of stored prompt/output content is still open.
- Operators must treat the database as sensitive and restrict access.

## Residual risks (explicit)

1. RLS is only enforced when `DATABASE_APP_URL` uses a non-owner, non-superuser role. The default
   local `DATABASE_URL` owner bypasses it; Compose provisions `aether_app` for this purpose.
2. The compose bootstrap key is a known default; it must be changed before any shared deployment.
3. Rate limiting is shared through Redis; if Redis is unavailable the API falls back to a local
   per-replica counter, so budgets become approximate until it recovers.
4. No encryption-at-rest configuration beyond the database provider's defaults.
5. No audit log yet for routing/experiment/budget changes.
6. The console stores a key in `localStorage`; XSS would expose it. A same-site BFF or short-lived
   session token is preferred for production.

## Security acceptance tests

- Cross-tenant read returns 404 (implemented).
- PostgreSQL RLS hides other tenants' rows and rejects cross-tenant writes (implemented).
- Missing/invalid key returns 401 when auth is required (implemented).
- Insufficient scope returns 403 (implemented).
- Logs contain no raw key or prompt body (redaction processor in place).
- Retention deletes expired telemetry (implemented).
