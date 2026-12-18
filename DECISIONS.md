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

## ADR-009: Perbaikan Chunking Berkonteks Heading Tanpa Kebocoran Set Evaluasi `held_out` (`F14`)
- **Status:** Accepted (2026-12-18)
- **Konteks:** Pada evaluasi `F12`, memo pendek satu kalimat seperti `D04_memo.md` (*"Pengumpulan bukti paling lambat akhir triwulan."*) kehilangan konteks judul dokumen (`# D04 Memo koordinasi`) saat dipecah menjadi chunk terpisah, sehingga skor `bge-m3` jatuh di bawah ambang `tau_dense` (`HELD-07`/`HELD-08`), dan pertanyaan multi-pedoman (`HELD-01`/`HELD-06`) terkadang hanya mengutip satu sumber.
- **Keputusan:** Memperbaiki representasi chunk secara arsitektural (menyertakan heading/judul dokumen ke `embed_text` dan token BM25 pada chunk pendek, serta memperjelas aturan sitasi multi-dokumen di `prompting.py`), lalu menjalankan kalibrasi ulang **hanya** terhadap 6 soal `calibration` (`held_out_touched: false`) sebelum mengevaluasi 14 soal `held_out`. Berkas asli di `data/` tetap tidak boleh disentuh (`data/SHA256SUMS`).
- **Alasan:** Menyelesaikan akar masalah retrieval pada memo pendek secara prinsipil tanpa melanggar integritas pemisahan *calibration vs held-out*.

## ADR-010: Ekstraksi Teks Offline `.pdf` & `.docx` dengan Karantina `perlu_review` (`F15`)
- **Status:** Accepted (2026-12-18)
- **Konteks:** Kantor konsultan 30 orang di dunia nyata sering menerima surat edaran atau pedoman baru dalam format `.pdf` dan `.docx`, bukan hanya `.md`/`.txt`.
- **Keputusan:** Menambahkan modul `src/assistant/parsers.py` menggunakan pustaka Python murni terpin (`pypdf` dan `python-docx`) dengan batas ukuran berkas, tanpa eksekusi makro/referensi eksternal, melewati seluruh pipeline `sanitizer.py` + `xml_escape`, dan otomatis diberi status `perlu_review` (dikarantina dari pencarian umum `include_review=False` sampai disetujui di `config/documents_manifest.yaml`).
- **Alasan:** Memperluas kemampuan demo wawancara saat penguji menambahkan dokumen PDF/Word baru secara offline tanpa membuka celah *prompt injection* atau DoS memori.

## ADR-011: Two-Phase Guarded SSE Streaming, Uji Beban 30 Pengguna, & Verifikasi Browser Playwright (`F16`–`F17`)
- **Status:** Accepted (2026-12-18)
- **Konteks:** (1) Klaim kapasitas untuk kantor 30 orang memerlukan bukti uji beban konkuren nyata (`reports/load_test.json`), bukan sekadar estimasi teoritis. (2) Menambahkan SSE streaming di UI `:8001` tidak boleh melompati validasi `guard.py` (jangan sampai sitasi palsu atau angka halusinasi terlanjur dianggap sah oleh pengguna). (3) UI yang telah dirombak perlu diverifikasi di mesin browser Chromium sungguhan secara offline.
- **Keputusan:**
  - `F16`: Membuat `scripts/load_test.py` untuk menguji 30 permintaan konkuren campuran terhadap stack aktif, memverifikasi antrean terbatas (`429 + Retry-After`) dan pelepasan slot kembali ke `0`.
  - `F17`: Menambahkan `POST /api/ask/stream` dengan protokol *two-phase guarded SSE* (`stage`/`draft` → event akhir `final` yang sudah diverifikasi `guard.py` dan mengganti draf menjadi `"tidak tahu"` bila gagal validasi), mempertahankan `POST /api/ask` non-streaming untuk CLI/evaluasi, serta menambahkan tes E2E Playwright headless (`0` console error, `0` request jaringan eksternal).
- **Alasan:** Menghadirkan responsivitas streaming kelas produksi di UI tanpa mengorbankan jaminan deterministik `guard.py` maupun disiplin 100% *air-gapped*.
