#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ! -f .env ]]; then
  echo 'Missing .env. Copy .env.example to .env and try again.' >&2
  exit 1
fi

exec uv run --no-sync --no-python-downloads --env-file .env uvicorn homecare_ai.main:app --timeout-keep-alive 65
