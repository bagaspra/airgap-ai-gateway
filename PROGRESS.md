# Project Progress Log

- **Last Updated:** 2026-12-17T21:16:00+08:00
- **Current Objective:** All completed features `F01`–`F05` audited and hardened (`29 passed`, `8` arch rules passing); ready to activate `F06` (Evaluation Question Bank).

## Current State
- **Last commit:** pending `fix(F05)` commit on top of `a7eecf3` | `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01`–`F05` are `passing`, `F06`–`F13` are `not_started`)
- **Test Status:** `29 passed` across unit & real CLI/live E2E suites | `VCR = 5/5` (`1.00`)

## In Progress
- Nothing active. Ready to start `F06`.

## What Changed Recently
- **Post-review hardening of `F05`**:
  - Implemented true date-aware `as_of` filtering in `src/assistant/governance.py` (`berlaku_mulai <= effective_as_of < revoker_effective_date`), excluding future rules on historical/date-picker queries while keeping explicit multi-doc comparisons (`D01` & `D02`) working.
  - Added `missing_manifest_file` and `proposed_revocation_from_unmanifested` governance diff reporting.
  - Preserved paragraph breaks (`\n\n`) in `src/assistant/sanitizer.py` for `F07` chunking and logged zero-width/bidi stripping to `logs/security_warnings.jsonl`.
- **Post-review hardening of `F04`**:
  - Scoped `/v1/telemetry` `latency_p50_ms`/`p95_ms` strictly to inference endpoints (`/v1/chat/completions`, `/v1/embeddings`) so polling `/v1/telemetry` or `/v1/models` never dilutes latency stats.
  - Added `ctx_size_per_slot` (`ctx_size // parallel_slots`) to `/v1/telemetry`.
  - Tightened SSE TTFT measurement to trigger strictly on the first actual content/reasoning token (not role-only SSE frames).
  - Stopped `test_gateway_telemetry_live.py` from overwriting tracked `reports/bagian1_baseline.json` on routine test runs (writes to `tmp_path` unless `RECORD_BASELINE=1`).
- **Post-review hardening of `F03`**:
  - Validated request JSON object bodies and `max_tokens` (`400 Bad Request` + audit record instead of `500`).
  - Added incremental UTF-8 decoding + SSE line buffering in `_sse_generator` so usage/timings split across TCP chunks are still captured accurately while streaming bytes immediately.
  - Disabled CDN-backed `/docs` & `/redoc` on Gateway `:8000` and gated `/openapi.json` behind Bearer auth so `GET /health` is strictly the only unauthenticated route (`0% CDN`).
  - Moved `401` audit logging directly into `authenticate_request()` and removed `BaseHTTPMiddleware` from the SSE path.
  - Sanitized `502` error payloads (no internal port leakage) and isolated E2E test keys via `GATEWAY_API_KEYS_PATH` so `config/api_keys.yaml` is never mutated during tests.
- Earlier: post-review hardening of `F01` and `F02`.

## Verification Evidence
- `bash scripts/check-arch.sh` -> `8 rules verified, 0 violations`.
- `pytest -q` -> `29 passed in 33.93s`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F06`, then author `eval/questions.yaml` (disjoint calibration vs `>=12` held-out sets across all categories including `>=3` out-of-document traps) and `tests/test_eval_bank.py`, freezing it before `F07`.
