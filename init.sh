#!/bin/bash
set -e

echo "=== Harness Initialization ==="

echo "=== bash scripts/check-arch.sh ==="
bash scripts/check-arch.sh

echo "=== bash scripts/clean-state-check.sh . ==="
bash scripts/clean-state-check.sh .

echo "=== Verification Complete ==="
echo ""
echo "Next steps:"
echo "1. Read PROGRESS.md and feature_list.json to inspect current feature state"
echo "2. Pick ONE unfinished feature (WIP=1) whose dependencies are passing"
echo "3. Check DESIGN.md and PRODUCT.md before touching UI components"
echo "4. Run make verify-feature F=<ID> and make clean-check before claiming done"
