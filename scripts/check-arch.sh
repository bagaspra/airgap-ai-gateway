#!/usr/bin/env bash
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

"$PY" -c "
import json, pathlib, re, sys

rules_path = pathlib.Path('.harness/arch-rules.json')
if not rules_path.is_file():
    sys.exit('ERROR: .harness/arch-rules.json not found.')

data = json.loads(rules_path.read_text(encoding='utf-8'))
rules = data.get('rules', [])
violations = 0

for rule in rules:
    check = rule['check']
    base = pathlib.Path(check['path'])
    if not base.exists():
        continue
    exts = set(check.get('extensions', []))
    only_files = set(check.get('files', []))
    pattern = re.compile(check['forbidden_regex'], re.MULTILINE)
    candidates = [base] if base.is_file() else base.rglob('*')
    for file_path in candidates:
        if not file_path.is_file():
            continue
        if only_files and file_path.name not in only_files:
            continue
        if exts and file_path.suffix not in exts:
            continue
        if any(part in {'.git', '.venv', 'venv', 'node_modules', 'dist', '__pycache__', 'bin', 'models', 'var'} for part in file_path.parts):
            continue
        content = file_path.read_text(encoding='utf-8', errors='ignore')
        match = pattern.search(content)
        if match:
            violations += 1
            line_no = content[:match.start()].count('\n') + 1
            print(f'[ARCH VIOLATION] {rule[\"id\"]} in {file_path}:{line_no}')
            print(f'  WHAT: {rule[\"what\"]}')
            print(f'  WHY:  {rule[\"why\"]}')
            print(f'  FIX:  {rule[\"fix\"]}\n')

if violations:
    sys.exit(f'Architectural check FAILED with {violations} violation(s).')
print(f'Architectural check PASSED ({len(rules)} rules verified, 0 violations).')
"
