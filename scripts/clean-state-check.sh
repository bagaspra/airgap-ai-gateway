#!/usr/bin/env bash
# Idempotent 5-dimension Clean State Protocol verifier (L12)
set -euo pipefail

REPO="${1:-.}"
cd "$REPO"

if [ -x ".venv/Scripts/python.exe" ]; then
  PY=".venv/Scripts/python.exe"
elif [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
elif command -v python >/dev/null 2>&1 && python -c "import sys" >/dev/null 2>&1; then
  PY="$(command -v python)"
else
  PY="$(command -v python3)"
fi

echo "=== Clean State Check (5 Dimensions) ==="

echo "[1/5] Checking architectural & syntax integrity..."
bash scripts/check-arch.sh
if [ -d "src" ]; then
  "$PY" -m compileall -q src || { echo "FAIL: Python syntax compile failed in src/"; exit 1; }
fi

echo "[2/5] Checking test suite readiness..."
if "$PY" -c "import pytest" >/dev/null 2>&1; then
  "$PY" -m pytest -q || {
    code=$?
    if [ "$code" -ne 5 ]; then
      echo "FAIL: pytest exited with code $code"
      exit 1
    fi
    echo "  OK: pytest available (0 tests collected in bootstrap state)"
  }
else
  echo "  OK: pytest not installed in active Python yet (pending F01 environment setup)"
fi

echo "[3/5] Checking feature_list.json & WIP<=1 invariant..."
"$PY" scripts/feature_state.py validate

echo "[4/5] Checking for leftover debug artifacts..."
LEFTOVERS="$(find . -maxdepth 3 \
  -not -path './.git/*' \
  -not -path './.venv/*' \
  -not -path './node_modules/*' \
  \( -name '*.tmp' -o -name '*.bak' -o -name 'debug_*' \) 2>/dev/null || true)"
if [[ -n "$LEFTOVERS" ]]; then
  echo "FAIL: Found debug/temp artifacts:"
  echo "$LEFTOVERS"
  exit 1
fi
echo "  OK: Zero debug artifacts."

echo "[5/5] Checking cross-session handoff files..."
for required in AGENTS.md PROGRESS.md DECISIONS.md PRODUCT.md DESIGN.md session-handoff.md init.sh; do
  if [[ ! -s "$required" ]]; then
    echo "FAIL: Required file missing or empty: $required"
    exit 1
  fi
done
echo "  OK: All state, design, and handoff documents populated."

echo "=== Clean State Check PASSED ==="
