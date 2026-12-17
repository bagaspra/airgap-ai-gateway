# Project Progress Log

- **Last Updated:** 2026-12-17T22:35:00+08:00
- **Current Objective:** `F12` (Hardware Benchmark & Honest Held-Out Evaluation) is `passing`; ready to activate the final feature `F13` (Two-Page Brief, PDF, README & Final Demo Gate).

## Current State
- **Last commit:** pending F12 commit on top of `0006df6` | `clean-state-check.sh`: running before commit
- **Active Feature:** None (`WIP=0`, `F01`–`F12` are `passing`, `F13` is `not_started`)
- **Test Status:** `58 passed` across unit & live E2E suites | `VCR = 12/12` (`1.00`)

## In Progress
- Nothing active. Ready to start `F13`.

## What Changed Recently
- **Completed `F12`**:
  - Implemented `scripts/benchmark.py` (with `llama_exe_override` support in `manage.py` so CPU `-ngl 0` and Vulkan iGPU run cleanly on the pinned `b13413` binary) and generated `reports/benchmark.json` with full hardware/model/SHA-256 provenance:
    - CPU (`-ngl 0`): total RSS `4763.93 MB`, TTFT p50 `564.71 ms`, latency p50 `9566.18 ms`.
    - Vulkan (`AMD Radeon 780M`): total RSS `2952.17 MB`, TTFT p50 `265.19 ms`, latency p50 `3808.54 ms`.
  - Implemented `scripts/run_evaluation.py` evaluating all 14 frozen `held_out` questions from `eval/questions.yaml` using unchanged thresholds from `reports/retrieval_calibration.json` (`tau_dense=0.5106`, `tau_bm25=0.5`, `rrf_k=60`), generating `reports/evaluation.json` and `docs/hasil_uji_pertanyaan.md` (**9/14 passed, 5 failed — reported honestly without hiding failures**).
  - Added `tests/test_evaluation_report.py` (`2 passed`) and `tests/e2e/test_offline_stack.py` (`1 passed in 18.39s` with `HF_HUB_OFFLINE=1`).

## Verification Evidence
- `bash scripts/verify-feature.sh F12`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED (`8` rules, `0` violations).
  - Layer 2 (`pytest tests/test_evaluation_report.py -q`): `2 passed in 0.13s`.
  - Layer 3 (`pytest tests/e2e/test_offline_stack.py -q`): `1 passed in 18.39s`.
  - `F12` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F13`, author `docs/penjelasan_2_halaman.md`, render exact 2-page `docs/Penjelasan_AI_Pribadi_2Halaman.pdf`, finalize `README.md`, add `tests/test_deliverables.py`, and pass `verify-feature.sh F13` + `manage.py demo-check`.
