"""Automated tests for homecare-ai-agent Azure deployment shell scripts & workflows.

Self-contained inside homecare-ai-agent (no sibling repository required).
Mocks `docker` in PATH and spins up a local IMDS/Key Vault HTTP stub to validate
bash syntax, `.env` parsing with `&` in Neon URLs, immutable tag validation,
`RUN_AI_MIGRATIONS=false`, migration failure propagation, Key Vault atomic sync
& empty-overwrite guard, and workflow YAML invariants.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AI_ROOT = Path(__file__).resolve().parents[3]
AI_AZURE_DIR = AI_ROOT / "deploy" / "azure"
AI_WORKFLOWS_DIR = AI_ROOT / ".github" / "workflows"


def parse_remote_exit(raw_json: str) -> tuple[int, str]:
    """Exact mirror of the remote exit parser embedded in deploy-azure.yml."""
    data = json.loads(raw_json)
    messages = [item.get("message", "") for item in data.get("value", [])]
    combined = "\n".join(messages)
    matches = re.findall(r"HOMECARE_REMOTE_EXIT=(\d+)", combined)
    if not matches:
        return 1, combined
    return int(matches[-1]), combined


def test_remote_exit_parser() -> None:
    ok_payload = json.dumps({"value": [{"message": "[OK] deployed\nHOMECARE_REMOTE_EXIT=0\n"}]})
    rc, _ = parse_remote_exit(ok_payload)
    assert rc == 0, f"Expected 0, got {rc}"

    fail_payload = json.dumps({"value": [{"message": "[ERROR] migration failed\nHOMECARE_REMOTE_EXIT=2\n"}]})
    rc, _ = parse_remote_exit(fail_payload)
    assert rc == 2, f"Expected 2, got {rc}"

    missing_sentinel = json.dumps({"value": [{"message": "az exited 0 but script crashed"}]})
    rc, _ = parse_remote_exit(missing_sentinel)
    assert rc == 1, f"Expected 1 when sentinel missing, got {rc}"
    print("PASS: test_remote_exit_parser")


def test_workflow_yaml_and_guards() -> None:
    import yaml

    workflow_files = [
        AI_WORKFLOWS_DIR / "publish-image.yml",
        AI_WORKFLOWS_DIR / "deploy-azure.yml",
    ]
    for wf in workflow_files:
        doc = yaml.safe_load(wf.read_text(encoding="utf-8"))
        assert isinstance(doc, dict) and "jobs" in doc, f"Invalid workflow YAML: {wf}"
        for job_name, job in doc["jobs"].items():
            for step in job.get("steps", []):
                run_cmd = step.get("run", "")
                assert "${{ inputs." not in run_cmd, (
                    f"Untrusted inline inputs interpolation in {wf.name} job={job_name} step={step.get('name')}"
                )

    deploy_wf = AI_WORKFLOWS_DIR / "deploy-azure.yml"
    wf_text = deploy_wf.read_text(encoding="utf-8")
    doc = yaml.safe_load(wf_text)
    triggers = doc.get("on", doc.get(True, {}))
    assert "workflow_call" in triggers, f"Missing workflow_call in {deploy_wf}"
    assert "workflow_dispatch" in triggers, f"Missing workflow_dispatch in {deploy_wf}"
    assert "workflow_run" not in triggers, f"Broken workflow_run still present in {deploy_wf}"

    # Verify AI workflow fixed the `inputs.run_ai_migrations || true` bug
    assert "inputs.run_ai_migrations || true" not in wf_text
    assert 'INPUT_RUN_MIGRATIONS}" == "false"' in wf_text

    for sh in [
        AI_AZURE_DIR / "deploy.sh",
        AI_AZURE_DIR / "rollback.sh",
        AI_AZURE_DIR / "healthcheck.sh",
    ]:
        content = sh.read_text(encoding="utf-8")
        assert 'source "${ENV_FILE}"' not in content, f"Unsafe source of ENV_FILE in {sh}"
        assert 'source "${PREV_MANIFEST}"' not in content, f"Unsafe source of PREV_MANIFEST in {sh}"

    assert "az keyvault secret set" in wf_text, f"Missing Key Vault sync in {deploy_wf}"
    assert "--file" in wf_text, f"Key Vault secret set must use --file in {deploy_wf}"
    rc_section = wf_text.split("az vm run-command invoke", 1)[1]
    assert "AZURE_ENV_FILE" not in rc_section, f"Secret AZURE_ENV_FILE referenced in Run Command section of {deploy_wf}"

    compose_req = set(
        re.findall(r"\$\{([A-Z][A-Z0-9_]*):\?", (AI_AZURE_DIR / "compose.azure.yml").read_text(encoding="utf-8"))
    ) - {"AI_IMAGE_TAG"}
    for check_path in [AI_AZURE_DIR / "sync-env.ps1", AI_AZURE_DIR / "deploy.sh", deploy_wf]:
        txt = check_path.read_text(encoding="utf-8")
        missing = sorted(k for k in compose_req if k not in txt)
        assert not missing, f"[ai] {check_path.name} missing required compose vars: {missing}"

    print("PASS: test_workflow_yaml_and_guards")


def find_working_bash() -> str | None:
    """Find Git Bash or Unix bash on Windows/Linux (excluding broken WSL shim)."""
    candidates: list[str | None] = []
    git_exe = shutil.which("git")
    if git_exe:
        git_root = Path(git_exe).resolve().parents[1]
        candidates.extend([str(git_root / "bin" / "bash.exe"), str(git_root / "usr" / "bin" / "bash.exe")])
    candidates.append(shutil.which("bash"))
    for cand in candidates:
        if not cand or not Path(cand).exists():
            continue
        if "System32" in cand:
            continue
        try:
            r = subprocess.run([cand, "-c", "echo ok"], capture_output=True, text=True, timeout=5)
            if r.returncode == 0 and r.stdout.strip() == "ok":
                return cand
        except Exception:
            continue
    return None


def test_bash_scripts_execution() -> None:
    bash = find_working_bash()
    if not bash:
        print("SKIP: No working bash found on host")
        return

    for sh in [
        AI_AZURE_DIR / "deploy.sh",
        AI_AZURE_DIR / "rollback.sh",
        AI_AZURE_DIR / "healthcheck.sh",
    ]:
        r = subprocess.run([bash, "-n", str(sh)], capture_output=True, text=True)
        assert r.returncode == 0, f"bash -n failed for {sh}: {r.stderr}"
    print("PASS: bash -n syntax check (all 3 homecare-ai-agent scripts)")

    with tempfile.TemporaryDirectory(prefix="homecare-ai-sh-test-") as td:
        tmp = Path(td)
        mock_bin = tmp / "bin"
        mock_bin.mkdir()
        docker_log = tmp / "docker.log"

        mock_docker = mock_bin / "docker"
        mock_docker.write_text(
            "#!/usr/bin/env bash\n"
            'echo "$*" >> "${MOCK_DOCKER_LOG}"\n'
            'if [[ "${MOCK_FAIL_MIGRATE:-false}" == "true" && "$*" == *"ai-migrate"* ]]; then\n'
            '  echo "alembic error" >&2\n'
            "  exit 17\n"
            "fi\n"
            'if [[ "$1" == "inspect" ]]; then\n'
            '  echo "healthy"\n'
            "  exit 0\n"
            "fi\n"
            'if [[ "$1" == "exec" ]]; then\n'
            "  exit 0\n"
            "fi\n"
            "exit 0\n",
            encoding="utf-8",
            newline="\n",
        )
        os.chmod(mock_docker, 0o755)

        def to_bash_path(p: Path) -> str:
            s = p.resolve().as_posix()
            if len(s) >= 2 and s[1] == ":":
                return f"/{s[0].lower()}{s[2:]}"
            return s

        py_exe = to_bash_path(Path(sys.executable))
        mock_jq = mock_bin / "jq"
        mock_jq.write_text(
            "#!/usr/bin/env bash\n"
            f'"{py_exe}" -c "import json,sys; d=json.load(sys.stdin); k=sys.argv[1].lstrip(\'.\'); v=d.get(k); sys.exit(1) if v is None else sys.stdout.write(str(v))" "$2"\n',
            encoding="utf-8",
            newline="\n",
        )
        os.chmod(mock_jq, 0o755)

        ai_dir = tmp / "ai-agent"
        ai_dir.mkdir()
        for fname in ("deploy.sh", "rollback.sh", "healthcheck.sh", "compose.azure.yml"):
            shutil.copy(AI_AZURE_DIR / fname, ai_dir / fname)

        pwn_marker = tmp / "pwned"
        env_file = ai_dir / ".env"
        valid_ai_env = (
            "GHCR_OWNER=tanh1603\n"
            "AI_DATABASE_URL=postgresql+asyncpg://u:p@ep.neon.tech/homecare_ai?sslmode=require&channel_binding=require\n"
            "AI_REDIS_URL=rediss://default:pw@redis.aivencloud.com:1234/0\n"
            "AI_RABBITMQ_URL=amqps://u:pw@host.cloudamqp.com/vhost\n"
            "AI_JWT_ISSUER=https://demo.supabase.co/auth/v1\n"
            "AI_JWKS_URL=https://demo.supabase.co/auth/v1/.well-known/jwks.json\n"
            "AI_GATEWAY_URL=http://gateway:8080\n"
            "AI_GATEWAY_SECRET=shared-secret-value\n"
            "LLM_PROVIDER=openai-compatible\n"
            "LLM_MODEL=gemini-3.1-flash-lite\n"
            "LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/\n"
            "LLM_API_KEY=llm-demo-key\n"
            f"DANGEROUS_TEST=foo&touch {pwn_marker.as_posix()}\n"
            "GHCR_USERNAME=tanh1603\n"
            "GHCR_READ_TOKEN=ghp_dummy_token_not_logged\n"
        )
        env_file.write_text(valid_ai_env, encoding="utf-8", newline="\n")

        kv_state = {"secret_value": ""}

        class MockAzureHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                if self.path.startswith("/imds"):
                    assert self.headers.get("Metadata") == "true"
                    body = json.dumps({"access_token": "mock-imds-token"}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path.startswith("/secrets/homecare-ai-env"):
                    assert self.headers.get("Authorization") == "Bearer mock-imds-token"
                    body = json.dumps({"value": kv_state["secret_value"]}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()

        server = ThreadingHTTPServer(("127.0.0.1", 0), MockAzureHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        base_env = os.environ.copy()
        base_env["PATH"] = f"{str(mock_bin)}{os.pathsep}{base_env.get('PATH', '')}"
        base_env["MOCK_DOCKER_LOG"] = to_bash_path(docker_log)
        base_env["HOMECARE_AI_DIR"] = to_bash_path(ai_dir)
        base_env["HOMECARE_AI_ENV_FILE"] = to_bash_path(env_file)

        # 1. Reject `latest` tag
        r_latest = subprocess.run([bash, to_bash_path(ai_dir / "deploy.sh"), "latest"], env=base_env, capture_output=True, text=True)
        assert r_latest.returncode != 0, "Expected `latest` tag to be rejected"
        assert not pwn_marker.exists(), ".env was evaluated as Bash!"

        # 2. Reject injected tag
        r_inj = subprocess.run([bash, to_bash_path(ai_dir / "deploy.sh"), "sha-abcdef123456;id"], env=base_env, capture_output=True, text=True)
        assert r_inj.returncode != 0, "Expected injected tag to be rejected"

        # 3. RUN_AI_MIGRATIONS=false skips ai-migrate and succeeds with `&` in .env
        docker_log.write_text("", encoding="utf-8")
        env_nomig = base_env.copy()
        env_nomig["RUN_AI_MIGRATIONS"] = "false"
        r_nomig = subprocess.run([bash, to_bash_path(ai_dir / "deploy.sh"), "sha-abcdef123456"], env=env_nomig, capture_output=True, text=True)
        assert r_nomig.returncode == 0, f"Expected success with RUN_AI_MIGRATIONS=false: {r_nomig.stderr}"
        assert not pwn_marker.exists(), ".env was evaluated as Bash!"
        assert "ghp_dummy_token_not_logged" not in (r_nomig.stdout + r_nomig.stderr), "Secret leaked to logs!"
        log_text = docker_log.read_text(encoding="utf-8")
        assert "ai-migrate" not in log_text, f"ai-migrate should be skipped when RUN_AI_MIGRATIONS=false: {log_text}"
        assert "up -d ai-api ai-worker" in log_text

        # 4. Failed migration aborts before `up -d` and propagates exit 17
        docker_log.write_text("", encoding="utf-8")
        env_failmig = base_env.copy()
        env_failmig["RUN_AI_MIGRATIONS"] = "true"
        env_failmig["MOCK_FAIL_MIGRATE"] = "true"
        r_failmig = subprocess.run([bash, to_bash_path(ai_dir / "deploy.sh"), "sha-111111222222"], env=env_failmig, capture_output=True, text=True)
        assert r_failmig.returncode == 17, f"Expected migration exit 17, got {r_failmig.returncode}"
        assert "up -d ai-api ai-worker" not in docker_log.read_text(encoding="utf-8")
        assert "sha-abcdef123456" in (ai_dir / "releases" / "current.env").read_text(encoding="utf-8")

        # 5. Empty Key Vault secret fails and preserves existing .env untouched
        kv_state["secret_value"] = ""
        env_kv_empty = base_env.copy()
        env_kv_empty["AZURE_KEY_VAULT_NAME"] = "kv-hc-dev-12345678"
        env_kv_empty["AZURE_KEY_VAULT_SECRET_NAME"] = "homecare-ai-env"
        env_kv_empty["AZURE_IMDS_ENDPOINT"] = f"http://127.0.0.1:{port}/imds"
        env_kv_empty["AZURE_KEY_VAULT_BASE_URL"] = f"http://127.0.0.1:{port}"
        r_kv_empty = subprocess.run([bash, to_bash_path(ai_dir / "deploy.sh"), "sha-abcdef123456"], env=env_kv_empty, capture_output=True, text=True)
        assert r_kv_empty.returncode != 0, "Expected empty Key Vault secret to fail"
        assert env_file.read_text(encoding="utf-8") == valid_ai_env

        # 6. Valid Key Vault secret atomically replaces .env
        kv_state["secret_value"] = valid_ai_env.replace("LLM_MODEL=gemini-3.1-flash-lite", "LLM_MODEL=gemini-3.1-flash-updated")
        env_kv_ok = env_kv_empty.copy()
        env_kv_ok["RUN_AI_MIGRATIONS"] = "false"
        r_kv_ok = subprocess.run([bash, to_bash_path(ai_dir / "deploy.sh"), "sha-abcdef123456"], env=env_kv_ok, capture_output=True, text=True)
        server.shutdown()
        server.server_close()
        assert r_kv_ok.returncode == 0, f"Expected Key Vault sync success: {r_kv_ok.stderr}"
        assert "gemini-3.1-flash-updated" in env_file.read_text(encoding="utf-8")

        print("PASS: homecare-ai-agent bash functional tests")


def test_dockerfile_keep_alive_exceeds_gateway_pool_idle():
    dockerfile = (AI_AZURE_DIR.parent.parent / "Dockerfile").read_text(encoding="utf-8")
    m = re.search(r'"--timeout-keep-alive"\s*,\s*"(\d+)"', dockerfile)
    assert m is not None, "Dockerfile must set Uvicorn --timeout-keep-alive explicitly"
    assert int(m.group(1)) >= 60, f"Uvicorn keep-alive ({m.group(1)}s) must exceed Gateway idle pool timeout"
    print("PASS: Dockerfile Uvicorn keep-alive timeout test")


if __name__ == "__main__":
    test_remote_exit_parser()
    test_workflow_yaml_and_guards()
    test_dockerfile_keep_alive_exceeds_gateway_pool_idle()
    test_bash_scripts_execution()
    print("\nALL HOMECARE-AI-AGENT DEPLOY SCRIPT & WORKFLOW TESTS PASSED.")
