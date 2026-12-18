# Project Progress Log

- **Last Updated:** 2026-12-18T22:35:00+08:00
- **Current Objective:** `F15` verified `passing`; proceeding sequentially under `WIP=1` to `F16` (Stage-Progress Guarded SSE `:8001` <-> UI).

## Current State
- **Last commit:** `546f03a` (pending `feat(F15)` commit) | `clean-state-check.sh`: verified
- **Active Feature:** None (`WIP=0`, `F01`–`F15` `passing`, `F16`–`F18` `not_started`)
- **Test Status:** `F15` Layer 1/2/3 passed (`19` unit/API/deliverables + `1` live v2 calibration/eval E2E + `7` report tests); `held_out_v2 = 12/14` (`85.71%`) | `VCR = 15/15` (`1.00`)

## In Progress
- Committing `F15` and activating `F16`.

## What Changed Recently
- **`F15` (Prompt Heading Context, Explicit `perlu_review` Workflow & Honest `v1`/`v2` Evaluation)**:
  - Froze `eval/questions_v2.yaml` (`8` calibration + `14` disjoint held-out) before any RAG code edits.
  - Added `judul` attribute and heading context inside `<dokumen_sumber>` in `src/assistant/prompting.py`.
  - Added `include_review` opt-in parameter in `:8001` `/api/ask` + UI toggle (`BELUM DISAHKAN` warning) and atomic `manage.py approve <DOC_ID>` (`src/assistant/governance.py`).
  - Calibrated `v2` (`8/8`, `tau_dense=0.4667`) and ran `v1` diagnostic (`10/14`, `HELD-07` fixed) + `v2` generalization (`12/14`, `85.71%`), preserving `v1` archives and re-rendering exact 2-page `docs/Penjelasan_AI_Pribadi_2Halaman.pdf`.

## Verification Evidence
- `bash scripts/verify-feature.sh F15`: `All layers passed at 2026-12-18T14:33:35Z`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** Commit `feat(F15)` and run `bash scripts/activate-feature.sh F16`.
