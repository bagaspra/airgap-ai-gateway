# Project Progress Log

- **Last Updated:** 2026-12-17T20:37:00+08:00
- **Current Objective:** `F03` (Gateway Core `:8000`) is `passing`; ready to activate `F04` (Gateway Operations: Queue, Rate Limit & Telemetry).

## Current State
- **Last commit:** pending F03 commit on top of `17852a7` | `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01`–`F03` are `passing`, `F04`–`F13` are `not_started`)
- **Test Status:** `18 passed` across unit & E2E suites | `VCR = 3/3` (`1.00`)

## In Progress
- Nothing active. Ready to start `F04`.

## What Changed Recently
- **Completed `F03`**:
  - Implemented `src/gateway/` (`app.py`, `auth.py`, `upstream.py`, `audit.py`): SHA-256 Bearer auth (`401` + `WWW-Authenticate: Bearer`), public `/health`, loopback-only upstream allowlist (`127.0.0.1:8081/:8082`, `trust_env=False`), OpenAI-compatible `/v1/chat/completions` (JSON + SSE pass-through), `/v1/embeddings`, `/v1/models`, and prompt-free `logs/gateway_audit.jsonl`.
  - Registered `gateway_auth_401` scenario in `manage.py demo-check`.
  - Added `tests/test_gateway_core.py` (3 unit tests) and `tests/e2e/test_gateway_live.py` (live Gateway + `llama-server` `:8081`/`:8082` verification including `bge-m3` 1024-dim embeddings and SSE `[DONE]`).

## Verification Evidence
- `bash scripts/verify-feature.sh F03`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED.
  - Layer 2 (`pytest tests/test_gateway_core.py -q`): `3 passed in 1.04s`.
  - Layer 3 (`pytest tests/e2e/test_gateway_live.py -q`): `1 passed in 13.52s`.
  - `F03` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F04`, then add bounded `asyncio.Semaphore` queue (`429 + Retry-After`), per-key token-bucket rate limit, `/v1/telemetry` (llama-server RSS via PID, TTFT on SSE, timings, p50/p95), and `/metrics` passthrough.
