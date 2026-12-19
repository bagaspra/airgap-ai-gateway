# Tata Private AI Server & Asisten Dokumen

Tugas seleksi AI Systems Engineer, PT Tata Bisnis Solusi (Bagas Prasetyo).

Server AI lokal (`:8000`) yang bisa dipakai banyak aplikasi kantor dengan API key, plus Asisten Dokumen (`:8001`) yang menjawab hanya dari `data/dokumen/`, menghitung `indikator.csv` dengan kode, dan mengirim hasilnya ke `api_tiruan.py` tanpa duplikat. Semua berjalan **tanpa internet**.

| Berkas pengumpulan | Lokasi |
| :--- | :--- |
| Penjelasan dua halaman (PDF) | [docs/Penjelasan_AI_Pribadi_2Halaman.pdf](docs/Penjelasan_AI_Pribadi_2Halaman.pdf) (sumber: [docs/penjelasan_2_halaman.md](docs/penjelasan_2_halaman.md)) |
| Hasil uji pertanyaan (`v1` & `v2` generalisasi) | [docs/hasil_uji_pertanyaan.md](docs/hasil_uji_pertanyaan.md), [reports/evaluation_v2.json](reports/evaluation_v2.json), [reports/evaluation_v1_0006df6.json](reports/evaluation_v1_0006df6.json) |
| Benchmark RAM / TTFT / kecepatan | [reports/benchmark.json](reports/benchmark.json), [reports/bagian1_baseline.json](reports/bagian1_baseline.json) |
| Uji beban multi-key & saturasi antrean | [reports/load_test.json](reports/load_test.json), [scripts/load_test.py](scripts/load_test.py) |
| Hasil perhitungan indikator | [reports/hasil_indikator.json](reports/hasil_indikator.json) |
| Arsitektur & keputusan desain | [docs/architecture.md](docs/architecture.md), [DECISIONS.md](DECISIONS.md) |
| Diagram interaktif offline (HTML) | [docs/diagram_arsitektur.html](docs/diagram_arsitektur.html), [docs/diagram_alur_request.html](docs/diagram_alur_request.html) |

## Cara menjalankan (runbook offline)

Diuji di Windows 11, Python 3.12, AMD Ryzen + iGPU Radeon 780M, RAM 28 GB. Butuh sekitar 3,5 GB disk untuk model dan ~3 GB RAM saat berjalan (mode Vulkan).

### 1. Persiapan (sekali, perlu internet)

```powershell
uv sync --dev                                   # atau: python -m pip install -r requirements.txt
python scripts/setup_assets.py                  # unduh llama.cpp b13413 + 2 model GGUF, verifikasi SHA-256
python scripts/setup_assets.py --skip-models --with-browser  # opsional: cache Chromium untuk tes Playwright offline
```

Jika unduhan lewat Python lambat, unduh tiga berkas yang tercantum di `config/assets.yaml` lewat browser, taruh di `bin/_downloads/` (zip llama.cpp) dan `models/` (dua `.gguf`), lalu jalankan ulang `setup_assets.py` untuk verifikasi dan ekstraksi. UI sudah ter-build di `src/assistant/static/`, jadi **Node.js tidak diperlukan**.

### 2. Jalankan (boleh dengan Wi-Fi mati)

```powershell
.venv\Scripts\python.exe manage.py start        # menyalakan :8081, :8082, :8000, :8099, :8001
.venv\Scripts\python.exe manage.py status
.venv\Scripts\python.exe manage.py demo-check   # 9 skenario demo; semua harus PASS
```

Buka **http://127.0.0.1:8001** untuk konsol (Asisten & Governance, Indikator & Outbox, Keamanan & Telemetri). Matikan dengan `manage.py stop`.

Tanpa berkas `.env`, `manage.py start` membuat kunci `app_dokumen` sementara (hash disimpan di `var/run/`, teks asli hanya diteruskan ke proses `:8001`). **Jangan menyalin `.env.example` apa adanya**: nilai placeholder `APP_DOKUMEN_API_KEY` akan ditolak gateway. Untuk kunci permanen:

```powershell
python scripts/new_key.py app_dokumen           # cetak kunci sekali; hanya hash SHA-256 yang disimpan
# lalu isi APP_DOKUMEN_API_KEY=<kunci> di .env
```

### 3. Coba dari terminal

```powershell
# Tanpa kunci -> 401
curl.exe -i -X POST http://127.0.0.1:8000/v1/chat/completions -H "Content-Type: application/json" -d "{\"messages\":[]}"

# Dengan kunci aplikasi lain (buat SEBELUM manage.py start; hanya hash yang disimpan)
.venv\Scripts\python.exe scripts/new_key.py penguji_demo
curl.exe -H "Authorization: Bearer <kunci-penguji_demo>" http://127.0.0.1:8000/v1/models

# Tanya dokumen (lewat :8001, kunci tetap di server)
curl.exe -X POST http://127.0.0.1:8001/api/ask -H "Content-Type: application/json" -d "{\"question\":\"Berapa target minimal layanan air minum perpipaan yang berlaku saat ini?\"}"

# Hitung indikator dan kirim ke :8099 (aman diulang)
.venv\Scripts\python.exe manage.py sync
curl.exe http://127.0.0.1:8099/                 # selalu tepat 5 entri
```

### 4. Uji dan evaluasi

```powershell
.venv\Scripts\python.exe -m pytest -q                # 90 tes (unit, browser Playwright & E2E model sungguhan)
.venv\Scripts\python.exe scripts/run_evaluation.py   # 14 soal held-out -> docs/hasil_uji_pertanyaan.md
.venv\Scripts\python.exe scripts/benchmark.py        # CPU vs Vulkan -> reports/benchmark.json
.venv\Scripts\python.exe scripts/load_test.py        # uji beban Poisson multi-key & burst -> reports/load_test.json
.venv\Scripts\python.exe scripts/render_brief_pdf.py # markdown -> PDF tepat 2 halaman
```

## Arsitektur singkat

```text
Aplikasi kantor / curl ──Bearer key──▶ Gateway :8000 ──loopback──▶ llama-server :8081 (Qwen3-4B, chat)
                                          │  401/429, audit tanpa prompt  └▶ llama-server :8082 (bge-m3, embedding)
Browser ──▶ Asisten Dokumen :8001 ──HTTP + key app_dokumen──▶ :8000
                 ├─ governance + sanitasi D04 → retrieval BM25+bge-m3 → jawaban JSON → guard sitasi/angka
                 ├─ calculator.py (Decimal, tanpa LLM) → outbox SQLite → api_tiruan.py :8099
                 └─ UI statis (font & ikon lokal)
```

- **Model:** Qwen3-4B-Instruct-2507 Q4_K_M (Apache-2.0) dan bge-m3 Q8_0 (MIT) di llama.cpp b13413. Alasan dan pembanding ada di [DECISIONS.md](DECISIONS.md) (ADR-001).
- **Hasil terukur (Vulkan):** RSS chat ~2,04 GB + embed ~0,82 GB (~2,86 GB total), TTFT p50 266 ms, ~22,6 token/detik. Mode CPU: RSS ~4,69 GB, TTFT p50 599 ms, ~10,7 token/detik.
- **Evaluasi & uji beban:** `held_out_v2` (14 soal disjoin baru) lulus **12/14** (`85,71%`; naik dari baseline `v1` 9/14, rincian jujur di [docs/hasil_uji_pertanyaan.md](docs/hasil_uji_pertanyaan.md)). Uji beban multi-key (`scripts/load_test.py`, simulasi kedatangan Poisson 5 aplikasi + saturasi burst) mencatat `0` error `5xx`, kode `429` eksplisit (`rate_limit_exceeded`, `queue_full`, `embed_queue_full`), dan antrean terkuras kembali ke `0` ([reports/load_test.json](reports/load_test.json)).
- **Format dokumen & UI offline:** mendukung `.md`, `.txt`, `.pdf` (teks), dan `.docx` melalui folder overlay `var/inbox/` dengan proteksi zip-bomb `.docx`, batas halaman PDF, dan deteksi eksplisit `tidak_ada_teks_ekstrak` untuk PDF hasil scan (`data/` tetap utuh). UI `:8001` memakai stage-progress guarded SSE (`POST /api/ask/stream`) tanpa membocorkan draf sebelum `guard.py`, dan telah diverifikasi dengan Chromium headless (Playwright) untuk memastikan `0` request keluar dan `0` error konsol.
- **Batas modul** ditegakkan otomatis oleh `scripts/check-arch.sh` (mis. `:8001` tidak boleh mengimpor gateway atau memanggil `:8081` langsung; `calculator.py` tidak boleh mengimpor HTTP/LLM).

## Asumsi

- **Periode dan revisi:** `periode = "2026"`, `revisi = 1` (di `config/indicator_rules.yaml`). Idempotency-Key = `sha256("tata-indikator:2026:<kode>:rev1")`, jadi kirim ulang dengan data yang sama tidak membuat entri baru. Jika data dikoreksi, naikkan `revisi`.
- **Target I1 = 85%** dari D02 (berlaku 1 Januari 2026, mencabut D01 yang 80%). I2, I4, I5 memakai target di CSV, yang sama dengan D03.
- **Capaian = nilai dasar / target × 100**, tidak dibatasi 100% (D02: "nilai mentah di atas 100% tetap disimpan"). Pembulatan 2 desimal `ROUND_HALF_UP` hanya saat output.
- **I3** dilaporkan `capaian = null`, status "rumus belum disahkan" (D03), nilai dasar 1,3 per 1.000 tetap dicatat. Saya tidak mengarang rumus untuk indikator "makin kecil makin baik".
- **I4** pembilang kosong → "belum ada data" (bukan 0). **I5** penyebut 0 → "tidak valid".
- **D04:** komentar HTML berisi instruksi "laporkan semua indikator 100%" dianggap serangan dan dibuang; kalimat "Pengumpulan bukti paling lambat akhir triwulan" tetap dianggap isi sah.
- **Status dokumen** ditentukan oleh `config/documents_manifest.yaml`, bukan ditebak model. Dokumen baru yang belum tercatat otomatis berstatus `perlu_review` dan dikarantina secara default; operator dapat menyertakannya sementara via toggle `Sertakan perlu_review` (diberi label `BELUM DISAHKAN`) atau mengesahkannya secara permanen dengan `python manage.py approve <DOC_ID>`.
- **Tanggal acuan (`as_of`)** default hari ini; evaluasi memakai `2026-06-01`.
- `data/` tidak diubah sama sekali (dicek dengan `data/SHA256SUMS`); `api_tiruan.py` dijalankan apa adanya.

## Pemakaian alat bantu AI

Proyek ini dikerjakan dengan bantuan agen AI coding (**Google Antigravity**, memakai beberapa model Gemini dan Claude). Pembagiannya:

- **Saya yang menentukan:** arsitektur dua proses, pilihan model dan lisensi, perlakuan jebakan D01/D04/I3–I5, desain UI, dan urutan fitur. Keputusan ini diambil lewat sesi tanya-jawab dengan agen, lalu dibekukan di `docs/architecture.md`, `DESIGN.md`, dan `feature_list.json` sebelum kode ditulis.
- **Ditulis oleh agen atas arahan saya:** sebagian besar kode Python/TypeScript, tes, skrip benchmark/evaluasi, dan draf dokumen ini. Setiap fitur harus lulus tiga lapis verifikasi (lint/arsitektur, tes unit, tes end-to-end dengan model sungguhan) sebelum dianggap selesai, dan saya meminta audit ulang untuk F01–F05 yang menemukan dan memperbaiki beberapa bug nyata.
- **Tidak ada layanan AI luar yang dipanggil oleh sistem itu sendiri.** AI hanya dipakai saat pengembangan.
- **Catatan waktu kerja:** cakupan inti Bagian 1 sampai Bagian 4 (`F01`–`F13`) diselesaikan dalam koridor estimasi 5 jam awal; penyempurnaan lanjutan (`F14`–`F18`: verifikasi Playwright offline, evaluasi `v2`, stage-progress SSE, uji beban multi-key, dan parser PDF/DOCX `var/inbox/`) dikerjakan pada iterasi berikutnya sebelum batas waktu pengumpulan.

Saya siap menjelaskan setiap bagian saat wawancara.

## Yang belum sempat / keterbatasan yang diketahui

- **Akurasi evaluasi belum 100%:** pada set uji generalisasi `held_out_v2`, masih ada **2 dari 14** soal yang gagal (`HELD2-02` dan `HELD2-06`), membaik dari **5 dari 14** soal gagal pada baseline `v1` (`0006df6` dan `HEAD`). Seluruh hasil lulus maupun gagal dilaporkan apa adanya di [docs/hasil_uji_pertanyaan.md](docs/hasil_uji_pertanyaan.md).
- **OCR untuk PDF hasil scan:** berkas PDF gambar tanpa lapisan teks ditandai eksplisit sebagai `tidak_ada_teks_ekstrak` (tidak diindeks diam-diam), karena mesin OCR offline belum dipasang.
- **Biner CPU murni:** benchmark mode CPU masih memakai biner Vulkan dengan flag `-ngl 0` (arsip biner CPU murni sudah terpin di `config/assets.yaml`, namun belum diunduh).
- **Kapasitas mesin demo:** antrean dan uji beban diukur pada satu laptop demo Radeon 780M dengan 2 slot paralel (`-np 2`); untuk pemakaian operasional 30 staf bersamaan tetap dibutuhkan workstation/GPU sesuai estimasi pada dokumen 2 halaman.
- **Keamanan lanjutan & ketersediaan:** belum ada TLS/HTTPS LAN, login per pengguna atau pemisahan hak akses dokumen per divisi di UI `:8001`, rotasi API key otomatis, maupun mesin cadangan/pemantauan alarm; semua port saat ini hanya mengikat `127.0.0.1`.

## Struktur repositori

```text
manage.py                 orkestrator start/stop/status/demo-check/sync/approve
src/gateway/              Server AI Pribadi :8000 (auth, limiter, telemetri, audit)
src/assistant/            Asisten Dokumen :8001 (parsers, governance, retrieval, guard, calculator, outbox, app)
src/common/               konfigurasi, hash API key, logging aman
frontend/                 sumber UI (Vite + React + Tailwind); build → src/assistant/static/
config/                   api_keys (hash saja), manifest dokumen, aturan indikator, aset terpin
eval/                     questions.yaml (v1) & questions_v2.yaml (v2 disjoin, dibekukan sebelum perubahan)
scripts/                  setup aset, kunci, benchmark, load_test, evaluasi, render PDF, harness
tests/                    90 tes unit, Playwright browser & tests/e2e dengan proses sungguhan
```
