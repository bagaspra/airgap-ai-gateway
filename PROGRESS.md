# Project Progress Log

- **Last Updated:** 2026-12-18T22:53:00+08:00
- **Current Objective:** `F17` verified `passing`; proceeding to final feature `F18` (Safe Offline PDF & DOCX Inbox Ingestion) under `WIP=1`.

## Current State
- **Last commit:** `b9a05fd` (pending `feat(F17)` commit) | `clean-state-check.sh`: verified
- **Active Feature:** None (`WIP=0`, `F01`–`F17` `passing`, `F18` `not_started`)
- **Test Status:** `F17` Layer 1/2/3 passed (`6` unit tests + live `scripts/load_test.py` + `5` E2E/deliverables tests) | `VCR = 17/17` (`1.00`)

## In Progress
- Committing `F17` and activating `F18`.

## What Changed Recently
- **`F17` (Realistic Multi-Key Office Load & Burst Saturation Benchmark)**:
  - Added distinct `error.code` (`rate_limit_exceeded`, `queue_full`, `embed_queue_full`) to Gateway `429` JSON responses in `src/gateway/app.py`.
  - Implemented `scripts/load_test.py` with seeded Poisson multi-key office arrival workload (`5` app keys) and concurrent burst saturation invariant verification (`0` `5xx`, `Retry-After` + `error.code`, clean queue drain `in_flight=0, queued=0`, exact `Decimal` calculator results) -> `reports/load_test.json`.
  - Updated `README.md`, `docs/penjelasan_2_halaman.md`, and re-rendered exact 2-page `docs/Penjelasan_AI_Pribadi_2Halaman.pdf`.

## Verification Evidence
- `bash scripts/verify-feature.sh F17`: `All layers passed at 2026-12-18T14:51:49Z`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** Commit `feat(F17)`, activate `F18` (`bash scripts/activate-feature.sh F18`), and implement safe offline `.pdf`/`.docx` `var/inbox/` ingestion.
