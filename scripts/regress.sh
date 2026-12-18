#!/usr/bin/env bash
# Non-mutating regression runner across all 'passing' features in feature_list.json.
# Re-executes every layer of every passing feature at current HEAD without altering state/evidence.
# Usage: bash scripts/regress.sh [F01 F03 ...]
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ -x "$ROOT_DIR/.venv/Scripts/python.exe" ]; then
  PY="$ROOT_DIR/.venv/Scripts/python.exe"
elif [ -x "$ROOT_DIR/.venv/bin/python" ]; then
  PY="$ROOT_DIR/.venv/bin/python"
elif command -v python >/dev/null 2>&1 && python -c "import sys" >/dev/null 2>&1; then
  PY="$(command -v python)"
else
  PY="$(command -v python3)"
fi
export PY

if [[ -z "${IMPECCABLE_BIN:-}" ]] && ! command -v impeccable >/dev/null 2>&1; then
  for candidate in "$HOME"/.impeccable/bin/*/impeccable.exe "$HOME"/.impeccable/bin/*/impeccable; do
    if [[ -x "$candidate" ]]; then
      IMPECCABLE_BIN="$candidate"
      export IMPECCABLE_BIN
      break
    fi
  done
fi

"$PY" scripts/feature_state.py validate

if [[ $# -gt 0 ]]; then
  FEATURES=("$@")
else
  mapfile -t FEATURES < <("$PY" -c "import json; f=json.load(open('feature_list.json',encoding='utf-8'))['features']; print('\n'.join(x['id'] for x in f if x['state']=='passing'))" | tr -d '\r')
fi

HEAD_SHORT="$(git rev-parse --short HEAD 2>/dev/null || echo 'none')"
echo "=== Harness Regression Sweep at HEAD ($HEAD_SHORT): ${#FEATURES[@]} passing features ==="

PASSED_COUNT=0
for fid in "${FEATURES[@]}"; do
  [[ -z "$fid" ]] && continue
  echo ""
  echo ">>> [$fid] Re-verifying layers..."
  LAYERS_TSV="$("$PY" scripts/feature_state.py layers "$fid" | tr -d '\r')"
  while IFS=$'\t' read -r idx label cmd repair; do
    [[ -z "$idx" ]] && continue
    echo "  -- [$fid/$idx] $label"
    if bash -c "$cmd" </dev/null; then
      echo "     [PASS] $label"
    else
      echo "     [FAIL] $fid ($label) regressed at HEAD $HEAD_SHORT!"
      echo "     Repair hint: $repair"
      bash scripts/session-trace.sh "regress_fail" "$fid:$label@$HEAD_SHORT" || true
      exit 1
    fi
  done <<< "$LAYERS_TSV"
  PASSED_COUNT=$((PASSED_COUNT + 1))
done

bash scripts/session-trace.sh "regress_pass" "${PASSED_COUNT}_features@$HEAD_SHORT" || true
echo ""
echo "=== Regression Sweep PASSED: ${PASSED_COUNT}/${#FEATURES[@]} features verified at HEAD ($HEAD_SHORT) ==="
