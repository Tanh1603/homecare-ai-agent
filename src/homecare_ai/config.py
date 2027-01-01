from functools import lru_cache
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AnyHttpUrl, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


def is_loopback_host(target: str) -> bool:
    """Return True if a URL or hostname resolves to localhost/loopback."""
    host = urlsplit(target).hostname or target
    if not host:
        return False
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host.casefold() == "localhost"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", ".env.ai-local"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # Application
    app_name: str = "homecare-ai"
    app_env: str = "development"
    log_level: str = "INFO"

    # AI-owned durable state; never use HomeCare domain tables here.
    ai_database_url: str = "sqlite:///homecare_dev.db"
    ai_migration_database_url: SecretStr | None = None
    ai_allow_remote_database: bool = False
    ai_db_pool_size: int = Field(default=10, ge=1, le=50)
    ai_db_max_overflow: int = Field(default=10, ge=0, le=50)
    ai_redis_url: str = "redis://127.0.0.1:6379/0"
    ai_rabbitmq_url: str = "amqp://guest:guest@127.0.0.1:5672/"

    # Supabase JWT & Gateway origin boundary. Protected routes fail closed if unset.
    ai_jwt_issuer: str | None = None
    ai_jwt_audience: str = "authenticated"
    ai_jwks_url: AnyHttpUrl | None = None
    ai_gateway_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:8080")
    ai_gateway_timeout_seconds: float = Field(default=10, gt=0, le=60)
    ai_gateway_read_limit: int = Field(default=16, gt=0, le=100)
    ai_gateway_secret: SecretStr | None = None
    ai_allow_remote_http: bool = False

    # LLM
    llm_provider: Literal["ollama", "openai-compatible"] = "ollama"
    llm_model: str = Field(default="qwen3.5:9b", min_length=1)
    llm_base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:11434/v1")
    llm_api_key: SecretStr | None = None
    llm_temperature: float = Field(default=0.1, ge=0, le=1)
    llm_max_output_tokens: int = Field(default=4096, gt=0)
    llm_timeout_seconds: float = Field(default=180, gt=0)
    llm_retries: int = Field(default=1, ge=0)
    llm_allow_remote: bool = False

    # Agent budget
    agent_request_limit: int = Field(default=10, gt=0)
    agent_total_token_limit: int = Field(default=100000, gt=0)
    agent_tool_call_limit: int = Field(default=20, gt=0)
    agent_run_timeout_seconds: float = Field(default=300, gt=0)
    ai_user_daily_token_limit: int = Field(default=300000, gt=0)
    ai_user_max_concurrent_runs: int = Field(default=2, gt=0)
    ai_enable_timed_out_status: bool = False
    ai_run_max_attempts: int = Field(default=3, ge=1, le=5)
    ai_lease_heartbeat_seconds: float = Field(default=15.0, gt=0, le=120)
    ai_cancel_poll_interval_seconds: float = Field(default=0.5, gt=0.05, le=10)
    ai_max_images_per_turn: int = Field(default=3, ge=1, le=10)
    ai_max_image_bytes: int = Field(
        default=5 * 1024 * 1024, ge=65_536, le=20 * 1024 * 1024
    )

    # Independent read-only technical web search (no vector DB / no paid provisioning)
    web_search_enabled: bool = False
    web_search_provider: Literal["duckduckgo", "tavily", "brave", "serper"] = (
        "duckduckgo"
    )
    web_search_api_key: SecretStr | None = None
    web_search_max_results: int = Field(default=5, ge=1, le=10)
    web_search_timeout_seconds: float = Field(default=8.0, gt=0, le=30)

    @model_validator(mode="after")
    def validate_boundaries(self) -> "Settings":
        runtime_url = make_url(self.ai_database_url)
        if runtime_url.drivername not in {"sqlite", "postgresql+psycopg"}:
            raise ValueError(
                "AI_DATABASE_URL must use SQLite or PostgreSQL with psycopg"
            )
        if self.app_env == "production":
            if runtime_url.drivername == "sqlite":
                raise ValueError("Production AI_DATABASE_URL must use PostgreSQL")
            if (
                self.ai_gateway_secret is None
                or not self.ai_gateway_secret.get_secret_value().strip()
            ):
                raise ValueError("Production AI_GATEWAY_SECRET must be configured")
        if runtime_url.drivername == "postgresql+psycopg":
            self._require_local_database_target(runtime_url, "AI_DATABASE_URL")

        if self.ai_migration_database_url is not None:
            migration_url = make_url(self.ai_migration_database_url.get_secret_value())
            if migration_url.drivername != "postgresql+psycopg":
                raise ValueError(
                    "AI_MIGRATION_DATABASE_URL must use PostgreSQL with psycopg"
                )
            self._require_local_database_target(
                migration_url, "AI_MIGRATION_DATABASE_URL"
            )
            if (
                runtime_url.drivername != migration_url.drivername
                or runtime_url.host != migration_url.host
                or runtime_url.port != migration_url.port
                or runtime_url.database != migration_url.database
            ):
                raise ValueError(
                    "AI_MIGRATION_DATABASE_URL must target the AI runtime database"
                )

        if not self.ai_jwt_audience.strip():
            raise ValueError("AI_JWT_AUDIENCE must not be empty")
        if self.ai_jwt_issuer is not None and not self.ai_jwt_issuer.strip():
            raise ValueError("AI_JWT_ISSUER must not be empty")

        self._require_safe_http(self.ai_gateway_url, "AI_GATEWAY_URL")
        if self.ai_jwks_url is not None:
            self._require_safe_http(self.ai_jwks_url, "AI_JWKS_URL")

        if not is_loopback_host(str(self.llm_base_url)) and not self.llm_allow_remote:
            raise ValueError("Remote model endpoints require LLM_ALLOW_REMOTE=true")
        return self

    def _require_local_database_target(self, url: object, setting: str) -> None:
        host = getattr(url, "host", None)
        if not (host and is_loopback_host(host)) and not self.ai_allow_remote_database:
            raise ValueError(
                f"{setting} must use a loopback host unless "
                "AI_ALLOW_REMOTE_DATABASE=true"
            )

    def _require_safe_http(self, url: AnyHttpUrl, setting: str) -> None:
        raw = str(url)
        scheme = urlsplit(raw).scheme.casefold()
        if (
            scheme != "https"
            and not is_loopback_host(raw)
            and not self.ai_allow_remote_http
        ):
            raise ValueError(
                f"{setting} must use HTTPS for non-loopback hosts unless "
                "AI_ALLOW_REMOTE_HTTP=true"
            )

    @property
    def migration_database_url(self) -> str:
        if self.ai_migration_database_url is not None:
            return self.ai_migration_database_url.get_secret_value()
        return self.ai_database_url

    @property
    def has_jwt_verification_config(self) -> bool:
        return bool(self.ai_jwt_issuer and self.ai_jwks_url and self.ai_jwt_audience)


@lru_cache
def get_settings() -> Settings:
    return Settings()
