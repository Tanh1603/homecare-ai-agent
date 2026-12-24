#!/usr/bin/env bash
set -euo pipefail

# Independent deployment script for homecare-ai-agent on Azure VM (/opt/homecare/ai-agent).
# Never prints secrets and never runs `docker compose down -v`.

DEPLOY_DIR="${HOMECARE_AI_DIR:-/opt/homecare/ai-agent}"
ENV_FILE="${HOMECARE_AI_ENV_FILE:-${DEPLOY_DIR}/.env}"
RELEASE_DIR="${DEPLOY_DIR}/releases"
COMPOSE_FILE="${DEPLOY_DIR}/compose.azure.yml"
RUN_AI_MIGRATIONS="${RUN_AI_MIGRATIONS:-true}"

NEW_AI_TAG="${1:-}"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[ERROR] Missing env file: ${ENV_FILE}" >&2
  exit 1
fi
if [[ ! -f "${COMPOSE_FILE}" ]]; then
  echo "[ERROR] Missing compose file: ${COMPOSE_FILE}" >&2
  exit 1
fi

chmod 600 "${ENV_FILE}"
mkdir -p "${RELEASE_DIR}"

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

AI_IMAGE_TAG="${NEW_AI_TAG:-${AI_IMAGE_TAG:-}}"
if [[ -z "${AI_IMAGE_TAG}" || "${AI_IMAGE_TAG}" == "latest" ]]; then
  echo "[ERROR] AI_IMAGE_TAG must be a pinned commit SHA/version (never 'latest')." >&2
  exit 1
fi
export AI_IMAGE_TAG

if [[ -f "${RELEASE_DIR}/current.env" ]]; then
  cp "${RELEASE_DIR}/current.env" "${RELEASE_DIR}/previous.env"
fi

# Ensure shared external Docker network exists
docker network inspect homecare-network >/dev/null 2>&1 || docker network create homecare-network

if [[ -n "${GHCR_READ_TOKEN:-}" && -n "${GHCR_USERNAME:-}" ]]; then
  echo "[INFO] Logging into ghcr.io as ${GHCR_USERNAME}..."
  printf '%s' "${GHCR_READ_TOKEN}" | docker login ghcr.io -u "${GHCR_USERNAME}" --password-stdin >/dev/null
fi

echo "[INFO] Validating homecare-ai-agent Docker Compose config..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" config -q

echo "[INFO] Pulling AI image (tag=${AI_IMAGE_TAG})..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" pull

if [[ "${RUN_AI_MIGRATIONS}" == "true" ]]; then
  echo "[INFO] Running one-shot Alembic migration container (ai-migrate)..."
  docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" --profile migrate run --rm ai-migrate
fi

echo "[INFO] Starting ai-api and ai-worker..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" up -d ai-api ai-worker

cat > "${RELEASE_DIR}/current.env" <<EOF
AI_IMAGE_TAG=${AI_IMAGE_TAG}
DEPLOYED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)
EOF
chmod 600 "${RELEASE_DIR}/current.env"

echo "[INFO] Running homecare-ai-agent healthcheck..."
bash "${DEPLOY_DIR}/healthcheck.sh"

echo "[OK] homecare-ai-agent deployment succeeded (tag=${AI_IMAGE_TAG})."
