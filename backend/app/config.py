from __future__ import annotations

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AETHER"
    app_version: str = "0.2.0"
    environment: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://arp:arp@localhost:5432/arp"
    # Optional non-owner runtime role. When set, the API and worker use it so RLS
    # applies; migrations keep using DATABASE_URL (owner).
    database_app_url: str | None = None
    redis_url: str = "redis://localhost:6379/0"

    # LLM providers (OpenAI-compatible). Empty key => deterministic mock provider.
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    default_llm_model: str = "gpt-4o-mini"
    # Grades `judge` evaluations. Empty => the tested model grades itself.
    judge_model: str | None = None
    # The client waits and retries on 429, which free tiers return often.
    llm_max_retries: int = 6

    @field_validator("judge_model", mode="before")
    @classmethod
    def _blank_judge_model_is_unset(cls, value: str | None) -> str | None:
        return value or None

    # Observability
    otel_service_name: str = "aether-backend"
    otel_exporter_otlp_endpoint: str | None = None
    prometheus_enabled: bool = True
    log_level: str = "INFO"

    # Security / tenancy
    auth_required: bool = False
    api_key_header: str = "X-API-Key"
    # Comma separated raw keys accepted in addition to database-backed keys.
    # Intended for local development and CI only.
    api_keys: str = ""
    bootstrap_tenant_slug: str = "default"
    bootstrap_tenant_name: str = "Default Tenant"
    bootstrap_project_slug: str = "default"
    bootstrap_project_name: str = "Default Project"
    # Raw key created for the bootstrap tenant at startup. Never logged.
    bootstrap_api_key: str | None = None

    # Ingestion limits
    max_ingest_batch_size: int = 500
    max_payload_bytes: int = 2_000_000

    # Edge protections. Rate limiting is per caller (API key, else client host) and
    # shared through Redis so replicas enforce one budget; it falls back to a local
    # counter if Redis is unavailable.
    rate_limit_enabled: bool = True
    rate_limit_requests: int = 300
    rate_limit_window_seconds: int = 60
    rate_limit_redis_enabled: bool = True
    rate_limit_redis_prefix: str = "aether:ratelimit"
    rate_limit_redis_timeout_seconds: float = 1.0

    # Retention. Operated by the scheduled job (`python -m app.jobs.retention`) and the
    # admin endpoint. A non-positive window keeps that table forever.
    retention_enabled: bool = False
    retention_trace_days: int = 30
    retention_failure_days: int = 90
    retention_eval_run_days: int = 180
    retention_benchmark_run_days: int = 180
    retention_routing_decision_days: int = 90
    retention_ingest_batch_days: int = 7
    retention_cost_recommendation_days: int = 180

    # Cold archive. When enabled, retention writes expired traces and spans to a
    # compressed object under ARCHIVE_DIR before deleting them; a manifest row
    # records the checksum and counts. Keep the directory on durable storage.
    archive_enabled: bool = False
    # local writes under ARCHIVE_DIR; s3 uses an S3-compatible bucket
    # (AWS S3, MinIO, R2) and the standard AWS credential chain.
    archive_backend: str = "local"
    archive_dir: str = "./data/archive"
    archive_s3_bucket: str = ""
    archive_s3_prefix: str = ""
    archive_s3_endpoint_url: str = ""
    archive_s3_region: str = "us-east-1"
    # Delete cold objects older than this many days (0 keeps them forever).
    # Each removal appends a tombstone; manifests are never rewritten.
    archive_retention_days: int = 0

    # Scheduled maintenance process (`python -m app.jobs.scheduler`).
    scheduler_run_on_start: bool = False
    retention_interval_seconds: int = 86400
    archive_verify_interval_seconds: int = 86400
    archive_expire_interval_seconds: int = 86400

    # Worker. Synchronous execution keeps the v1 contract; enable to queue runs.
    async_execution: bool = False
    # Queue batch ingestion too. Ingestion jobs carry only the batch id; the
    # request payload is persisted on `ingest_batches` for the worker to replay.
    async_ingestion: bool = False
    worker_stream: str = "aether:jobs"
    worker_group: str = "aether-workers"
    worker_consumer: str = "worker-1"
    worker_block_ms: int = 5000
    worker_batch_size: int = 10
    worker_max_attempts: int = 3
    worker_retry_backoff_ms: int = 250
    worker_dead_letter_stream: str = "aether:jobs:dead"
    worker_dead_letter_maxlen: int = 1000
    worker_metrics_port: int = 9100

    cors_origins: str = "*"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
