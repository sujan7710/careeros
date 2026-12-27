"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized, validated application settings."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "CAREEROS"
    app_version: str = "0.1.0"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    database_url: str = Field(
        default="postgresql+psycopg://careeros:careeros_dev_password@localhost:5432/careeros",
        description="SQLAlchemy database connection string.",
    )
    redis_url: str = "redis://localhost:6379/0"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    trusted_hosts: str = "*"
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout_seconds: int = Field(default=30, ge=5, le=120)
    metrics_enabled: bool = True
    metrics_require_auth_in_production: bool = True

    collector_user_agent: str = (
        "CAREEROS-Monitor/0.2 (+https://github.com/careeros/monitor; contact=local-dev)"
    )
    collector_timeout_seconds: int = Field(default=20, ge=1, le=120)
    collector_max_retries: int = Field(default=2, ge=0, le=5)
    collector_backoff_base_seconds: float = Field(default=1.0, ge=0.1, le=30.0)
    collector_default_delay_seconds: float = Field(default=1.0, ge=0.0, le=60.0)
    collector_respect_robots_txt: bool = True
    collector_max_gov_documents_per_check: int = Field(default=10, ge=1, le=100)
    collector_max_document_bytes: int = Field(default=20 * 1024 * 1024, ge=1024)

    raw_document_storage_dir: str = "data/raw_documents"
    resume_storage_dir: str = "data/resumes"
    resume_max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)

    # Optional comma-separated private board identifiers (never hardcoded/invented)
    greenhouse_board_tokens: str = ""
    lever_site_names: str = ""
    ashby_org_slugs: str = ""

    # Celery / Redis background monitoring settings
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    celery_default_monitor_interval_minutes: int = Field(default=1440, ge=5, le=10080)

    # Authentication & session security
    auth_session_cookie_name: str = "careeros_session"
    auth_csrf_cookie_name: str = "careeros_csrf"
    auth_csrf_header_name: str = "X-CSRF-Token"
    auth_session_ttl_hours: int = Field(default=24, ge=1, le=720)
    auth_cookie_secure: bool | None = None
    auth_csrf_enabled: bool = True
    auth_login_max_attempts: int = Field(default=5, ge=1, le=50)
    auth_login_window_seconds: int = Field(default=300, ge=10, le=3600)
    auth_rate_limit_fail_closed: bool | None = None
    owner_init_token: str = ""
    docs_enabled_in_production: bool = False

    # Alerts & Daily Digest scheduling
    display_timezone: str = "Asia/Kolkata"
    daily_digest_hour_ist: int = Field(default=8, ge=0, le=23)
    daily_digest_minute_ist: int = Field(default=0, ge=0, le=59)

    llm_provider: str = "none"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_timeout_seconds: int = Field(default=30, ge=5, le=120)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_max_context_chars: int = Field(default=12000, ge=1000, le=60000)

    # Embeddings & RAG (local deterministic hash-embedder default; OpenAI optional)
    embedding_provider: str = "local_hash"
    embedding_model: str = "careeros-hash-v1"
    embedding_dim: int = Field(default=128, ge=32, le=3072)

    # Assistant orchestration & safety limits
    assistant_max_tool_calls: int = Field(default=4, ge=1, le=8)
    assistant_history_window: int = Field(default=10, ge=2, le=40)
    assistant_max_message_chars: int = Field(default=4000, ge=100, le=16000)
    assistant_approval_ttl_minutes: int = Field(default=30, ge=5, le=1440)
    assistant_rate_limit_per_minute: int = Field(default=20, ge=1, le=120)

    @property
    def effective_rate_limit_fail_closed(self) -> bool:
        """Fail closed (HTTP 503) if Redis is unavailable in production/staging."""
        if self.auth_rate_limit_fail_closed is not None:
            return self.auth_rate_limit_fail_closed
        return self.app_env in ("production", "staging")

    @property
    def effective_cookie_secure(self) -> bool:
        """Default Secure=True outside development/test so production never degrades."""
        if self.auth_cookie_secure is not None:
            return self.auth_cookie_secure
        return self.app_env in ("production", "staging")

    @property
    def effective_celery_broker_url(self) -> str:
        return self.celery_broker_url.strip() or self.redis_url

    @property
    def effective_celery_result_backend(self) -> str:
        return self.celery_result_backend.strip() or self.redis_url

    @property
    def greenhouse_board_token_list(self) -> list[str]:
        return [t.strip() for t in self.greenhouse_board_tokens.split(",") if t.strip()]

    @property
    def lever_site_name_list(self) -> list[str]:
        return [s.strip() for s in self.lever_site_names.split(",") if s.strip()]

    @property
    def ashby_org_slug_list(self) -> list[str]:
        return [s.strip() for s in self.ashby_org_slugs.split(",") if s.strip()]

    @property
    def trusted_host_list(self) -> list[str]:
        return [h.strip() for h in self.trusted_hosts.split(",") if h.strip()]

    def validate_production_settings(self) -> list[str]:
        """Return list of production misconfiguration errors (empty when valid)."""
        if self.app_env != "production":
            return []
        errors: list[str] = []
        if self.debug:
            errors.append("DEBUG must be false in production.")
        if not self.effective_cookie_secure:
            errors.append("AUTH_COOKIE_SECURE must be true in production.")
        if not self.auth_csrf_enabled:
            errors.append("AUTH_CSRF_ENABLED must be true in production.")
        if "*" in self.cors_origin_list:
            errors.append("CORS_ORIGINS must not contain wildcard '*' in production.")
        if "careeros_dev_password" in self.database_url or "change_me" in self.database_url:
            errors.append("DATABASE_URL must not use default development/placeholder credentials in production.")
        if not self.effective_rate_limit_fail_closed:
            errors.append("AUTH_RATE_LIMIT_FAIL_CLOSED should be true in production.")
        if self.llm_provider.strip().lower() in ("openai", "gemini") and not self.llm_api_key.strip():
            errors.append(f"LLM_API_KEY is required when LLM_PROVIDER={self.llm_provider}.")
        return errors

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins cleanly."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        return value.upper().strip()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()

