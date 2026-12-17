#!/usr/bin/env bash
# Multi-layer feature verification gate (L08/L09)
# Usage: bash scripts/verify-feature.sh F01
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

run_layer() {
  local idx="$1"
  local label="$2"
  local cmd="$3"
  local repair="$4"
  echo "── Running [$idx] $label"
  echo "   Command: $cmd"
  if bash -c "$cmd"; then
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

LAYERS_TSV="$("$PY" -c "
import json, sys
fid = sys.argv[1]
data = json.loads(open('feature_list.json', encoding='utf-8').read())
feat = next((f for f in data.get('features', []) if f['id'] == fid), None)
if not feat:
    sys.exit(f'Feature {fid} not found in feature_list.json')
for idx, layer in enumerate(feat.get('layers', []), start=1):
    print(f\"{idx}\t{layer['label']}\t{layer['cmd']}\t{layer['repair']}\")
" "$FEATURE_ID")"

while IFS=$'\t' read -r idx label cmd repair; do
  [[ -z "$idx" ]] && continue
  run_layer "$idx" "$label" "$cmd" "$repair"
done <<< "$LAYERS_TSV"

COMMIT_HASH="$(git rev-parse --short HEAD 2>/dev/null || echo 'uncommitted')"
TIMESTAMP="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"

"$PY" -c "
import json, pathlib, sys
fid, commit_hash, ts = sys.argv[1], sys.argv[2], sys.argv[3]
p = pathlib.Path('feature_list.json')
data = json.loads(p.read_text(encoding='utf-8'))
for f in data.get('features', []):
    if f['id'] == fid:
        f['state'] = 'passing'
        f['status'] = 'done'
        f['evidence'] = f'All layers passed at {ts} (commit {commit_hash})'
p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
print(f'[VERIFIED] {fid} transitioned to state=passing ({commit_hash} @ {ts})')
" "$FEATURE_ID" "$COMMIT_HASH" "$TIMESTAMP"

bash scripts/session-trace.sh "verify_pass" "$FEATURE_ID" || true
