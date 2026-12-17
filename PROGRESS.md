# Project Progress Log

- **Last Updated:** 2026-12-17T21:27:00+08:00
- **Current Objective:** `F07` (Chunking, Persistent Index & Hybrid Retrieval with Absolute Threshold) is `passing`; ready to activate `F08` (Grounded Answer Pipeline: Prompt Builder, Chat Client & Citation Guard).

## Current State
- **Last commit:** pending F07 commit on top of `36e8110` | `clean-state-check.sh`: passing
- **Active Feature:** None (`WIP=0`, `F01`–`F07` are `passing`, `F08`–`F13` are `not_started`)
- **Test Status:** `37 passed` across unit & live E2E suites | `VCR = 7/7` (`1.00`)

## In Progress
- Nothing active. Ready to start `F08`.

## What Changed Recently
- **Completed `F07`**:
  - Implemented `src/assistant/retrieval.py`: paragraph/definition-line chunking (`D03` 1 chunk per indicator `I1`–`I5` + evidence rule), atomic persistent index (`var/index/index_meta.json` + `vectors.npy`) with startup reload (`0` embedding calls) and SHA-256 incremental re-indexing, `GatewayEmbeddingClient` (`POST :8000/v1/embeddings` with `trust_env=False`), governance pre-filtering, `LuceneBM25` + dense RRF ordering, and absolute relevance gate (`cosine >= tau_dense` or `bm25 >= tau_bm25` + exact code match).
  - Calibrated thresholds on frozen `F06` calibration set (`held_out_touched: false`) via real `bge-m3` embeddings in `reports/retrieval_calibration.json`: `min_positive_cosine = 0.6328`, `max_negative_cosine = 0.3884` (`separation_margin = 0.2444`), `tau_dense = 0.5106`, `tau_bm25 = 0.5` (`6/6` calibration accuracy).
  - Added `tests/test_retrieval.py` (`4 passed`) and `tests/e2e/test_retrieval_live.py` (`1 passed`).

## Verification Evidence
- `bash scripts/verify-feature.sh F07`:
  - Layer 1 (`check-arch.sh`, `ruff check`, `compileall`): PASSED (`8` rules, `0` violations).
  - Layer 2 (`pytest tests/test_retrieval.py -q`): `4 passed in 0.42s`.
  - Layer 3 (`pytest tests/e2e/test_retrieval_live.py -q`): `1 passed in 11.19s`.
  - `F07` transitioned to `state="passing"`.

## Blockers
- None.

## Next Steps
- **Recommended Next Step:** `bash scripts/activate-feature.sh F08`, then implement `src/assistant/prompting.py` (`<dokumen_sumber>` passive data wrapping & revocation labels), `src/assistant/llm_client.py` (Gateway `/v1/chat/completions` with JSON schema `response_format`), and `src/assistant/guard.py` (schema validation, retrieved-source enforcement, ungrounded percentage rejection, short-circuit `"tidak tahu"`).
