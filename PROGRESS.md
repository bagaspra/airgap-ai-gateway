# Project Progress Log

- **Last Updated:** 2026-12-18T22:20:00+08:00
- **Current Objective:** Complete pre-`F14` harness baseline (`make regress` across `F01`–`F13` + `reports/evaluation_v1_head.json` archived at `9/14` `64.29%`), then execute `F14` -> `F15` -> `F16` -> `F17` -> `F18` sequentially under `WIP=1`.

## Current State
- **Last commit:** `8793c63` (refining pre-`F14` harness & baseline checkpoint) | `clean-state-check.sh`: verified
- **Active Feature:** None (`WIP=0`, `F01`–`F13` are `passing`, `F14`–`F18` are `not_started`)
- **Test Status:** `70 passed` across unit & live E2E suites + `9/9` `manage.py demo-check` + `evaluation_v1_head.json` (`9/14`, `64.29%`) | `VCR = 13/13` (`1.00`)

## In Progress
- Running non-mutating `make regress` (`bash scripts/regress.sh`) across `F01`–`F13` before activating `F14`.

## What Changed Recently
- **Pre-`F14` Critique Remediation & Harness Hardening (`ADR-009`..`ADR-013`, `F14`–`F18`)**:
  - Added non-mutating `scripts/regress.sh` (`make regress`) to re-verify all `passing` features after security/UI remediations without editing `feature_list.json`.
  - Archived verbatim `0006df6` evaluation as `reports/evaluation_v1_0006df6.json` and executed fresh `HEAD` baseline `reports/evaluation_v1_head.json` (`9/14`, `64.29%`, `0` item drift vs `0006df6`).
  - Split and refined Phase 2 into 5 focused features (`F14` Playwright Offline Console Verification, `F15` Prompt Heading Context + Explicit `perlu_review` Controls + Anti-Overfitting `v1`/`v2` Evaluation, `F16` Stage-Progress Guarded SSE, `F17` Multi-Key Office Arrival & Burst Invariant Benchmark, `F18` Safe Offline PDF/DOCX `var/inbox/` Ingestion).

## Verification Evidence
- `python scripts/feature_state.py validate`: `18 features tracked, passing=13, active=[]`.
- `reports/evaluation_v1_head.json`: `9/14` (`64.29%`), confirming `BUG-01..10` caused zero evaluation drift.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** Run `bash scripts/regress.sh`, commit pre-`F14` harness baseline, then activate `F14` (`bash scripts/activate-feature.sh F14`).
