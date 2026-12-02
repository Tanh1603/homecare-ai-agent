# F01 validation quickstart

Planned commands for authorized implementation and acceptance from the AI repository root. Run in order and stop on the first nonzero exit. CI uses the same sequence in a fail-fast shell. Local PowerShell users must check `$LASTEXITCODE` before continuing when executing individual commands.

## Locked setup and checks

Use Python 3.12.16, uv 0.13.8, Node and npm. CI uses `ubuntu-24.04`, GitHub checkout, setup-python with `python-version: '3.12.16'` and setup-uv with `version: '0.13.8'`. Keep the Pyright launcher at its locked default engine version and system Node settings. Its first invocation may fetch the versioned engine from npm. Availability of locked dependencies and the versioned engine is a setup prerequisite.

```text
uv --version
node --version
npm --version
uv --no-python-downloads python find --system 3.12.16
uv lock --check --python 3.12.16 --no-python-downloads
uv sync --locked --python 3.12.16 --no-python-downloads
uv run --no-sync python -c "import sys; print(sys.version); raise SystemExit(sys.version_info[:3] != (3, 12, 16))"
uv run --no-sync ruff check src tests
uv run --no-sync ruff format --check src tests
uv run --no-sync pyright src tests
uv run --no-sync pytest -q
git diff --exit-code HEAD -- uv.lock
```

The lock diff is for a clean revision with an already tracked lockfile. During initial implementation use a before/after lock hash around the same checks. Record version, exit codes, and unchanged lock hash. For Pyright, configure the project environment and include both source and tests. Capture the Pyright version in acceptance evidence.

## Meaningful RED and GREEN

With the locked environment and an importable app that has no health route, run `uv run --no-sync pytest -q tests/test_health.py::test_health_liveness`. RED is one collected test reaching the HTTP assertion and exposing 404 versus expected 200. An import, package or collection error is setup failure. Add the route only after recording RED. Rerun exactly the same test with no changes to its assertions and capture GREEN.

## Owned-process startup and shutdown

In a dedicated terminal start one foreground server and keep its console visible:

```text
uv run --no-sync uvicorn homecare_ai.main:app --host 127.0.0.1 --port 0
```

Use the positive port shown on the serving line from this launch and the server PID shown in the same console. A startup error or missing serving line fails the smoke. Leave the process alive. In another terminal run the following with that port substituted for PORT.

```text
uv run --no-sync python -c "import json, sys, urllib.request; r=urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:'+sys.argv[1]+'/health', timeout=5); body=json.load(r); print(r.status, body); raise SystemExit(r.status != 200 or body != {'status':'ok'})" PORT
```

Capture the produced port/PID and response together. Stop the same foreground server with Ctrl+C and capture its shutdown and exit. Repeat the request and require a connection failure. The OS assigns the port, so a service already listening on a fixed port cannot supply the accepted response. Run without HomeCare or model settings.

## Negative and remote evidence

Use a disposable copy of the project. For runtime mismatch, run `uv --no-python-downloads python find --system 3.12.16` in an environment exposing only an incompatible installed interpreter and no managed 3.12.16. Require a nonzero result and stop before sync. For a stale lock, change a project dependency requirement in that copy, leave the lock fixed and run `uv lock --check --python 3.12.16 --no-python-downloads`. Require the stale-lock diagnostic, nonzero exit, no sync, and unchanged lock hash and environment inventory. In a fresh copy without a local environment, also run `uv sync --locked --python 3.12.16 --no-python-downloads` against the stale metadata and require a nonzero result and unchanged lock. A failed sync may leave an empty environment directory, which is not evidence of a successful environment update.

Use an authorized clean checkout of the intended revision for acceptance. Capture the GitHub Actions run URL/ID, exact head SHA, runner image and provisioning/check logs. A workflow file or an unrelated green revision does not satisfy CI acceptance.
