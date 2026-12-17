# Project Progress Log

- **Last Updated:** 2026-12-17T22:28:00+08:00
- **Current Objective:** `F11` (Offline Operational Console UI: Vite + React + Tailwind + shadcn) is `passing`; ready to activate `F12` (Hardware Benchmark & Honest Held-Out Evaluation).

## Current State
- **Last commit:** pending F11 commit on top of `b49eb25` | `clean-state-check.sh`: running before commit
- **Active Feature:** None (`WIP=0`, `F01`–`F11` are `passing`, `F12`–`F13` are `not_started`)
- **Test Status:** `55 passed` across unit & live E2E suites | `VCR = 11/11` (`1.00`)

## In Progress
- Nothing active. Ready to start `F12`.

## What Changed Recently
- **Completed `F11`**:
  - Built `frontend/` (Vite + React 19 + TypeScript + Tailwind CSS v4 + shadcn/CVA primitives) implementing `DESIGN.md` ("The Audited Ledger Console": Warm Paper `#FAFAF9`, Pure Sheet `#FFFFFF`, Deep Teal `#0F766E`, semantic Emerald/Amber/Crimson status chips, zero nested cards, zero one-sided accent bars, zero eyebrow kickers).
  - Self-hosted 6 `.woff2` font files (`Geist Sans` & `Geist Mono` weights `400`, `500`, `600` in `frontend/public/fonts/`) and vendored 18 local `lucide:*` SVGs via `better-icons` (`0% CDN`).
  - Implemented all 3 workspaces: (1) *Asisten & Governance Dokumen* (`as-of` filter, inline citation excerpts, manifest registry + `Re-index`), (2) *Kalkulator Indikator & Outbox* (`I1`–`I5` `Decimal` truth table, `Hitung & Sinkronkan (:8099)`, `Resume Pending`, SQLite outbox table), and (3) *Keamanan Gateway & Telemetri* (server-side `401`/`200` probe, live RSS/TTFT/tok/s metrics, prompt-free `gateway_audit.jsonl`).
  - Compiled and committed bundle into `src/assistant/static/` so reviewers can run the entire console offline without Node.
  - Passed `impeccable detect frontend/src` (with pinned Geist font values registered in `.impeccable/config.json`) and `tests/test_ui_static.py` (`2 passed`).

## Verification Evidence
- `bash scripts/verify-feature.sh F11`:
  - Layer 1 (`npm run build`, `impeccable detect frontend/src`, `check-arch.sh`): PASSED (`0` anti-patterns, `8` arch rules, `0` violations).
  - Layer 2 (`pytest tests/test_ui_static.py -q`): `2 passed in 1.28s` (`index.html`, `/assets/*`, 6 `/fonts/*.woff2` served `200`, `0% CDN`, zero secret leakage).
  - `F11` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F12`, then implement `scripts/benchmark.py` (CPU vs Vulkan RSS/TTFT/tok/s -> `reports/benchmark.json`) and `scripts/run_evaluation.py` (frozen `F06` `held_out` 14-question run with unchanged `reports/retrieval_calibration.json` thresholds -> `reports/evaluation.json` + `docs/hasil_uji_pertanyaan.md`).
