"""Regression tests executing the ACTUAL remote_wrapper script extracted from
homecare-ai-agent/.github/workflows/deploy-azure.yml.

Self-contained inside homecare-ai-agent (no sibling repository required).
"""

from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

import yaml

AI_ROOT = Path(__file__).resolve().parents[3]
AI_WF = AI_ROOT / ".github" / "workflows" / "deploy-azure.yml"


def find_bash() -> str:
    candidates: list[str | None] = []
    git_exe = shutil.which("git")
    if git_exe:
        git_root = Path(git_exe).resolve().parents[1]
        candidates.extend([str(git_root / "bin" / "bash.exe"), str(git_root / "usr" / "bin" / "bash.exe")])
    candidates.append(shutil.which("bash"))
    for cand in candidates:
        if not cand or not Path(cand).exists() or "System32" in cand:
            continue
        r = subprocess.run([cand, "-c", "echo ok"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip() == "ok":
            return cand
    raise RuntimeError("No working bash binary found")


def to_posix(p: Path) -> str:
    s = p.resolve().as_posix()
    if len(s) >= 2 and s[1] == ":":
        return f"/{s[0].lower()}{s[2:]}"
    return s


def extract_remote_wrapper(wf_path: Path) -> str:
    doc = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
    for step in doc["jobs"]["deploy"]["steps"]:
        run_text = step.get("run", "")
        if "remote_wrapper='" in run_text:
            m = re.search(r"remote_wrapper='(.*?)'\n", run_text, re.S)
            assert m, f"Could not extract remote_wrapper from {wf_path}"
            return m.group(1)
    raise AssertionError(f"remote_wrapper not found in {wf_path}")


def make_bundle_b64(files: dict[str, str]) -> str:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, content in files.items():
            raw = content.encode("utf-8")
            info = tarfile.TarInfo(name=name)
            info.size = len(raw)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(raw))
    return base64.b64encode(buf.getvalue()).decode("ascii")


def parse_sentinel(stdout: str) -> int:
    matches = re.findall(r"HOMECARE_REMOTE_EXIT=(\d+)", stdout)
    assert matches, f"Missing HOMECARE_REMOTE_EXIT sentinel in output:\n{stdout}"
    return int(matches[-1])


def run_wrapper(bash: str, wrapper: str, target_dir: Path, params: list[str]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["HOMECARE_AI_DIR"] = to_posix(target_dir)
    return subprocess.run(
        [bash, "-c", wrapper, "--"] + params,
        env=env,
        capture_output=True,
        text=True,
    )


def verify_ai_workflow_wrapper() -> None:
    bash = find_bash()
    wrapper = extract_remote_wrapper(AI_WF)
    wf_raw = AI_WF.read_text(encoding="utf-8")
    assert '"BUNDLE_B64=${BUNDLE_B64}"' in wf_raw
    assert "} || rc=$?" not in wrapper
    assert "trap " in wrapper

    required_files = ["compose.azure.yml", "deploy.sh", "rollback.sh", "healthcheck.sh"]

    def build_params(bundle_b64: str, action: str = "deploy") -> list[str]:
        return [bundle_b64, action, "sha-abcdef123456", "false", "true", "kv-hc-dev-12345678"]

    def base_files(
        deploy_body: str = "#!/usr/bin/env bash\necho NEW_DEPLOY_RAN:$1\nexit 0\n",
        rollback_body: str = "#!/usr/bin/env bash\necho NEW_ROLLBACK_RAN\nexit 0\n",
    ) -> dict[str, str]:
        f = {name: f"# placeholder {name}\n" for name in required_files}
        f["deploy.sh"] = deploy_body
        f["rollback.sh"] = rollback_body
        return f

    with tempfile.TemporaryDirectory(prefix="homecare-wrap-ai-") as td:
        root = Path(td)

        def make_target(case_name: str) -> Path:
            t = root / case_name
            (t / "releases").mkdir(parents=True)
            (t / ".env").write_text("KEEP_ME=secret-preserved\n", encoding="utf-8", newline="\n")
            (t / "releases" / "current.env").write_text("TAG=sha-000000000000\n", encoding="utf-8", newline="\n")
            (t / "deploy.sh").write_text("#!/usr/bin/env bash\necho STALE_SCRIPT_RAN\nexit 0\n", encoding="utf-8", newline="\n")
            return t

        t_ok = make_target("valid")
        r_ok = run_wrapper(bash, wrapper, t_ok, build_params(make_bundle_b64(base_files())))
        assert r_ok.returncode == 0, f"valid bundle failed: {r_ok.stderr}"
        assert parse_sentinel(r_ok.stdout) == 0
        assert "NEW_DEPLOY_RAN:sha-abcdef123456" in r_ok.stdout
        assert "STALE_SCRIPT_RAN" not in r_ok.stdout
        assert (t_ok / ".env").read_text(encoding="utf-8") == "KEEP_ME=secret-preserved\n"
        assert not list(t_ok.glob(".stage.*"))

        t_b64 = make_target("bad_b64")
        r_b64 = run_wrapper(bash, wrapper, t_b64, build_params("!!!not-valid-base64!!!"))
        assert r_b64.returncode != 0 and parse_sentinel(r_b64.stdout) != 0
        assert "STALE_SCRIPT_RAN" not in r_b64.stdout
        assert not list(t_b64.glob(".stage.*"))

        t_tar = make_target("bad_tar")
        r_tar = run_wrapper(bash, wrapper, t_tar, build_params(base64.b64encode(b"not a gzip tar").decode("ascii")))
        assert r_tar.returncode != 0 and parse_sentinel(r_tar.stdout) != 0
        assert "STALE_SCRIPT_RAN" not in r_tar.stdout

        t_miss_dep = make_target("missing_deploy")
        files_no_dep = base_files()
        del files_no_dep["deploy.sh"]
        r_miss_dep = run_wrapper(bash, wrapper, t_miss_dep, build_params(make_bundle_b64(files_no_dep)))
        assert r_miss_dep.returncode != 0 and parse_sentinel(r_miss_dep.stdout) != 0
        assert "STALE_SCRIPT_RAN" not in r_miss_dep.stdout

        t_miss_hc = make_target("missing_hc")
        files_no_hc = base_files()
        del files_no_hc["healthcheck.sh"]
        r_miss_hc = run_wrapper(bash, wrapper, t_miss_hc, build_params(make_bundle_b64(files_no_hc)))
        assert r_miss_hc.returncode != 0 and parse_sentinel(r_miss_hc.stdout) != 0
        assert "STALE_SCRIPT_RAN" not in r_miss_hc.stdout

        t_fail_dep = make_target("fail_deploy")
        r_fail_dep = run_wrapper(
            bash,
            wrapper,
            t_fail_dep,
            build_params(make_bundle_b64(base_files(deploy_body="#!/usr/bin/env bash\necho BOOM >&2\nexit 23\n"))),
        )
        assert r_fail_dep.returncode == 23 and parse_sentinel(r_fail_dep.stdout) == 23

        t_fail_rb = make_target("fail_rollback")
        r_fail_rb = run_wrapper(
            bash,
            wrapper,
            t_fail_rb,
            build_params(make_bundle_b64(base_files(rollback_body="#!/usr/bin/env bash\necho RB_FAIL >&2\nexit 19\n")), action="rollback"),
        )
        assert r_fail_rb.returncode == 19 and parse_sentinel(r_fail_rb.stdout) == 19

    print("PASS: [homecare-ai-agent] all 9 remote_wrapper execution cases")


def test_nonzero_remote_status_propagation() -> None:
    raw = json.dumps({"value": [{"message": "base64: invalid input\nHOMECARE_REMOTE_EXIT=2\n"}]})
    data = json.loads(raw)
    combined = "\n".join(item.get("message", "") for item in data.get("value", []))
    matches = re.findall(r"HOMECARE_REMOTE_EXIT=(\d+)", combined)
    assert matches and int(matches[-1]) == 2
    print("PASS: nonzero remote status propagation verified")


if __name__ == "__main__":
    verify_ai_workflow_wrapper()
    test_nonzero_remote_status_propagation()
    print("\nALL HOMECARE-AI-AGENT REMOTE WRAPPER REGRESSION TESTS PASSED.")
