from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # LLM
    llm_provider: Literal[
        "ollama",
        "openai-compatible",
    ] = "ollama"

    llm_model: str = Field(min_length=1)
    llm_base_url: AnyHttpUrl
    llm_api_key: SecretStr | None = None

    llm_temperature: float = Field(
        default=0.1, ge=0, le=1
    )

    llm_max_output_tokens: int = Field(
        default=4096, gt=0
    )

    llm_timeout_seconds: float = Field(
        default=180, gt=0
    )

    llm_retries: int = Field(
        default=1, ge=0
    )

    llm_allow_remote: bool = False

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