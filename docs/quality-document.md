# Quality Document — Module Health Grades

Dokumen ini mencatat nilai kualitas tiap modul (`A` / `B` / `C` / `D`, atau `N/A` sebelum fitur diaktifkan) pada 5 dimensi: *Correctness, Architecture Compliance, Test Coverage, Offline Safety, Documentation*. Diperbarui setiap *clock-out* sesi.

## Ringkasan Kesehatan Modul Saat Ini

| Modul / Area | Status Fitur | Correctness | Arch Compliance | Test Coverage | Offline Safety | Docs & Design | Grade Keseluruhan | Catatan |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Harness & Architecture Control Plane** | Active Baseline | A | A | A | A | A | **A** | L03–L12 lengkap, diverifikasi `validate-harness.mjs` & `audit-harness.sh`. |
| **UI Design System (`PRODUCT.md`, `DESIGN.md`)** | Active Baseline | A | A | A | A | A | **A** | Token warna, Geist `.woff2`, & ikon `lucide:*` terkunci sebelum kode UI ditulis. |
| **`src/common/` & `config/` (`F01`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F01** | Skema sudah dispesifikasikan di `docs/architecture.md`. |
| **`manage.py` & `setup_assets.py` (`F02`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F02** | Urutan health-check 5 port lokal sudah ditetapkan. |
| **`src/gateway/` (`:8000`, `F03`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F03** | Hash auth, antrean `429`, SSE TTFT, & audit tanpa prompt. |
| **`src/assistant/` RAG & Guard (`F04`–`F05`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F04-F05** | Manifest governance, sanitasi `D04`, ambang absolut `tau`, & JSON guard. |
| **`src/assistant/` Calculator & Outbox (`F06`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F06** | `Decimal` `ROUND_HALF_UP` + SQLite Outbox `Idempotency-Key`. |
| **`src/assistant/` API & `frontend/` UI (`F07`–`F08`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F07-F08** | Vite + React + Tailwind + shadcn (`0% CDN`). |
| **Evaluasi, Benchmark & Deliverables (`F09`–`F10`)** | `not_started` | N/A | N/A | N/A | N/A | A | **Pending F09-F10** | `>=12` pertanyaan uji jujur + PDF tepat 2 halaman. |
