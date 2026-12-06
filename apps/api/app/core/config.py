from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: str = "development"
    app_name: str = "Enterprise Frontend Transformation Platform"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    jwt_secret_key: str = "dev-only-insecure-secret-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    allow_public_registration: bool = True

    database_url: str = "sqlite:///./eftp_dev.db"
    redis_url: str = "redis://localhost:6379/0"
    rate_limit_requests_per_minute: int = 120

    # GitHub App & Isolated Workspaces (Phase 2)
    github_app_id: str | None = None
    github_app_private_key_path: str | None = None
    github_app_private_key: str | None = None
    github_webhook_secret: str | None = None
    github_api_base_url: str = "https://api.github.com"
    workspace_root: str = "./data/workspaces"

    # Figma, LiteLLM & Temporal (Phase 4-5)
    figma_api_base_url: str = "https://api.figma.com/v1"
    litellm_api_base: str | None = None
    litellm_api_key: str | None = None
    default_model: str = "gpt-4o-mini"
    token_budget_per_request: int = 120000
    monthly_token_budget_per_org: int = 2_000_000
    monthly_cost_budget_usd_per_org: float = 50.0
    temporal_host: str | None = None
    temporal_namespace: str = "default"

    # Observability & Tracing (Phase 9)
    otel_service_name: str = "eftp-api"
    otel_exporter_otlp_endpoint: str | None = None
    langfuse_host: str | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None

    # Sandbox & Object Storage (Phase 6)
    artifact_root: str = "./data/artifacts"
    sandbox_mode: str = "auto"  # auto | gvisor | docker | local_isolated
    sandbox_timeout_seconds: int = 120
    visual_diff_threshold: float = 0.05

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
