from typing import Any

import pytest
from pydantic import AnyHttpUrl, SecretStr, ValidationError

from homecare_ai.config import Settings


def test_rejects_remote_database_url_without_explicit_permission() -> None:
    opts: dict[str, Any] = {
        "_env_file": None,
        "ai_database_url": "postgresql+psycopg://user:pass@db.example.com:5432/ai",
        "llm_base_url": AnyHttpUrl("http://127.0.0.1:11434/v1"),
    }
    with pytest.raises(ValidationError, match="loopback"):
        Settings(**opts)


def test_allows_loopback_postgres_and_distinct_migration_url() -> None:
    opts: dict[str, Any] = {
        "_env_file": None,
        "ai_database_url": "postgresql+psycopg://app:secret@127.0.0.1:55432/homecare_ai_dev",
        "ai_migration_database_url": SecretStr(
            "postgresql+psycopg://migrator:secret@127.0.0.1:55432/homecare_ai_dev"
        ),
        "llm_base_url": AnyHttpUrl("http://127.0.0.1:11434/v1"),
    }
    settings = Settings(**opts)

    assert settings.migration_database_url.endswith("/homecare_ai_dev")


def test_rejects_non_loopback_plaintext_http_for_gateway_and_jwks() -> None:
    gw_opts: dict[str, Any] = {
        "_env_file": None,
        "ai_gateway_url": AnyHttpUrl("http://gateway.example.com"),
    }
    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(**gw_opts)
    jwks_opts: dict[str, Any] = {
        "_env_file": None,
        "ai_jwks_url": AnyHttpUrl("http://auth.example.com/jwks.json"),
    }
    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(**jwks_opts)


def test_production_requires_ai_gateway_secret() -> None:
    prod_opts: dict[str, Any] = {
        "_env_file": None,
        "app_env": "production",
        "ai_database_url": "postgresql+psycopg://app:secret@127.0.0.1:5432/homecare_ai",
        "ai_gateway_secret": None,
    }
    with pytest.raises(ValidationError, match="AI_GATEWAY_SECRET"):
        Settings(**prod_opts)
