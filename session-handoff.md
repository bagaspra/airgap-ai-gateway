# Session Handoff

- **Last Updated:** 2026-12-17T20:58:00+08:00
- **Current Objective:** `F02` post-review fixes verified (`28 passed`, `8` arch rules passing, `VCR = 5/5`); next session activates `F06` (Evaluation Question Bank).

## Completed This Session
- Audited and hardened `F02`:
  - Fixed `manage.PROJECT_ROOT` to `.parent` and promoted `ARCH-008` in `.harness/arch-rules.json`.
  - Added `preflight_check_ports` + scoped startup rollback so occupied ports abort cleanly without killing an existing running session.
  - Added `is_managed_service_pid` (Windows PID reuse protection) + `wait_for_port_free` on shutdown.
  - Removed cross-variant (`cpu` vs `vulkan`) fallback in `resolve_llama_executable` and cleaned stray top-level `bin/` copies.
  - Hardened `scripts/setup_assets.py` (`Path.is_relative_to` zip-slip check, strict local checksum mismatch refusal unless `--force-redownload`).
  - Added `trust_env=False` on `manage.py` health checks and `--batch-size 512 --ubatch-size 512` on `llama_embed`.
  - Expanded `tests/test_manage_assets.py` (8 unit tests) and rewrote `tests/e2e/test_manage_lifecycle.py` to test real `python manage.py start/status/stop` CLI subprocesses + double-start refusal.

## Files Modified
- `manage.py`, `scripts/setup_assets.py`, `scripts/check-arch.sh`, `.harness/arch-rules.json`
- `tests/test_manage_assets.py`, `tests/e2e/test_manage_lifecycle.py`
- `PROGRESS.md`, `session-handoff.md`, `docs/quality-document.md`

## Verification Evidence
- `setup_assets.py --verify-only` -> PASS; `check-arch.sh` -> `8 rules verified, 0 violations`; `pytest -q` -> `28 passed in 32.23s`.

## Blockers
- None.

## Next Session / Recommended Next Step
1. Run `./init.sh` to confirm green baseline.
2. `bash scripts/activate-feature.sh F06`.
3. Author `eval/questions.yaml` (disjoint calibration vs `>=12` held-out questions) + `tests/test_eval_bank.py`, then freeze before `F07`.
