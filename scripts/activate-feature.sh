#!/usr/bin/env bash
# Activate exactly one feature (not_started -> active), enforcing WIP=1 and passing dependencies.
# Usage: bash scripts/activate-feature.sh F01
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

FEATURE_ID="${1:-}"
if [[ -z "$FEATURE_ID" ]]; then
  echo "Usage: bash scripts/activate-feature.sh <FEATURE_ID>"
  exit 1
fi

if [ -x "$ROOT_DIR/.venv/Scripts/python.exe" ]; then
  PY="$ROOT_DIR/.venv/Scripts/python.exe"
elif [ -x "$ROOT_DIR/.venv/bin/python" ]; then
  PY="$ROOT_DIR/.venv/bin/python"
elif command -v python >/dev/null 2>&1 && python -c "import sys" >/dev/null 2>&1; then
  PY="$(command -v python)"
else
  PY="$(command -v python3)"
fi

"$PY" scripts/feature_state.py activate "$FEATURE_ID"
bash scripts/session-trace.sh "feature_activate" "$FEATURE_ID" || true
