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
| **`src/gateway/` Operations (`F04`)** | `passing` | A | A | A | A | A | **A** | Hardened post-audit: inference-only `p50/p95`, strict first-token TTFT, `ctx_size_per_slot`, clean non-mutating E2E snapshot (`3` unit + `1` live E2E pass). |
| **Governance & Sanitizer (`F05`)** | `passing` | A | A | A | A | A | **A** | Hardened post-audit: true `as_of` date-window filtering, missing/unmanifested revocation diffs, paragraph-preserving sanitizer + zero-width security logs (`4/4` tests pass). |
| **Bank Soal Evaluasi (`F06`)** | `passing` | A | A | A | A | A | **A** | `eval/questions.yaml` dibekukan sebelum `F07`: 6 soal kalibrasi + 14 soal *held-out* disjoin mencakup seluruh 6 kategori & 3 jebakan di luar dokumen (`3/3` tests pass). |
| **Retrieval & Index (`F07`)** | `passing` | A | A | A | A | A | **A** | Persistent `var/index/` cache (zero re-embed on reload, incremental diff), `LuceneBM25` + `bge-m3` RRF, calibrated `tau_dense=0.5106` (margin `0.2444`, `6/6` cal pass; `4` unit + `1` live E2E pass). |
| **Answer Pipeline (`F08`)** | `passing` | A | A | A | A | A | **A** | Passive `<dokumen_sumber>` wrapping, `response_format` JSON schema via Gateway `:8000`, zero-LLM short-circuit, retrieved-source & cited-percentage guard, revocation notices (`5` unit + `1` live E2E pass). |
| **Calculator & Outbox (`F09`)** | `passing` | A | A | A | A | A | **A** | Pure `Decimal` (`ARCH-005` clean), `I1=96.47`/`I2=128.89`/`I3=null (1.3)`/`I4=belum ada data`/`I5=tidak valid`, SQLite outbox + jitter + `4xx` fail-fast + `GET :8099/` restart reconciliation (`4` unit + `1` live E2E pass). |
| **Assistant API `:8001` (`F10`)** | `passing` | A | A | A | A | A | **A** | Deterministic indicator intent routing (`llm_called=False`), governance/re-index (`perlu_review`), outbox sync, server-side `401`/`200` Gateway probe (zero secret exposure), `5`-process E2E + `9/9` `demo-check` PASS. |
| **`frontend/` UI (`F11`)** | `passing` | A | A | A | A | A | **A** | Vite + React + Tailwind + CVA primitives (`DESIGN.md`), self-hosted Geist `.woff2` + local `better-icons` `lucide:*` SVGs (`0% CDN`), `impeccable detect` clean, compiled `src/assistant/static/` served by `:8001` (`2/2` tests pass). |
| **Benchmark, Evaluasi & Deliverables (`F12`–`F13`)** | `passing` | B | A | A | A | A | **A** | `benchmark.json` (CPU vs Vulkan) + evaluasi held-out jujur `9/14` (Correctness B karena 5 soal gagal, terdokumentasi); PDF tepat 2 halaman dari markdown, README lengkap, `demo-check 9/9`. |
| **Chunking Kontekstual & Multi-Source RAG (`F14`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F14** | Heading-contextualized chunking untuk memo pendek (`D04`) tanpa menyentuh `held_out` saat kalibrasi (`ADR-009`). |
| **Ingesti Dokumen PDF & DOCX Offline (`F15`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F15** | Parser `.pdf`/`.docx` murni offline + sanitasi + karantina `perlu_review` (`ADR-010`). |
| **Uji Beban Konkurensi 30 Pengguna (`F16`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F16** | Simulasi 30 request paralel -> `reports/load_test.json` (`200` vs `429`, drain `in_flight=0`). |
| **Guarded SSE Streaming & Playwright E2E (`F17`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F17** | Two-phase guarded SSE `:8001` ↔ UI + verifikasi Chromium headless offline (`ADR-011`). |
