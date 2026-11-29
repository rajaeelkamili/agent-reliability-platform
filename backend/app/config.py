from __future__ import annotations

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Agent Reliability & Cost Optimization Platform"
    app_version: str = "0.1.0"
    debug: bool = False
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://arp:arp@localhost:5432/arp"
    redis_url: str = "redis://localhost:6379/0"

    # LLM providers (OpenAI-compatible)
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    default_llm_model: str = "gpt-4o-mini"

    # Observability
    otel_service_name: str = "arp-backend"
    otel_exporter_otlp_endpoint: str | None = None
    prometheus_enabled: bool = True

    # Security
    api_key_header: str = "X-API-Key"
    require_api_key: bool = False
    api_keys: str = ""  # comma separated

    cors_origins: str = "*"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
