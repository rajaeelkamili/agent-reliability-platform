# Testing

```bash
cd backend
pytest
ruff check app tests
mypy app
alembic check
```

Tests create an isolated `<database>_test` database, run migrations, truncate between tests, and
cover health, traces, tenancy isolation, scopes, routing evidence, cost evidence, failure
idempotency, batch-ingest idempotency, partial traces, timeline/critical-path reconstruction,
evaluator reproducibility, benchmark trials/confidence intervals, SLOs, RCA, budget
enforcement, retention, worker dispatch, edge protections and pagination.
`test_contracts.py` pins the response shapes the console reads and
`test_contract_openapi.py` fails when `docs/openapi.json` drifts from the live schema.
They require a running PostgreSQL.

```bash
cd sdk/python
pip install -e ".[dev]"
pytest
ruff check aether_sdk tests
```

The SDK tests use `httpx.MockTransport`, so they need no server or database.

```bash
cd frontend
npm run build
npm test
```

Unit tests cover formatting, API/error handling, the sign-in gate and the key-management view
(Vitest + Testing Library, no server needed).

```bash
cd frontend
npm run test:e2e
```

Playwright drives the real console against a running API. Start the backend with
`AUTH_REQUIRED=true` and a known bootstrap key, then point the suite at it:

```bash
export E2E_API_KEY=<bootstrap-key>      # defaults to dev-admin-key-change-me
export E2E_API_URL=http://127.0.0.1:8000
npm run test:e2e
```

The suite signs in, creates and revokes a key, and walks every route. It also checks each route against
the axe accessibility rules and for sideways scrolling on a phone. It starts Vite on port 5174
unless `E2E_BASE_URL` is set. Set `E2E_AUTH_REQUIRED=false` to skip the sign-in spec when testing an
open local backend.
