#!/usr/bin/env bash
set -euo pipefail

# Roll back homecare-ai-agent image tag to the previous release manifest.
# IMPORTANT: Never auto-downgrades Neon PostgreSQL Alembic schemas.

DEPLOY_DIR="${HOMECARE_AI_DIR:-/opt/homecare/ai-agent}"
ENV_FILE="${HOMECARE_AI_ENV_FILE:-${DEPLOY_DIR}/.env}"
RELEASE_DIR="${DEPLOY_DIR}/releases"
PREV_MANIFEST="${RELEASE_DIR}/previous.env"
CONFIRM_SCHEMA_COMPAT="${CONFIRM_SCHEMA_COMPAT:-false}"

read_env_value() {
  local file="$1"
  local key="$2"
  local line raw_val result=""
  while IFS= read -r line || [[ -n "${line}" ]]; do
    line="${line%$'\r'}"
    [[ -z "${line}" || "${line}" =~ ^[[:space:]]*# ]] && continue
    if [[ "${line}" == "${key}="* ]]; then
      raw_val="${line#*=}"
      if [[ "${raw_val}" == \"*\" && "${raw_val}" == *\" && ${#raw_val} -ge 2 ]]; then
        raw_val="${raw_val:1:${#raw_val}-2}"
      elif [[ "${raw_val}" == \'*\' && "${raw_val}" == *\' && ${#raw_val} -ge 2 ]]; then
        raw_val="${raw_val:1:${#raw_val}-2}"
      fi
      result="${raw_val}"
    fi
  done < "${file}"
  printf '%s' "${result}"
}

if [[ ! -f "${PREV_MANIFEST}" ]]; then
  echo "[ERROR] No previous release manifest found at ${PREV_MANIFEST}. Cannot rollback." >&2
  exit 1
fi

if [[ "${CONFIRM_SCHEMA_COMPAT}" != "true" ]]; then
  echo "[ERROR] Refusing automatic rollback without schema compatibility confirmation." >&2
  echo "        Verify Alembic schema in Neon is backward-compatible, then re-run with CONFIRM_SCHEMA_COMPAT=true." >&2
  exit 2
fi

AI_IMAGE_TAG="$(read_env_value "${PREV_MANIFEST}" "AI_IMAGE_TAG")"

if [[ -z "${AI_IMAGE_TAG}" ]]; then
  echo "[ERROR] Previous manifest ${PREV_MANIFEST} is missing AI_IMAGE_TAG." >&2
  exit 1
fi

echo "[WARN] Rolling back homecare-ai-agent image ONLY (Alembic schema NOT downgraded): AI_IMAGE_TAG=${AI_IMAGE_TAG}"
RUN_AI_MIGRATIONS=false HOMECARE_AI_DIR="${DEPLOY_DIR}" HOMECARE_AI_ENV_FILE="${ENV_FILE}" \
  bash "${DEPLOY_DIR}/deploy.sh" "${AI_IMAGE_TAG}"
