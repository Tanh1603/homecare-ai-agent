from functools import lru_cache
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AnyHttpUrl, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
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

    # LLM
    llm_provider: Literal[
        "ollama",
        "openai-compatible",
    ] = "ollama"

    llm_model: str = Field(default="qwen3.5:9b", min_length=1)
    llm_base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:11434/v1")
    llm_api_key: SecretStr | None = None

    llm_temperature: float = Field(default=0.1, ge=0, le=1)

    llm_max_output_tokens: int = Field(default=4096, gt=0)

    llm_timeout_seconds: float = Field(default=180, gt=0)

    llm_retries: int = Field(default=1, ge=0)

    llm_allow_remote: bool = False

    @model_validator(mode="after")
    def require_explicit_remote_model_permission(self) -> "Settings":
        database_driver = make_url(self.ai_database_url).drivername
        if database_driver not in {"sqlite", "postgresql+psycopg"}:
            raise ValueError(
                "AI_DATABASE_URL must use SQLite or PostgreSQL with psycopg"
            )
        if self.app_env == "production" and database_driver == "sqlite":
            raise ValueError("Production AI_DATABASE_URL must use PostgreSQL")
        host = urlsplit(str(self.llm_base_url)).hostname or ""
        try:
            is_loopback = ip_address(host).is_loopback
        except ValueError:
            is_loopback = host.casefold() == "localhost"
        if not is_loopback and not self.llm_allow_remote:
            raise ValueError("Remote model endpoints require LLM_ALLOW_REMOTE=true")
        return self

    # Agent limits
    agent_request_limit: int = Field(default=10, gt=0)
    agent_total_token_limit: int = Field(default=20000, gt=0)
    agent_tool_call_limit: int = Field(default=20, gt=0)
    agent_run_timeout_seconds: float = Field(default=300, gt=0)

    # Research
    research_writes_enabled: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
