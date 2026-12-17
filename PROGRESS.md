# Project Progress Log

- **Last Updated:** 2026-12-17T20:41:00+08:00
- **Current Objective:** `F04` (Gateway Operations: Queue, Rate Limit & Telemetry) is `passing`; ready to activate `F05` (Document Registry Governance & Prompt-Injection Sanitizer).

## Current State
- **Last commit:** pending F04 commit on top of `edab7d1` | `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01`–`F04` are `passing`, `F05`–`F13` are `not_started`)
- **Test Status:** `22 passed` across unit & E2E suites | `VCR = 4/4` (`1.00`)

## In Progress
- Nothing active. Ready to start `F05`.

## What Changed Recently
- **Completed `F04`**:
  - Implemented `src/gateway/limiter.py` (`BoundedQueueGate` with `asyncio.Semaphore` → `429 + Retry-After`, `TokenBucketLimiter` per-key rate limiting).
  - Implemented `src/gateway/telemetry.py` (`read_process_rss_by_pid_file` reading `llama-server` PID RSS, `summarize_audit_metrics` computing `p50`/`p95` latency, SSE `ttft_ms`, and real `llama-server` `timings`).
  - Added `GET /v1/telemetry` and `GET /metrics` passthrough to `src/gateway/app.py`.
  - Recorded first Bagian 1 baseline measurement in `reports/bagian1_baseline.json`.
  - Added `tests/test_gateway_ops.py` (3 unit tests) and `tests/e2e/test_gateway_telemetry_live.py` (live `llama-server` telemetry verification).

## Verification Evidence
- `bash scripts/verify-feature.sh F04`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED.
  - Layer 2 (`pytest tests/test_gateway_ops.py -q`): `3 passed in 0.48s`.
  - Layer 3 (`pytest tests/e2e/test_gateway_telemetry_live.py -q`): `1 passed in 10.48s`.
  - `F04` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F05`, then implement `src/assistant/governance.py` (`documents_manifest.yaml` authority, `as-of` date filtering, regex revocation diffing, `perlu_review`) and `src/assistant/sanitizer.py` (`D04` HTML comment / zero-width stripping + `logs/security_warnings.jsonl`).
