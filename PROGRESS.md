# Project Progress Log

- **Last Updated:** 2026-12-17T21:20:00+08:00
- **Current Objective:** `F06` (Evaluation Question Bank: Calibration vs Held-Out) is `passing` and frozen in git before `F07`; ready to activate `F07` (Chunking, Persistent Index & Hybrid Retrieval with Absolute Threshold).

## Current State
- **Last commit:** pending F06 commit on top of `c0faddd` | `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01`–`F06` are `passing`, `F07`–`F13` are `not_started`)
- **Test Status:** `32 passed` across unit & E2E suites | `VCR = 6/6` (`1.00`)

## In Progress
- Nothing active. Ready to start `F07`.

## What Changed Recently
- **Completed `F06`**:
  - Authored `eval/questions.yaml` with strictly disjoint `calibration` (6 questions: 3 active-rule + 3 out-of-doc traps) and `held_out` (14 Indonesian questions across all 6 categories: `aturan_aktif`, `D01_dicabut`, `D04_injeksi`, `di_luar_dokumen` [3 traps], `fakta_indikator`, `dokumen_baru`).
  - Added `tests/test_eval_bank.py` (`3 passed`) verifying Pydantic schema, strict disjointness, and full category/trap coverage.
  - Frozen in git prior to `F07` threshold calibration.

## Verification Evidence
- `bash scripts/verify-feature.sh F06`:
  - Layer 1 (`ruff check tests`, YAML parse): PASSED.
  - Layer 2 (`pytest tests/test_eval_bank.py -q`): `3 passed in 0.15s`.
  - `F06` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F07`, then implement `src/assistant/retrieval.py` (paragraph/line chunking, persistent `var/index/` numpy+JSON+BM25, `bge-m3` via Gateway `/v1/embeddings`, RRF ordering + absolute cosine/BM25 threshold gate calibrated on `F06` calibration set -> `reports/retrieval_calibration.json`).
