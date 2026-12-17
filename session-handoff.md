# Session Handoff

- **Last Updated:** 2026-12-17T18:25:00+08:00
- **Current Objective:** Feature list review applied — 13 features with real-process Layer 3 gates, and the feature state machine enforced by `scripts/feature_state.py`.

## Completed This Session
- Restructured `feature_list.json` from 10 to 13 features (ADR-008 in `DECISIONS.md`):
  - `F03` Gateway Core / `F04` Gateway Operations (split).
  - `F06` Evaluation Question Bank (calibration vs held-out, frozen before tuning).
  - `F08` Grounded Answer Pipeline (prompt builder, chat client, guard) — previously unowned.
  - `F09` outbox: deterministic fake-server tests in Layer 2, real `api_tiruan.py` + restart reconciliation in Layer 3.
  - `F10` indicator questions answered from calculator output, never the LLM.
  - `F11` committed UI bundle + impeccable detect in Layer 1 (`IMPECCABLE_BIN`).
  - `F12` evaluation uses only the held-out set and records provenance.
- Added `scripts/feature_state.py` and `scripts/activate-feature.sh`; rewrote `scripts/verify-feature.sh` (requires `active`, validates schema/WIP/dependencies, exports `$PY`, honest evidence about clean vs uncommitted tree); `clean-state-check.sh` step 3 now uses the shared validator; `make activate-feature F=<id>` added.
- Updated `AGENTS.md` (activation/verification commands), `docs/quality-document.md`, `templates/*`, `PROGRESS.md`.

## Files Modified
- `feature_list.json`, `AGENTS.md`, `Makefile`, `DECISIONS.md`, `PROGRESS.md`, `session-handoff.md`
- `scripts/verify-feature.sh`, `scripts/clean-state-check.sh`, `scripts/feature_state.py` (new), `scripts/activate-feature.sh` (new)
- `docs/quality-document.md`, `templates/clean-state-checklist.md`, `templates/sprint-contract.md`

## Verification Evidence
- Gate behaviour exercised manually (refuse not_started verify, refuse unmet dependencies, refuse second active feature, Layer 1 failure shows repair); `feature_list.json` restored to all `not_started` afterwards. `./init.sh` passes.

## Blockers
- None. `bash` resolves to WSL; its `python3` lacks pytest/ruff, so create `.venv` during `F01`.

## Next Session / Recommended Next Step
1. Run `./init.sh` to confirm green baseline.
2. `make activate-feature F=F01`.
3. Implement `F01` (uv project + ruff config, config YAML schemas, `scripts/new_key.py`, copy `data/` with `data/SHA256SUMS` from the original package), then `make verify-feature F=F01`.
