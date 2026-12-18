# Project Progress Log

- **Last Updated:** 2026-12-18T22:36:00+08:00
- **Current Objective:** `F16` verified `passing`; proceeding sequentially under `WIP=1` to `F17` (Realistic Multi-Key Office Load & Burst Saturation Benchmark).

## Current State
- **Last commit:** `5d16bc0` (pending `feat(F16)` commit) | `clean-state-check.sh`: verified
- **Active Feature:** None (`WIP=0`, `F01`–`F16` `passing`, `F17`–`F18` `not_started`)
- **Test Status:** `F16` Layer 1/2/3 passed (`4` SSE contract/static tests + `1` live Playwright SSE E2E) | `VCR = 16/16` (`1.00`)

## In Progress
- Committing `F16` and activating `F17`.

## What Changed Recently
- **`F16` (Stage-Progress Guarded SSE `:8001` <-> UI)**:
  - Added `POST /api/ask/stream` in `src/assistant/app.py` emitting ordered `stage` events (`governance_filter`, `hybrid_retrieval`, `llm_generation`/`calculator_route`, `citation_number_guard`) with `elapsed_ms`, committing answer text only in `final` after `guard.py`.
  - Added `api.askStream` in `frontend/src/lib/api.ts` and live stage pills in `frontend/src/components/AssistantWorkspace.tsx`, rebuilt `src/assistant/static/`.
  - Added `tests/test_sse_stages.py` (verifying zero leak of ungrounded LLM numbers) and `tests/e2e/test_sse_browser_live.py`.

## Verification Evidence
- `bash scripts/verify-feature.sh F16`: `All layers passed at 2026-12-18T14:35:14Z`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** Commit `feat(F16)` and run `bash scripts/activate-feature.sh F17`.
