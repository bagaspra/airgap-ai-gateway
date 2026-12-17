# Project Progress Log

- **Last Updated:** 2026-12-17T21:47:00+08:00
- **Current Objective:** `F09` (Deterministic Indicator Calculator & SQLite Outbox Sync) is `passing`; ready to activate `F10` (Document Assistant Service `:8001` with Indicator Intent Routing).

## Current State
- **Last commit:** pending F09 commit on top of `de89a44` | `clean-state-check.sh`: running before commit
- **Active Feature:** None (`WIP=0`, `F01`–`F09` are `passing`, `F10`–`F13` are `not_started`)
- **Test Status:** `48 passed` across unit & live E2E suites | `VCR = 9/9` (`1.00`)

## In Progress
- Nothing active. Ready to start `F10`.

## What Changed Recently
- **Completed `F09`**:
  - Implemented `src/assistant/calculator.py` (zero HTTP/LLM imports per `ARCH-005`): pure full-precision `Decimal` calculation driven by `config/indicator_rules.yaml`, `ROUND_HALF_UP` to 2 decimals only at serialization, producing `I1=96.47` (`D02` target 85), `I2=128.89` (uncapped), `I3=null` (`rumus belum disahkan`, `nilai_dasar=1.3` preserved), `I4=null` (`belum ada data`), `I5=null` (`tidak valid`), and atomic `reports/hasil_indikator.json`.
  - Implemented `src/assistant/outbox.py`: SQLite outbox (`var/outbox.sqlite`), deterministic business `Idempotency-Key = sha256("tata-indikator:{periode}:{kode}:rev{revisi}")` persisted before first send, exponential backoff + full jitter on `503`/timeout/connection errors, fail-fast (`failed`) on `4xx`, rows remain `pending` after retry exhaustion for `--resume`, and `GET :8099/` reconciliation that re-queues missing `sent` rows after an `api_tiruan.py` restart.
  - Wired `python manage.py sync [--resume]` and registered `outbox_idempotent_sync` in `manage.py demo-check`.
  - Added `tests/test_calculator_outbox.py` (`4 passed`, deterministic scripted `503, 503, 201` / `422` / reconciliation) and `tests/e2e/test_outbox_live.py` (`1 passed`, real untouched `data/api_tiruan.py` 3x sync + process restart recovery).

## Verification Evidence
- `bash scripts/verify-feature.sh F09`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED (`8` rules, `0` violations).
  - Layer 2 (`pytest tests/test_calculator_outbox.py -q`): `4 passed in 0.51s`.
  - Layer 3 (`pytest tests/e2e/test_outbox_live.py -q`): `1 passed in 2.73s`.
  - `F09` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F10`, then assemble `src/assistant/app.py` on `:8001` (Q&A + deterministic indicator intent routing + governance registry + re-index + outbox sync + server-side `401`/`200` gateway probe without leaking `app_dokumen` key + static UI mount).
