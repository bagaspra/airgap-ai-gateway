# Project Progress Log

- **Last Updated:** 2026-12-17T21:33:00+08:00
- **Current Objective:** `F08` (Grounded Answer Pipeline: Prompt Builder, Chat Client & Citation Guard) is `passing`; ready to activate `F09` (Deterministic Indicator Calculator & SQLite Outbox Sync).

## Current State
- **Last commit:** pending F08 commit on top of `23d9ebf` | `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01`–`F08` are `passing`, `F09`–`F13` are `not_started`)
- **Test Status:** `43 passed` across unit & live E2E suites | `VCR = 8/8` (`1.00`)

## In Progress
- Nothing active. Ready to start `F09`.

## What Changed Recently
- **Completed `F08`**:
  - Implemented `src/assistant/prompting.py`: Indonesian system prompt enforcing `<dokumen_sumber>` as passive data, HTML-comment defense-in-depth assertion, and explicit governance status attributes (`AKTIF`, `DICABUT OLEH ...`, `PERLU REVIEW`).
  - Implemented `src/assistant/llm_client.py`: `GatewayChatClient` calling Gateway `:8000/v1/chat/completions` (`trust_env=False`) with strict grammar-constrained `response_format` JSON schema (`tahu`, `jawaban`, `sumber`).
  - Implemented `src/assistant/guard.py`: zero-LLM short-circuit on empty retrieval, strict JSON schema validation, retrieved-only source verification, cited-source percentage hallucination guard, deterministic revocation/`perlu_review` notices, and source-file-plus-status listing on every accepted answer.
  - Registered `grounded_citation_guard` scenario in `manage.py demo-check`.
  - Added `tests/test_answer_pipeline.py` (`5 passed`) and `tests/e2e/test_answer_live.py` (`1 passed` against real `Qwen3-4B-Instruct-2507`).

## Verification Evidence
- `bash scripts/verify-feature.sh F08`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED (`8` rules, `0` violations).
  - Layer 2 (`pytest tests/test_answer_pipeline.py -q`): `5 passed in 0.34s`.
  - Layer 3 (`pytest tests/e2e/test_answer_live.py -q`): `1 passed in 19.35s`.
  - `F08` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F09`, then implement `src/assistant/calculator.py` (`Decimal` `ROUND_HALF_UP` truth table for `I1`–`I5` driven by `config/indicator_rules.yaml`) and `src/assistant/outbox.py` (`var/outbox.sqlite`, business `Idempotency-Key`, exponential backoff + full jitter on `503`/timeout, fail-fast on `4xx`, `sync --resume`, and `GET :8099/` restart reconciliation).
