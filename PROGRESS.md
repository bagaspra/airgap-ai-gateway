# Project Progress Log

- **Last Updated:** 2026-12-17T21:54:00+08:00
- **Current Objective:** `F10` (Document Assistant Service `:8001` with Indicator Intent Routing) is `passing`; ready to activate `F11` (Offline Operational Console UI).

## Current State
- **Last commit:** pending F10 commit on top of `a5ff74d` | `clean-state-check.sh`: running before commit
- **Active Feature:** None (`WIP=0`, `F01`–`F10` are `passing`, `F11`–`F13` are `not_started`)
- **Test Status:** `53 passed` across unit & live 5-process E2E suites + `9/9` `manage.py demo-check` scenarios | `VCR = 10/10` (`1.00`)

## In Progress
- Nothing active. Ready to start `F11`.

## What Changed Recently
- **Completed `F10`**:
  - Implemented `src/assistant/app.py` (`:8001`, CDN `/docs` disabled, `ARCH-002` compliant):
    - `POST /api/ask`: deterministic `detect_indicator_intent()` routes indicator achievement/CSV questions (`I1`–`I5` / `capaian`) directly to `calculator.py` (`llm_called=False`, never LLM-generated numbers), while policy/definition questions go through `F07` hybrid retrieval + `F08` grounded JSON-schema pipeline with optional `as_of` date.
    - `GET /api/governance` & `POST /api/reindex`: exposes manifest statuses, diffs, sanitization warnings, and incremental re-indexing picking up new files as `perlu_review`.
    - `GET /api/indicators` & `POST /api/outbox/sync`: deterministic `Decimal` calculation + SQLite outbox sync/reconciliation against `:8099`.
    - `POST /api/security/probe` & `GET /api/telemetry`: server-side Gateway `401`/`401`/`200` auth probe and telemetry/audit tail aggregation without ever exposing `APP_DOKUMEN_API_KEY` to browsers.
    - Static UI mount ready for `src/assistant/static/` (`F11`), with clean JSON root fallback when UI is absent.
  - Updated `manage.py`: ephemeral SHA-256 runtime key auto-provisioning in `var/run/runtime_api_keys.yaml` when `.env` is unset (never mutates tracked `config/api_keys.yaml`), auto-start/teardown support in `demo-check`, and new `assistant_security_probe` & `assistant_indicator_routing` scenarios (`9/9 PASS`).
  - Added `tests/test_assistant_api.py` (`4 passed`) and `tests/e2e/test_assistant_stack.py` (`1 passed in 18.70s` across all 5 live processes).

## Verification Evidence
- `bash scripts/verify-feature.sh F10`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED (`8` rules, `0` violations).
  - Layer 2 (`pytest tests/test_assistant_api.py -q`): `4 passed in 0.54s`.
  - Layer 3 (`pytest tests/e2e/test_assistant_stack.py -q && python manage.py demo-check`): `1 passed in 18.70s` + `9/9 PASS` across `:8081`, `:8082`, `:8000`, `:8099`, `:8001`.
  - `F10` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F11`, read `impeccable` `craft-floor.md` + `DESIGN.md`, build the offline Vite + React + Tailwind + shadcn console (`0% CDN`, local Geist `.woff2`, local `better-icons` `lucide:*` SVGs) compiled & committed into `src/assistant/static/`.
