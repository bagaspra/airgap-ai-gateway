# Architectural Decision Records (DECISIONS.md)

Dokumen ini mencatat keputusan arsitektur utama beserta alasan teknis dan konsekuensinya agar konteks lintas sesi tetap utuh.

---

## ADR-001: Memilih `Qwen3-4B-Instruct-2507` (Apache-2.0) & `bge-m3` (MIT) via `llama-server`
- **Status:** Accepted (2026-12-17)
- **Konteks:** Skenario soal adalah kantor konsultan komersial (30 orang) tanpa GPU diskrit (mesin demo memiliki CPU 16 thread, RAM ~28 GB usable, iGPU AMD Radeon 780M) dan wajib berjalan 100% offline. `Qwen2.5-3B` berlisensi *Qwen Research* (non-komersial).
- **Keputusan:** Menggunakan `Qwen3-4B-Instruct-2507` Q4_K_M (**Apache-2.0**) pada `llama-server` `:8081` (akselerasi Vulkan / fallback CPU) dan `bge-m3` GGUF (**MIT**) pada `llama-server --embedding` `:8082`.
- **Alasan:** Aman secara hukum untuk penggunaan komersial kantor konsultan, kualitas instruksi bahasa Indonesia tajam di kelas 4B, serta memusatkan seluruh beban inferensi dan embedding di belakang Gateway `:8000` tanpa pustaka Python yang diam-diam mengunduh model Hugging Face saat offline.

## ADR-002: Pemisahan Fisik AI Gateway (`:8000`) dan Aplikasi Asisten (`:8001`)
- **Status:** Accepted (2026-12-17)
- **Konteks:** Bagian 1 meminta server AI pribadi yang bisa dipakai *beberapa aplikasi kantor* dengan kunci akses, sedangkan Bagian 2 meminta asisten dokumen *di atas server itu*.
- **Keputusan:** Memisahkan AI Gateway (`:8000`, OpenAI-compatible `/v1/chat/completions`, `/v1/embeddings`, `/v1/models`, `/v1/telemetry`) dari Asisten Dokumen (`:8001`). Asisten memanggil `:8000` melalui HTTP menggunakan kunci `app_dokumen` yang dipegang di sisi server saja.
- **Alasan:** Membuktikan secara nyata arsitektur multi-aplikasi, memudahkan migrasi produksi ke LiteLLM Proxy tanpa mengubah klien, dan mencegah kunci API bocor ke browser.

## ADR-003: Penyimpanan Hash Kunci API (`SHA-256`) & Audit Tanpa Isi Prompt
- **Status:** Accepted (2026-12-17)
- **Keputusan:** `config/api_keys.yaml` hanya menyimpan `sha256(key) -> nama_aplikasi` (divalidasi dengan `hmac.compare_digest`), sementara `logs/gateway_audit.jsonl` hanya mencatat metadata waktu, aplikasi, status, token, TTFT, latensi, dan `tok/s` tanpa isi prompt maupun jawaban.
- **Alasan:** Kebocoran file konfigurasi atau file log operasional tidak boleh membocorkan kunci akses maupun isi dokumen rahasia klien konsultan.

## ADR-004: Governance Dokumen Berbasis Manifest + Validitas Tanggal (`as-of`)
- **Status:** Accepted (2026-12-17)
- **Konteks:** `D02` (2026) mencabut `D01` (2025). Mengandalkan LLM 4B atau regex semata rawan salah mengutip target 80% vs 85%.
- **Keputusan:** Sumber kebenaran status dokumen adalah `config/documents_manifest.yaml` yang dikurasi manusia, dilengkapi deteksi regex otomatis saat `reindex` yang memberi status `perlu_review` pada dokumen baru dan filter tanggal berlaku (`as-of`).
- **Alasan:** Menjamin dokumen yang sudah dicabut tidak pernah terambil pada pertanyaan standar, namun tetap memungkinkan pertanyaan historis ("tahun 2025") dijawab secara akurat lengkap dengan label pencabutan.

## ADR-005: Ambang Skor Absolut untuk Gerbang "Tidak Tahu" + Validasi Output `guard.py`
- **Status:** Accepted (2026-12-17)
- **Konteks:** Reciprocal Rank Fusion (RRF) hanya memberi skor berbasis urutan peringkat, sehingga pertanyaan di luar korpus tetap menempatkan dokumen acak di peringkat #1.
- **Keputusan:** Menggunakan RRF hanya untuk pengurutan, tetapi memakai ambang absolut (`cosine >= tau_dense` atau `BM25 >= tau_bm25` + kecocokan kode eksak) untuk meloloskan kandidat, diikuti generasi JSON terstruktur (`response_format`) dan validasi kode di `guard.py` terhadap sitasi dan angka persen.
- **Alasan:** Mencegah halusinasi sebelum maupun sesudah pemanggilan LLM.

## ADR-006: Kalkulator `Decimal` Murni & SQLite Outbox Pattern dengan Business Idempotency-Key
- **Status:** Accepted (2026-12-17)
- **Konteks:** `indikator.csv` memiliki 5 kasus batas (`I1` target kosong merujuk `D02`=85%, `I2` >100% tidak di-cap, `I3` rumus belum disahkan, `I4` data kosong ≠ nol, `I5` pembagi nol = tidak valid) dan `api_tiruan.py` gagal `503` secara acak (30%).
- **Keputusan:** Menghitung seluruh angka di `calculator.py` memakai `Decimal` (`ROUND_HALF_UP`) berdasarkan `config/indicator_rules.yaml`, lalu menyimpan ke `var/outbox.sqlite` sebelum pengiriman dengan `Idempotency-Key = sha256("tata-indikator:{periode}:{kode}:rev{revisi}")` dan retry *exponential backoff + full jitter* khusus error transien (`503`/timeout).
- **Alasan:** Bebas duplikasi data meskipun proses crash, restart, atau di-retry berkali-kali.

## ADR-007: Stack UI Vite + React + Tailwind + shadcn/ui Terkompilasi Offline (`0% CDN`)
- **Status:** Accepted (2026-12-17)
- **Keputusan:** Membangun konsol operasional `:8001` di `frontend/` dengan Vite, React, TypeScript, Tailwind CSS, dan shadcn/ui mengikuti Design System **"The Audited Ledger Console"** (`DESIGN.md`), membundel font `.woff2` (**Geist Sans + Geist Mono**) dan ikon SVG lokal (**Lucide** via `better-icons`), lalu mengompilasinya ke `src/assistant/static/`.
- **Alasan:** Memberikan kualitas UI modern yang konsisten dan responsif namun tetap dilayani langsung oleh satu proses FastAPI `:8001` tanpa butuh koneksi internet atau dev server Node saat demo wawancara offline.

## ADR-008: Restrukturisasi Feature List (13 Fitur) & Gerbang State Machine yang Ditegakkan Kode
- **Status:** Accepted (2026-12-17)
- **Konteks:** Daftar 10 fitur awal hanya memakai Layer 2 (pytest dengan mock) untuk komponen yang berbicara dengan proses lain, sehingga ketidakcocokan kontrak runtime nyata (format SSE llama-server, `timings`, `response_format`, dimensi bge-m3, perilaku `api_tiruan.py`) baru akan ketahuan di fitur evaluasi. Beberapa pekerjaan inti (prompt builder + klien chat, routing pertanyaan indikator ke kalkulator, persistensi index) tidak dimiliki fitur mana pun. `verify-feature.sh` juga tidak menegakkan status `active`, WIP=1, maupun dependensi, dan field `status`/`verification` menduplikasi `state`/`layers`.
- **Keputusan:**
  - Gateway dipecah menjadi `F03` (auth + proxy + audit) dan `F04` (antrean, rate limit, telemetri); fitur baru `F06` (bank soal evaluasi kalibrasi vs held-out, dibekukan sebelum tuning) dan `F08` (prompt builder, klien chat, guard).
  - Setiap fitur lintas proses (`F02`, `F03`, `F04`, `F07`, `F08`, `F09`, `F10`, `F12`) memiliki Layer 3 terhadap proses nyata; Layer 2 `F09` memakai server palsu deterministik, keacakan 503 hanya diuji di Layer 3.
  - `manage.py demo-check` memakai registri skenario yang bertambah per fitur.
  - Bundle UI hasil build di-commit agar penguji tidak membutuhkan Node.
  - Aturan state machine dipindah ke `scripts/feature_state.py` (validasi skema, `activate`, `check-verifiable`, `mark-passing`), dipakai oleh `activate-feature.sh`, `verify-feature.sh`, dan `clean-state-check.sh`. Layer memakai `$PY` yang diekspor gerbang dan menyertakan `ruff check` di Layer 1.
- **Alasan:** Status `passing` harus berarti perilaku runtime nyata sudah terbukti, bukan sekadar mock lulus; aturan WIP=1 dan "no skipping states" di `AGENTS.md` kini ditegakkan otomatis, dan evidence mencatat dengan jujur apakah pengujian dilakukan pada tree bersih atau perubahan yang belum di-commit.

## ADR-009: Non-Mutating Regression Sweep (`make regress`) & Verifikasi Browser Playwright (`F14`)
- **Status:** Accepted (2026-12-18)
- **Konteks:** Perbaikan pasca-`passing` (`fix(F01..F05)`, `fix(security) BUG-01..10`, dan perombakan UI) mengubah kode di atas commit yang direkam pada field `evidence` lama. Selain itu, pemeriksaan UI sebelumnya baru memakai `TestClient` dan regex `impeccable detect`, belum mengeksekusi bundel JS/CSS di mesin browser nyata.
- **Keputusan:**
  - Menambahkan `scripts/regress.sh` (`make regress`) yang mengeksekusi ulang seluruh layer dari setiap fitur `passing` di `HEAD` saat ini tanpa memodifikasi `feature_list.json`.
  - Memisahkan verifikasi **Playwright Chromium headless** menjadi fitur mandiri `F14` (dengan opsi `setup_assets.py --with-browser` saat online) yang mengintersepsi seluruh request jaringan browser untuk membuktikan `0` request non-loopback dan `0` `console.error`/`pageerror`.
- **Alasan:** Menjaga kejujuran rekaman `evidence` historis sekaligus menjamin tidak ada regresi lintas fitur sebelum penambahan fitur baru.

## ADR-010: Protokol Anti-Overfitting `v1`/`v2`, Konteks Heading `<dokumen_sumber>`, & Alur Persetujuan `perlu_review` (`F15`)
- **Status:** Accepted (2026-12-18)
- **Konteks:**
  1. Inspeksi langsung atas `reports/evaluation_v1_0006df6.json` dan baseline ulang di `HEAD` (`reports/evaluation_v1_head.json`, skor identik `9/14 = 64.29%`) menunjukkan:
     - `HELD-01`, `HELD-02`, dan `HELD-06` sebenarnya sudah dijawab **benar secara faktual** oleh model (`85%` dari `D02`, `"belum ada data, bukan nol; pembagi nol tidak valid"`, dan `"D01 dicabut oleh D02"`), tetapi gagal pada aturan pencocokan kaku `eval/questions.yaml` (`expected_sources` ganda dan `forbidden_keywords: ["nol"]` yang ikut memblokir kalimat asli `D02`).
     - `HELD-07` dan `HELD-08` **bukan** ditolak oleh `tau_dense` (`actual_llm_called: true`, `guard_action: "model_abstained"`): `retrieval.py` sudah menyertakan `current_heading` pada `embed_text`, tetapi `prompting.py` (`format_source_chunk_xml`) belum menyertakan `chunk.heading` (`"D04 Memo koordinasi"`) di dalam blok `<dokumen_sumber>`, sehingga LLM tidak melihat judul memo saat ditanya *"menurut memo koordinasi"*.
  2. Karena `held_out` v1 sudah diinspeksi untuk diagnosis, menimpa `reports/evaluation.json` begitu saja akan menciptakan bias *test-set leakage*.
  3. Mengubah default `include_review=False` (`BUG-02`) mengamankan kueri umum dari dokumen liar, tetapi membutuhkan mekanisme eksplisit saat demo ketika penguji menambahkan dokumen baru dan ingin langsung mengujinya.
- **Keputusan:**
  - Mengarsipkan permanen `reports/evaluation_v1_0006df6.json` dan `reports/evaluation_v1_head.json` tanpa pernah menimpanya; membekukan `eval/questions_v2.yaml` (`calibration_v2` yang mencakup memo pendek, pencabutan, dan multi-sumber + `held_out_v2` baru yang disjoin) **sebelum** mengubah prompt/kode, lalu melaporkan hasil diagnostik v1 dan generalisasi `held_out_v2` secara berdampingan.
  - Menyertakan atribut/baris judul `chunk.heading` di dalam `<dokumen_sumber>` pada `prompting.py`.
  - Menyediakan dua kontrol operator untuk dokumen `perlu_review`: perintah `python manage.py approve <DOC_ID>` untuk mengesahkan ke manifest, serta toggle opt-in `include_review` di UI `:8001` dengan peringatan tegas `BELUM DISAHKAN`.
- **Alasan:** Menjaga integritas ilmiah evaluasi sesuai perintah soal (*"laporkan hasilnya apa adanya"*) sekaligus memastikan alur demo dokumen baru berjalan mulus dan aman.

## ADR-011: Stage-Progress Guarded SSE Tanpa *Draft Retraction* (`F16`)
- **Status:** Accepted (2026-12-18)
- **Konteks:** Output `Qwen3-4B` dikunci dengan `response_format` JSON schema (`{"tahu", "jawaban", "sumber"}`). Men-stream potongan token draf ke layar pengguna sebelum `guard.py` selesai memvalidasi sitasi dan angka—lalu menarik/menggantinya menjadi `"tidak tahu"`—berisiko menampilkan angka halusinasi sesaat di layar dan memaparkan fragmen JSON mentah.
- **Keputusan:** `POST /api/ask/stream` hanya men-stream **event tahapan pipeline secara real-time** beserta durasi per tahap (`governance_filter` → `hybrid_retrieval` → `llm_generation` / `calculator_route` → `citation_number_guard` → `final`), dan hanya mengirimkan teks jawaban setelah lolos `guard.py` pada event `final`. Endpoint `POST /api/ask` non-streaming tetap dipertahankan.
- **Alasan:** Memberikan umpan balik progres yang responsif dan transparan saat demo tanpa pernah membocorkan satu karakter pun yang belum terverifikasi `guard.py`.

## ADR-012: Model Beban Laju Kedatangan Multi-Aplikasi vs Invarian Saturasi Burst (`F17`)
- **Status:** Accepted (2026-12-18)
- **Konteks:** Menembakkan 30 request pada milidetik yang sama menggunakan 1 API key hanya memicu *token-bucket rate limit* per kunci, bukan merepresentasikan perilaku kantor 30 orang.
- **Keputusan:** Membedakan kode alasan `429` di Gateway (`error.code`: `rate_limit_exceeded` vs `queue_full` / `embed_queue_full`), lalu menguji dua skenario terpisah di `scripts/load_test.json`/`scripts/load_test.py`: (1) simulasi laju kedatangan bertahap (*seeded Poisson*) memakai beberapa kunci aplikasi kantor berbeda untuk mengukur waktu tunggu antrean & p50/p95, dan (2) uji *burst* konkuren untuk memverifikasi invarian (`0` HTTP `5xx`, header `Retry-After` + kode alasan `429`, akurasi `Decimal` kalkulator, serta `in_flight == 0` dan `queued == 0` setelah selesai), disertai catatan eksplisit bahwa angka diukur pada laptop demo (`Radeon 780M`, `-np 2`).
- **Alasan:** Menghasilkan metrik kapasitas yang jujur, bermakna secara operasional, dan bebas tes *flaky*.

## ADR-013: Ingesti Offline `.pdf` & `.docx` Melalui `var/inbox/` dengan Pertahanan Zip-Bomb & Deteksi PDF Scan (`F18`)
- **Status:** Accepted (2026-12-18)
- **Konteks:** Berkas `.docx` adalah arsip ZIP yang rentan terhadap *zip bomb*, sedangkan PDF hasil pindaian (*scanned image*) tidak memiliki lapisan teks sementara OCR offline tidak dipasang. Selain itu, direktori `data/` asli tidak boleh dimodifikasi (`data/SHA256SUMS`).
- **Keputusan:** Membaca dokumen tambahan dari folder overlay `var/inbox/` (gitignored) menggunakan `src/assistant/parsers.py` (`pypdf` + `python-docx`) dengan batas ukuran berkas terkompresi, pemeriksaan total `ZipInfo.file_size` & jumlah entri *sebelum* ekstraksi `.docx`, batas jumlah halaman & waktu baca PDF, pelaporan status eksplisit `"tidak_ada_teks_ekstrak"` untuk PDF hasil scan (tidak diam-diam mengindeks teks kosong), sanitasi penuh lewat `sanitizer.py`, serta status awal `perlu_review`.
- **Alasan:** Mendukung format dokumen kantor nyata secara offline dengan pagar keamanan terukur tanpa menyentuh paket data soal.
