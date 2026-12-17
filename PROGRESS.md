# Project Progress Log

- **Last Updated:** 2026-12-17T21:02:00+08:00
- **Current Objective:** Hardened `F01` and `F02` after post-review audits (`F01`–`F05` all passing, `28 passed`); ready to activate `F06` (Evaluation Question Bank).

## Current State
- **Last commit:** pending `fix(F01)` commit on top of `ea90c00` | `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01`–`F05` are `passing`, `F06`–`F13` are `not_started`)
- **Test Status:** `28 passed` across unit & real CLI/live E2E suites | `VCR = 5/5` (`1.00`)

## In Progress
- Nothing active. Ready to start `F06`.

## What Changed Recently
- **Post-review hardening of `F01`**:
  - Added `"content"` to `FORBIDDEN_AUDIT_KEYS` and made `_assert_no_forbidden_keys` check nested dicts/lists recursively in `src/common/logging_utils.py`.
  - Made `save_api_keys_registry` atomic via same-dir temp file + `os.replace`, and rejected whitespace-only tokens in `verify_api_key`.
  - Fixed minor export/formatting hygiene in `src/common/__init__.py` and pinned `data/** -text` in `.gitattributes`.
- **Post-review hardening of `F02`**:
  - Fixed `manage.PROJECT_ROOT` (`Path(__file__).resolve().parent` instead of `.parent.parent`) and promoted `ARCH-008` in `.harness/arch-rules.json`.
  - Added preflight occupied-port check in `manage.start_services` and scoped rollback so double-start is refused without killing an already-running session.
  - Added Windows PID-reuse identity verification (`is_managed_service_pid`) and `wait_for_port_free` in `stop_all_services`.
  - Removed cross-variant fallback between `vulkan` and `cpu` in `resolve_llama_executable` (and cleaned top-level `bin/` copies).
  - Hardened `scripts/setup_assets.py` to refuse corrupted local files without silently deleting them (unless `--force-redownload`), fixed zip-slip check with `Path.is_relative_to()`, added `trust_env=False` to all `manage.py` health clients, and added `--batch-size 512 --ubatch-size 512` to `llama_embed`.
  - Upgraded `tests/e2e/test_manage_lifecycle.py` to exercise real CLI subprocesses (`python manage.py start/status/stop` + double-start refusal) and expanded `tests/test_manage_assets.py`.

## Verification Evidence
- `python scripts/setup_assets.py --verify-only` -> READY (`bin:vulkan`, `model:chat`, `model:embedding`).
- `bash scripts/check-arch.sh` -> `8 rules verified, 0 violations`.
- `pytest -q` -> `28 passed in 32.23s`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F06`, then author `eval/questions.yaml` (disjoint calibration vs `>=12` held-out sets across all categories including `>=3` out-of-document traps) and `tests/test_eval_bank.py`, freezing it before `F07`.
