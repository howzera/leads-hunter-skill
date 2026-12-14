#!/usr/bin/env bash
# Universal macOS / Linux installer for Leads Hunter Skill.
# Works from a local git clone or standalone via curl:
#   ./install.sh --detect
#   ./install.sh --target claude,cursor,antigravity,codex
#   ./install.sh --all
#   curl -fsSL https://raw.githubusercontent.com/howzera/leads-hunter-skill/main/install.sh | bash -s -- --detect

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || pwd)"
REPO="${LEADS_HUNTER_REPO:-howzera/leads-hunter-skill}"
REF="${LEADS_HUNTER_REF:-main}"
TMP_DIR=""

cleanup() {
  if [[ -n "${TMP_DIR}" && -d "${TMP_DIR}" ]]; then
    rm -rf "${TMP_DIR}"
  fi
}
trap cleanup EXIT

run_installer() {
  local root="$1"
  shift
  if command -v python3 >/dev/null 2>&1; then
    exec python3 "${root}/install.py" "$@"
  elif command -v node >/dev/null 2>&1; then
    exec node "${root}/scripts/install.mjs" "$@"
  else
    echo "Neither python3 nor node was found; installing directly to ~/.agents/skills/leads-hunter" >&2
    local dest="${HOME}/.agents/skills/leads-hunter"
    rm -rf "${dest}"
    mkdir -p "$(dirname "${dest}")"
    cp -R "${root}/skills/leads-hunter" "${dest}"
    echo "Installed: ${dest}"
  fi
}

if [[ -f "${SCRIPT_DIR}/install.py" && -d "${SCRIPT_DIR}/skills/leads-hunter" ]]; then
  run_installer "${SCRIPT_DIR}" "$@"
fi

if [[ -z "${REPO}" ]]; then
  echo "Error: run from a cloned leads-hunter-skill repo or set LEADS_HUNTER_REPO='owner/leads-hunter-skill'." >&2
  exit 2
fi

TMP_DIR="$(mktemp -d)"
ARCHIVE_URL="https://github.com/${REPO}/archive/refs/heads/${REF}.tar.gz"
echo "Downloading ${ARCHIVE_URL}..."
curl -fsSL "${ARCHIVE_URL}" -o "${TMP_DIR}/repo.tar.gz"
tar -xzf "${TMP_DIR}/repo.tar.gz" -C "${TMP_DIR}"
EXTRACTED="$(find "${TMP_DIR}" -mindepth 1 -maxdepth 1 -type d | head -n 1)"

if [[ -z "${EXTRACTED}" || ! -d "${EXTRACTED}/skills/leads-hunter" ]]; then
  echo "Error: downloaded archive does not contain skills/leads-hunter." >&2
  exit 1
fi

run_installer "${EXTRACTED}" "$@"
