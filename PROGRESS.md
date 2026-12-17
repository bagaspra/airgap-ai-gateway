# Project Progress Log

- **Last Updated:** 2026-12-17T20:35:00+08:00
- **Current Objective:** `F02` (Offline Asset Provisioner & Windows-Safe Process Orchestrator) is `passing`; ready to activate `F03` (Gateway Core `:8000`).

## Current State
- **Last commit:** pending F02 commit on top of `79874db` | `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01` & `F02` are `passing`, `F03`–`F13` are `not_started`)
- **Test Status:** `14 passed` across unit & E2E suites | `VCR = 2/2` (`1.00`)

## In Progress
- Nothing active. Ready to start `F03`.

## What Changed Recently
- **Completed `F02`**:
  - Added `config/assets.yaml` pinning `llama.cpp` `b13413` (`vulkan` + `cpu`), `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` (Apache-2.0), and `bge-m3-Q8_0.gguf` (MIT) with exact URLs and SHA-256 digests (`AssetsConfig` schema in `src/common/config.py`).
  - Implemented `scripts/setup_assets.py` with HTTP Range resume and strict SHA-256 verification; verified local `bin/vulkan/llama-server.exe`, `models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf`, and `models/bge-m3-Q8_0.gguf`.
  - Implemented `manage.py` (`start`, `stop`, `status`, `demo-check`) with `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `CREATE_NEW_PROCESS_GROUP` + `taskkill /T /F` wait-on-exit, `var/run/<name>.pid`, occupied-port refusal, and pluggable `demo-check` scenario registry.
  - Added `tests/test_manage_assets.py` (6 unit tests) and `tests/e2e/test_manage_lifecycle.py` (real `:8081` & `:8082` start/health/stop E2E).

## Verification Evidence
- `bash scripts/verify-feature.sh F02`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED.
  - Layer 2 (`pytest tests/test_manage_assets.py -q`): `6 passed in 0.29s`.
  - Layer 3 (`pytest tests/e2e/test_manage_lifecycle.py -q` against real `llama-server` Vulkan): `1 passed in 8.11s`.
  - `F02` transitioned to `state="passing"`.

## Blockers
- None. Offline binaries and GGUF models are verified and cached locally.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F03`, then implement `src/gateway/` (`:8000` auth, OpenAI-compatible proxy JSON/SSE/embeddings/models, prompt-free `logs/gateway_audit.jsonl`, and Layer 3 live `llama-server` contract tests).
