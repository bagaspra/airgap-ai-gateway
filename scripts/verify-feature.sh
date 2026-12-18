#!/usr/bin/env bash
# Multi-layer feature verification gate (L08/L09)
# Usage: bash scripts/verify-feature.sh F01
# Rules (see AGENTS.md): the feature must be 'active', its dependencies 'passing',
# and every layer must pass in order before it transitions to 'passing'.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

FEATURE_ID="${1:-}"
if [[ -z "$FEATURE_ID" ]]; then
  echo "Usage: bash scripts/verify-feature.sh <FEATURE_ID>"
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
# Layer commands in feature_list.json reference $PY so they use the project interpreter.
export PY

# Auto-discover cached impeccable engine binary on Windows/POSIX if IMPECCABLE_BIN is unset.
if [[ -z "${IMPECCABLE_BIN:-}" ]] && ! command -v impeccable >/dev/null 2>&1; then
  for candidate in "$HOME"/.impeccable/bin/*/impeccable.exe "$HOME"/.impeccable/bin/*/impeccable; do
    if [[ -x "$candidate" ]]; then
      IMPECCABLE_BIN="$candidate"
      export IMPECCABLE_BIN
      break
    fi
  done
fi

"$PY" scripts/feature_state.py check-verifiable "$FEATURE_ID"

run_layer() {
  local idx="$1"
  local label="$2"
  local cmd="$3"
  local repair="$4"
  echo "-- Running [$idx] $label"
  echo "   Command: $cmd"
  if bash -c "$cmd" </dev/null; then
    echo "   [PASS] $label"
  else
    echo ""
    echo "   [FAIL] $label failed!"
    echo "   How to fix (repair): $repair"
    echo "   Do not proceed to next layer until this layer passes."
    bash scripts/session-trace.sh "verify_fail" "$FEATURE_ID:$label" || true
    exit 1
  fi
}

LAYERS_TSV="$("$PY" scripts/feature_state.py layers "$FEATURE_ID" | tr -d '\r')"

while IFS=$'\t' read -r idx label cmd repair; do
  [[ -z "$idx" ]] && continue
  run_layer "$idx" "$label" "$cmd" "$repair"
done <<< "$LAYERS_TSV"

COMMIT_HASH="$(git rev-parse --short HEAD 2>/dev/null || echo 'none')"
TIMESTAMP="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
# Evidence is recorded before the feature commit exists, so state honestly what was tested.
if git diff --quiet HEAD -- . ':!feature_list.json' 2>/dev/null && [[ -z "$(git ls-files --others --exclude-standard)" ]]; then
  TREE="clean tree at $COMMIT_HASH"
else
  TREE="working tree on top of $COMMIT_HASH (uncommitted feature changes)"
fi

"$PY" scripts/feature_state.py mark-passing "$FEATURE_ID" "All layers passed at $TIMESTAMP on $TREE"

bash scripts/session-trace.sh "verify_pass" "$FEATURE_ID" || true
