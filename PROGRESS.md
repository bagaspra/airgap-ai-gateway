# Project Progress Log

- **Last Updated:** 2026-12-17T18:25:00+08:00
- **Current Objective:** Feature list restructured (13 features, Layer 3 against real processes) and feature state machine enforced in code; ready to activate `F01`.

## Current State
- **Last commit:** see `git log -1` (harness restructure commit on top of `dec9029`) | `./init.sh`: passing
- **Active Feature:** None (`WIP=0`, all 13 features in `feature_list.json` are `not_started`)
- **Test Status:** No application tests yet (`VCR = 0/0`); harness gates exercised manually (see evidence)

## In Progress
- Nothing active. Next session starts `F01`.

## What Changed Recently
- **Feature list restructure (ADR-008):** 10 → 13 features. Gateway split into `F03` (auth/proxy/audit) and `F04` (queue/rate limit/telemetry); new `F06` (frozen evaluation bank: calibration vs held-out) and `F08` (prompt builder + chat client + guard). Every cross-process feature now has a Layer 3 against real `llama-server` / `api_tiruan.py`. `F10` must route indicator questions to the calculator. `F11` commits the built UI bundle. Fields `status` and `verification` removed (use `state` and `layers`).
- **Harness gates:** new `scripts/feature_state.py` (schema validation, activate, check-verifiable, mark-passing) used by new `scripts/activate-feature.sh` (`make activate-feature F=<id>`), `scripts/verify-feature.sh`, and `scripts/clean-state-check.sh`. Layer commands use the exported `$PY` and run `ruff check` in Layer 1.
- Earlier: Architecture Blueprint Revisi 2 and UI Design System ("The Audited Ledger Console").

## Verification Evidence
- `python3 scripts/feature_state.py validate` → `OK: 13 features tracked, passing=0, active=[]`
- `bash scripts/verify-feature.sh F01` on a `not_started` feature → refused (`no skipping states`), exit 1
- `bash scripts/activate-feature.sh F02` → refused (`depends on non-passing features: ['F01']`), exit 1
- `activate F01` → OK; then `activate F05` → refused (`WIP=1: F01 is still active`); state restored afterwards
- `verify-feature F01` while active → stops at Layer 1 with repair guidance (no code yet, expected)
- `feature_state.py layers F11` → 4 tab-separated fields per layer (no TSV breakage)
- `./init.sh` → Clean State Check PASSED

## Blockers
- None. Note: `bash` on this machine is WSL; system `python3` there has no pytest/ruff. Create `.venv` in `F01` (gates prefer `.venv/Scripts/python.exe`).

## Next Steps
- **Recommended Next Step:** `make activate-feature F=F01` (or `bash scripts/activate-feature.sh F01`), then implement Workspace Foundation incl. `data/SHA256SUMS` from the original package and ruff config.
- Continue `F02`–`F13` with `WIP=1`; download assets in `F02` while online.
