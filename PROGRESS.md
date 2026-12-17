# Project Progress Log

- **Last Updated:** 2026-12-17T20:43:00+08:00
- **Current Objective:** `F05` (Document Registry Governance & Prompt-Injection Sanitizer) is `passing`; ready to activate `F06` (Evaluation Question Bank: Calibration vs Held-Out).

## Current State
- **Last commit:** pending F05 commit on top of `faca544` | `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01`–`F05` are `passing`, `F06`–`F13` are `not_started`)
- **Test Status:** `26 passed` across unit & E2E suites | `VCR = 5/5` (`1.00`)

## In Progress
- Nothing active. Ready to start `F06`.

## What Changed Recently
- **Completed `F05`**:
  - Implemented `src/assistant/sanitizer.py`: strips HTML comments (`<!-- ... -->`), front-matter, zero-width & control chars before indexing, logs prompt-injection warnings to `logs/security_warnings.jsonl`, and preserves valid prose (e.g. `D04` quarterly deadline).
  - Implemented `src/assistant/governance.py`: manifest-driven authority (`config/documents_manifest.yaml`), `as-of` date filtering (excludes `D01` on current queries, allows historical 2025/D01 queries with revocation label), `perlu_review` tagging for unmanifested files, and regex-vs-manifest diff reporting without silent mutation.
  - Added `tests/test_governance_sanitizer.py` (`4 passed`).

## Verification Evidence
- `bash scripts/verify-feature.sh F05`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED.
  - Layer 2 (`pytest tests/test_governance_sanitizer.py -q`): `4 passed in 0.18s`.
  - `F05` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F06`, then author `eval/questions.yaml` (disjoint calibration vs `>=12` held-out sets across all categories including `>=3` out-of-document traps) and `tests/test_eval_bank.py`, freezing it before `F07` retrieval calibration.
