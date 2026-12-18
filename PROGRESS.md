# Project Progress Log

- **Last Updated:** 2026-12-18T18:48:00+08:00
- **Current Objective:** All 13 features (`F01`–`F13`) are `passing`; UI overhauled with `apple-design` Fluid Interfaces (translucent chrome, critically damped springs, 1:1 pointer-draggable mobile drawer, optical typography, 0% CDN).

## Current State
- **Last commit:** pending F13 commit on top of `772f878`
- **Active Feature:** None (`WIP=0`, `F01`–`F13` are `passing`)
- **Test Status:** `62 passed` (unit + live E2E) | `manage.py demo-check` `9/9 PASS` | `VCR = 13/13` (`1.00`)

## What Changed Recently
- **Completed `F13`**:
  - `docs/penjelasan_2_halaman.md` (page 1 technical: model/hardware/license, RAG vs long-context vs fine-tuning, security, monitoring; page 2 leadership: benefits, risks, cost/timeline for 30 people, prerequisites, non-promises).
  - `scripts/render_brief_pdf.py` renders it to `docs/Penjelasan_AI_Pribadi_2Halaman.pdf`: exactly 2 A4 pages, no shrink needed (scales `[1.0, 1.0]`), refuses to write if content would shrink below 80%.
  - `README.md`: offline runbook, curl examples, architecture, assumptions (`periode`/`revisi`, I1 target, I3–I5, D04), AI-tool disclosure, honest "belum sempat" list (incl. 5/14 eval failures).
  - `manage.py`: runtime key provisioning now carries over hashes from `config/api_keys.yaml` so keys made with `scripts/new_key.py` (e.g. `penguji_demo`) still work when `.env` is absent.
  - `tests/test_deliverables.py` (`4 passed`).

## Verification Evidence
- `bash scripts/verify-feature.sh F13`: Layer 1 `4 passed`; Layer 2 `clean-state-check.sh` (`62 passed`); Layer 3 `manage.py demo-check` `9/9 PASS`.

## Blockers
- None.

## Next Steps
- User reviews README "Pemakaian alat bantu AI" wording and the cost estimates in the brief, then zips/pushes the repo and emails `hrd@tata.id` with CV.
- Optional improvements (documented in README): fix HELD-07/08 (short D04 memo below threshold), multi-source citation for HELD-01/06.
