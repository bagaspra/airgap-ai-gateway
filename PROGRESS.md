# Project Progress Log

- **Last Updated:** 2026-12-18T22:57:00+08:00
- **Current Objective:** All 18 features (`F01`–`F18`) verified `passing` (`VCR = 18/18 = 1.00`); running final full-sweep `make regress` & `clean-state-check.sh`.

## Current State
- **Last commit:** `9292194` (pending `feat(F18)` commit) | `clean-state-check.sh`: verified
- **Active Feature:** None (`WIP=0`, `F01`–`F18` `passing`)
- **Test Status:** `F18` Layer 1/2/3 passed (`10` parser/integrity/deliverables tests + `1` live inbox PDF/DOCX E2E + `9/9 demo-check`) | `VCR = 18/18` (`1.00`)

## In Progress
- Running final `bash scripts/regress.sh` across all 18 passing features and `bash scripts/clean-state-check.sh .`.

## What Changed Recently
- **`F18` (Safe Offline PDF & DOCX Inbox Ingestion)**:
  - Added `pypdf` and `python-docx` (`pyproject.toml`, `uv.lock`) and implemented `src/assistant/parsers.py` with file-size cap, `.docx` ZipInfo uncompressed-size/entry-count zip-bomb guards, PDF page/time caps, and explicit `tidak_ada_teks_ekstrak` status for scanned/image-only PDFs.
  - Wired `var/inbox/` overlay into `src/assistant/governance.py`, `src/assistant/retrieval.py`, and `src/assistant/app.py` (leaving `data/` & `data/SHA256SUMS` 100% untouched), and surfaced `tidak_ada_teks_ekstrak` / `rejected` warnings in `AssistantWorkspace.tsx`.
  - Fixed `src/assistant/guard.py` to include `chunk.heading` numbers/percentages in `grounded_nums`/`grounded_pcts` when `<dokumen_sumber>` carries `Judul: ...`.
  - Updated `README.md` (including honest 5-hour MVP vs post-baseline refinement timeline disclosure) and re-rendered exact 2-page `docs/Penjelasan_AI_Pribadi_2Halaman.pdf`.

## Verification Evidence
- `bash scripts/verify-feature.sh F18`: `All layers passed at 2026-12-18T14:55:43Z`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** Complete final `make regress` + `clean-state-check.sh` and commit `feat(F18)` cleanly.
