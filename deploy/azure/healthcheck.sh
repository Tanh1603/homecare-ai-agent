#!/usr/bin/env bash
set -euo pipefail

# Read-only health check for homecare-ai-agent containers (ai-api, ai-worker).
# Independent of homecare-api: logs a non-blocking warning if API Gateway is temporarily unreachable.
# Never sources application .env as Bash.

DEPLOY_DIR="${HOMECARE_AI_DIR:-/opt/homecare/ai-agent}"
ENV_FILE="${HOMECARE_AI_ENV_FILE:-${DEPLOY_DIR}/.env}"
COMPOSE_FILE="${DEPLOY_DIR}/compose.azure.yml"
WAIT_SECONDS="${HEALTHCHECK_WAIT_SECONDS:-90}"

CONTAINERS=(
  homecare-ai-api
  homecare-ai-worker
)

deadline=$((SECONDS + WAIT_SECONDS))
while true; do
  unhealthy=()
  for c in "${CONTAINERS[@]}"; do
    status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "${c}" 2>/dev/null || echo "missing")"
    if [[ "${status}" != "healthy" && "${status}" != "running" ]]; then
      unhealthy+=("${c}:${status}")
    fi
  done

  if [[ ${#unhealthy[@]} -eq 0 ]]; then
    echo "[OK] All ${#CONTAINERS[@]} homecare-ai-agent containers are healthy."
    break
  fi

  if (( SECONDS >= deadline )); then
    echo "[ERROR] Healthcheck timed out after ${WAIT_SECONDS}s. Unhealthy: ${unhealthy[*]}" >&2
    docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" ps >&2 || true
    exit 1
  fi
  sleep 5
done

docker exec homecare-ai-api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=5)" >/dev/null
echo "[OK] AI API /ready is UP."

docker exec homecare-ai-worker python -c "open('/proc/1/cmdline').read().index('homecare_ai.worker')" >/dev/null
echo "[OK] AI Worker process is running."

# Non-blocking cross-stack reachability probe over shared `homecare-network`
if docker exec homecare-ai-api python -c "import urllib.request; urllib.request.urlopen('http://gateway:8080/actuator/health', timeout=3)" >/dev/null 2>&1; then
  echo "[OK] Shared network reachability to API Gateway (http://gateway:8080) verified."
else
  echo "[WARN] API Gateway (http://gateway:8080) is not currently reachable on homecare-network (AI stack remains healthy independently)."
fi
