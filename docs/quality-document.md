# Quality Document — Module Health Grades

Dokumen ini mencatat nilai kualitas tiap modul (`A` / `B` / `C` / `D`, atau `N/A` sebelum fitur diaktifkan) pada 5 dimensi: *Correctness, Architecture Compliance, Test Coverage, Offline Safety, Documentation*. Diperbarui setiap *clock-out* sesi.

## Ringkasan Kesehatan Modul Saat Ini

| Modul / Area | Status Fitur | Correctness | Arch Compliance | Test Coverage | Offline Safety | Docs & Design | Grade Keseluruhan | Catatan |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Harness & Architecture Control Plane** | Active Baseline | A | A | A | A | A | **A** | L03–L12 lengkap; state machine (WIP=1, `active` sebelum `passing`, dependensi) kini ditegakkan `scripts/feature_state.py`. |
| **UI Design System (`PRODUCT.md`, `DESIGN.md`)** | Active Baseline | A | A | A | A | A | **A** | Token warna, Geist `.woff2`, & ikon `lucide:*` terkunci sebelum kode UI ditulis. |
| **`src/common/` & `config/` (`F01`)** | `passing` | A | A | A | A | A | **A** | Hardened post-audit: recursive forbidden-key guard (incl. `content`), atomic `os.replace` key writes, `data/** -text` + `data/SHA256SUMS` (`7/7` tests pass). |
| **`manage.py` & `setup_assets.py` (`F02`)** | `passing` | A | A | A | A | A | **A** | Hardened post-audit: exact `PROJECT_ROOT` (`ARCH-008`), preflight port guard, Windows PID-reuse identity check, strict variant isolation, real CLI subprocess E2E (`8` unit + `1` CLI E2E pass). |
| **`src/gateway/` Core (`:8000`, `F03`)** | `passing` | A | A | A | A | A | **A** | Hardened post-audit: `400` malformed JSON guard, fragmented-TCP SSE line buffer, `/health`-only public surface (`0% CDN`), middleware-free `401` audit, `GATEWAY_API_KEYS_PATH` E2E isolation (`4` unit + `1` live E2E pass). |
| **`src/gateway/` Operations (`F04`)** | `passing` | A | A | A | A | A | **A** | Bounded `asyncio.Semaphore` queue (`429 + Retry-After`), per-key token bucket (`429`), `/v1/telemetry` (PID RSS, SSE TTFT, real `timings`, `p50/p95`), `/metrics` passthrough (`3` unit + `1` live E2E pass). |
| **Governance & Sanitizer (`F05`)** | `passing` | A | A | A | A | A | **A** | Manifest authority + `as-of` filtering (`D01` excluded on current, labeled on 2025), `perlu_review` detection, `D04` comment stripping + `security_warnings.jsonl` (`4/4` tests pass). |
| **Bank Soal Evaluasi (`F06`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F06** | Set kalibrasi terpisah dari held-out, dibekukan sebelum tuning. |
| **Retrieval & Index (`F07`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F07** | Index persisten, ambang absolut `tau` terkalibrasi. |
| **Answer Pipeline (`F08`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F08** | Prompt builder, klien chat JSON schema, guard sitasi/angka. |
| **Calculator & Outbox (`F09`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F09** | `Decimal` + outbox, tes 503 deterministik, Layer 3 `api_tiruan.py` nyata + restart. |
| **Assistant API `:8001` (`F10`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F10** | Routing pertanyaan indikator ke kalkulator, probe 401 sisi server. |
| **`frontend/` UI (`F11`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F11** | Vite + React + Tailwind + shadcn (`0% CDN`), bundle di-commit. |
| **Benchmark, Evaluasi & Deliverables (`F12`–`F13`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F12-F13** | Evaluasi held-out dengan provenance + PDF tepat 2 halaman. |
