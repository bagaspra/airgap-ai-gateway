# Project Progress Log

- **Last Updated:** 2026-12-17T19:22:00+08:00
- **Current Objective:** `F01` (Workspace Foundation, Config Schemas & Key Hashing CLI) is `passing`; ready to activate `F02` (Offline Asset Provisioner & Windows-Safe Process Orchestrator).

## Current State
- **Last commit:** pending F01 commit on top of `72c118e` | `make check` / `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01` is `passing`, `F02`–`F13` are `not_started`)
- **Test Status:** `7 passed` (`tests/test_common_auth.py`, `tests/test_data_integrity.py`) | `VCR = 1/1` (`1.00`)

## In Progress
- Nothing active. Ready to start `F02`.

## What Changed Recently
- **Completed `F01`**:
  - Created `pyproject.toml` (Python 3.12, `uv`, pinned runtime & dev deps, `ruff` config) and `.env.example`, synced `.venv` (35 packages).
  - Copied original assessment `data/` untouched with `data/SHA256SUMS` byte-for-byte manifest.
  - Added `config/api_keys.yaml` (hashes-only invariant), `config/documents_manifest.yaml`, and `config/indicator_rules.yaml`.
  - Implemented `src/common/` (`config.py`, `auth.py`, `logging_utils.py`) and `scripts/new_key.py` CLI (`secrets.token_urlsafe(32)`, SHA-256 + `hmac.compare_digest`).

## Verification Evidence
- `bash scripts/verify-feature.sh F01`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED (`7` arch rules, `0` violations).
  - Layer 2 (`pytest tests/test_common_auth.py tests/test_data_integrity.py -q`): `7 passed in 1.21s`.
  - `F01` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `make activate-feature F=F02` (`bash scripts/activate-feature.sh F02`), then implement `scripts/setup_assets.py` + `config/assets.yaml` + `manage.py` (with Windows `CREATE_NEW_PROCESS_GROUP` / `taskkill /T /F`, `var/run/<name>.pid`, and pluggable `demo-check`).
