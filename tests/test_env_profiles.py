"""Regression tests for centralized DEV/TEST/PROD env profiles and Docker Compose."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = "compose.ai-agent.yml"
ENV_PROFILES = ("dev", "test", "prod")


def _parse_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip()
    return values


def _docker_available() -> bool:
    try:
        r = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def test_env_templates_exist_and_isolate_dev_test_prod() -> None:
    dev = _parse_env(REPO_ROOT / ".env.dev.example")
    test_env = _parse_env(REPO_ROOT / ".env.test.example")
    prod = _parse_env(REPO_ROOT / ".env.prod.example")

    assert dev["HOMECARE_ENV"] == "dev"
    assert dev["HOMECARE_NETWORK_NAME"] == "homecare-shared"
    assert dev["WEB_SEARCH_ENABLED"] == "false"

    assert test_env["HOMECARE_ENV"] == "test"
    assert test_env["HOMECARE_NETWORK_NAME"] == "homecare-test-shared"
    assert test_env["WEB_SEARCH_ENABLED"] == "false"
    assert test_env["AI_DATABASE_URL"].endswith("/ai_test")
    assert test_env["AI_REDIS_URL"].endswith("/1")
    assert test_env["AI_RABBITMQ_URL"].endswith("/test")
    assert "e2e-jwks" in test_env["AI_JWKS_URL"]
    raw_test = (REPO_ROOT / ".env.test.example").read_text(encoding="utf-8").lower()
    for forbidden in ("neon.tech", "supabase.co"):
        assert forbidden not in raw_test

    assert prod["HOMECARE_ENV"] == "prod"
    assert prod["APP_ENV"] == "production"
    assert prod["HOMECARE_NETWORK_NAME"] == "homecare-prod-shared"
    assert prod["WEB_SEARCH_ENABLED"] == "false"
    assert "sslmode=require" in prod["AI_DATABASE_URL"]
    assert prod["AI_REDIS_URL"].startswith("rediss://")
    assert prod["AI_RABBITMQ_URL"].startswith("amqps://")
    raw_prod = (REPO_ROOT / ".env.prod.example").read_text(encoding="utf-8")
    assert "change_me_local" not in raw_prod
    assert "localhost" not in raw_prod


def test_gitignore_protects_real_env_files_and_tracks_examples() -> None:
    for env in ENV_PROFILES:
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", f".env.{env}"], cwd=REPO_ROOT, check=False
        )
        assert ignored.returncode == 0, f".env.{env} must be gitignored"
        tracked = subprocess.run(
            ["git", "check-ignore", "-q", f".env.{env}.example"],
            cwd=REPO_ROOT,
            check=False,
        )
        assert tracked.returncode != 0, f".env.{env}.example must NOT be gitignored"


@pytest.mark.skipif(not _docker_available(), reason="docker compose CLI unavailable")
def test_compose_validates_all_profiles_and_fails_fast_when_incomplete() -> None:
    for env in ENV_PROFILES:
        env_path = REPO_ROOT / f".env.{env}.example"
        proc = subprocess.run(
            [
                "docker",
                "compose",
                "--env-file",
                str(env_path),
                "-f",
                COMPOSE_FILE,
                "--profile",
                "migrate",
                "config",
                "--format",
                "json",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"{env} failed: {proc.stderr}"
        cfg = json.loads(proc.stdout)
        assert cfg["name"] == f"homecare-ai-agent-{env}"
        services = cfg["services"]
        assert set(services.keys()) == {"ai-migrate", "ai-api", "ai-worker"}
        assert "AI_JWKS_URL" in services["ai-api"]["environment"]
        assert "AI_JWKS_URL" not in services["ai-worker"]["environment"]
        for svc_name in ("ai-api", "ai-worker"):
            for ws_key in (
                "WEB_SEARCH_ENABLED",
                "WEB_SEARCH_PROVIDER",
                "WEB_SEARCH_API_KEY",
                "WEB_SEARCH_MAX_RESULTS",
                "WEB_SEARCH_TIMEOUT_SECONDS",
            ):
                assert ws_key in services[svc_name]["environment"]
        assert "container_name" not in services["ai-api"]
        assert "container_name" not in services["ai-worker"]

    with tempfile.NamedTemporaryFile(
        "w", suffix=".env", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write("HOMECARE_ENV=test\n")
        tmp_path = Path(tmp.name)
    try:
        proc = subprocess.run(
            [
                "docker",
                "compose",
                "--env-file",
                str(tmp_path),
                "-f",
                COMPOSE_FILE,
                "config",
                "-q",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode != 0
        assert "required" in proc.stderr.lower()
    finally:
        tmp_path.unlink(missing_ok=True)
