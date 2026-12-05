# HomeCare AI

HomeCare AI is being expanded from request intake to the full customer service lifecycle. The [approved scope audit](docs/discovery/lifecycle-scope-change-2026-12-05.md) maps existing Java and Manual operations; [F02](specs/002-isolated-homecare-research/spec.md) now requires a complete isolated Manual journey before acceptance. F01 foundation remains historical accepted work. Research writes remain gated.

This service exposes a process liveness endpoint. Its health response makes no claim about HomeCare, model or storage availability.

## Start from a clean checkout

Install CPython 3.12.16 and uv 0.13.8. Node and npm are required for Pyright. The first Pyright run may fetch its pinned checker engine from npm. No service credentials are needed.

Run the commands below from the repository root, in order. Stop if a command exits nonzero. In PowerShell, use `npm.cmd --version` if execution policy blocks `npm`.

The development launcher sets the Python bytecode cache prefix from `.env`. For commands you run directly, set the prefix once in each terminal to keep bytecode in `.cache/pycache/`. CI sets the same prefix.

```powershell
$env:PYTHONPYCACHEPREFIX = Join-Path $PWD.Path '.cache/pycache'
```



```bash
export PYTHONPYCACHEPREFIX="$PWD/.cache/pycache"
```



```text
uv --version
node --version
npm --version
uv --no-python-downloads python find --system 3.12.16
uv lock --check --python 3.12.16 --no-python-downloads
uv sync --locked --python 3.12.16 --no-python-downloads
uv run --no-sync python -c "import sys; print(sys.version); raise SystemExit(sys.version_info[:3] != (3, 12, 16))"
```

## Start and check the service

After the locked setup above, run the following in Git Bash on Windows or Bash on macOS/Linux. Create `.env` from the example on first setup. Git ignores your local `.env`.

```bash
cp -n .env.example .env
bash dev.sh
```

The default address is `http://127.0.0.1:8000`. Edit `UVICORN_HOST` or `UVICORN_PORT` in `.env` to change it, then restart the server. Check liveness from a second terminal:

```text
curl --noproxy "*" --max-time 5 --fail --include http://127.0.0.1:8000/health
```

On PowerShell, the same setup and launch can be run directly with uv:

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
uv run --no-sync --no-python-downloads --env-file .env uvicorn homecare_ai.main:app
```

Expect HTTP 200 and `{"status":"ok"}`. Stop the server with Ctrl+C.

### Dynamic-port startup check

For an owned-process smoke check, let the OS select a free port instead:

```text
uv run --no-sync uvicorn homecare_ai.main:app --host 127.0.0.1 --port 0
```

Keep this terminal open. Use the port on the serving line from this launch. Replace `PORT` in the following command and run it in another terminal. On Windows, use `curl.exe`.

```text
curl --noproxy "*" --max-time 5 --fail --include http://127.0.0.1:PORT/health
```

Expect HTTP 200 and `{"status":"ok"}`. Stop the foreground server with Ctrl+C. Repeating the request should then fail to connect.

## Run the checks

```text
uv run --no-sync ruff check src tests
uv run --no-sync ruff format --check src tests
uv run --no-sync pyright src tests
uv run --no-sync pytest -q
git diff --exit-code HEAD -- uv.lock
```
