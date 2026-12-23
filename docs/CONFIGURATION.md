# Configuration

See `backend/.env.example`. Important settings:

| Setting | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string (owner; used for migrations) |
| `DATABASE_APP_URL` | Optional non-owner runtime role; set it to enforce RLS |
| `AUTH_REQUIRED` | Enforce API keys (true in shared environments) |
| `BOOTSTRAP_API_KEY` | Raw key created for the bootstrap tenant; never logged |
| `OPENAI_API_KEY` | Empty => deterministic mock provider |
| `OPENAI_BASE_URL` | OpenAI-compatible endpoint; a Groq URL switches the built-in models to Groq |
| `DEFAULT_LLM_MODEL` | Model used when a run does not name one |
| `JUDGE_MODEL` | Model that grades `judge` runs; empty => the tested model grades itself |
| `LLM_MAX_RETRIES` | Provider retries, including on rate limits |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP export for backend self-telemetry |
| `MAX_INGEST_BATCH_SIZE` | Batch limit for ingestion |
| `MAX_PAYLOAD_BYTES` | Request-body ceiling (413 above it) |
| `RATE_LIMIT_REQUESTS` | Per-caller requests per window |
| `RATE_LIMIT_WINDOW_SECONDS` | Rate-limit window length |
| `RATE_LIMIT_REDIS_ENABLED` | Share rate-limit counters across replicas through Redis |
| `ASYNC_EXECUTION` | Queue evaluation/benchmark runs instead of running in the request |
| `ASYNC_INGESTION` | Queue batch ingestion behind the worker (payload stored in PostgreSQL) |
| `WORKER_MAX_ATTEMPTS` | Attempts before a failed job goes to the dead-letter stream |
| `RETENTION_ENABLED` | Gate the scheduled retention job |
| `RETENTION_*_DAYS` | Per-table retention windows (non-positive keeps forever) |
| `ARCHIVE_ENABLED` | Archive expired traces/spans before retention deletes them |
| `ARCHIVE_BACKEND` | `local` (default) or `s3` for S3/MinIO/R2 |
| `ARCHIVE_DIR` | Durable directory (or mounted volume) for local objects |
| `ARCHIVE_S3_BUCKET` / `ARCHIVE_S3_PREFIX` | Bucket and optional key prefix for the S3 backend |
| `ARCHIVE_S3_ENDPOINT_URL` | Custom endpoint for MinIO/R2 (empty for AWS S3) |
| `ARCHIVE_S3_REGION` | Region for the S3 client; credentials use the AWS chain |
| `RETENTION_INTERVAL_SECONDS` | Cadence of the scheduled retention job (`0` disables) |
| `ARCHIVE_VERIFY_INTERVAL_SECONDS` | Cadence of the cold-archive integrity scan (`0` disables) |
| `SCHEDULER_RUN_ON_START` | Run due jobs immediately when the scheduler starts |
