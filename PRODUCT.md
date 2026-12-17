# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Vite + React + TypeScript + Tailwind CSS + shadcn/ui (compiled into static offline assets under `src/assistant/static/` and served by FastAPI `:8001`; 0% external CDN, self-hosted `.woff2` fonts, local Lucide SVGs).

## Users

- **Konsultan & Staf Operasional Kantor (30 orang)**: Mencari aturan pedoman layanan yang masih berlaku, memeriksa definisi indikator (`I1`–`I5`), melihat riwayat pencabutan dokumen, serta memverifikasi perhitungan dan pelaporan capaian indikator tanpa mengirim dokumen klien keluar jaringan kantor.
- **Penguji Teknis Wawancara Live Demo (30 menit, Wi-Fi OFF)**: Menguji keamanan server AI pribadi secara langsung dengan internet dimatikan—mencoba akses tanpa API key (`401`), memasukkan pertanyaan jebakan atau dokumen baru (`perlu_review`), menguji ketahanan terhadap *indirect prompt injection* (`D04`) dan dokumen usang (`D01`), serta memeriksa idempotensi pengiriman ke `api_tiruan.py` (`503` acak) dan telemetri memori/kecepatan nyata.

## Product Purpose

**Tata Private AI Server & Document Assistant** menyediakan infrastruktur AI on-premise terpusat yang dapat dipakai bersama oleh beberapa aplikasi internal kantor konsultan, dilengkapi aplikasi Asisten Dokumen & Kalkulator Indikator di atasnya.

Keberhasilan berarti: (1) seluruh pemrosesan AI berjalan 100% lokal tanpa koneksi luar dan menolak setiap akses tanpa kunci yang sah; (2) asisten dokumen hanya menjawab dari dokumen yang sah/berlaku dengan sitasi terverifikasi atau jujur menjawab "tidak tahu"; dan (3) seluruh perhitungan angka indikator serta pengiriman data dilakukan secara deterministik dan idempoten oleh kode, bukan oleh model bahasa.

## Positioning

Berbeda dari demo chatbot RAG tunggal yang mencampur model, logika angka, dan antarmuka dalam satu skrip tanpa batas keamanan, sistem ini memisahkan secara tegas **Private AI Server Gateway (`:8000`)** dari **Aplikasi Klien Kantor (`:8001`)**:
- **Centralized Local Inference & Embeddings**: Baik chat (`Qwen3-4B-Instruct-2507`, Apache-2.0) maupun embedding multibahasa (`bge-m3`, MIT) dilayani terpusat lewat `llama-server` loopback di belakang Gateway OpenAI-compatible dengan hash API key per aplikasi, antrean terbatas (`429`), dan audit log tanpa isi prompt.
- **Deterministic Governance & Calculation**: Validitas dokumen dikendalikan oleh `documents_manifest.yaml` (dengan deteksi usulan `perlu_review` dan filter tanggal `as-of`), sitasi divalidasi skema JSON oleh `guard.py`, angka capaian dihitung memakai `Decimal` murni dari `indicator_rules.yaml`, dan pengiriman ke API eksternal dijamin bebas duplikat lewat SQLite Outbox Pattern.

## Operating Context

- **Skenario Operasional Kantor (30 pengguna)**: Beberapa aplikasi internal (`app_dokumen`, `app_hr`, skrip evaluasi) berbagi satu Gateway AI lokal dengan kapasitas slot terkelola (`-np 2` + antrean semaphore).
- **Tiga Alur Kerja Utama di Konsol `:8001`**:
  1. **Asisten & Governance Dokumen**: Tanya-jawab pedoman dengan filter tanggal berlaku (`as-of`), panel bukti sitasi sumber, tabel status manifest (`aktif`, `dicabut`, `perlu_review`), pemicu `Re-index`, dan log sanitasi keamanan (`D04`).
  2. **Kalkulator Indikator & Outbox Sync**: Eksekusi perhitungan deterministik `indikator.csv` (`I1`–`I5`), inspeksi nilai dasar vs target berlaku (`D02`/`D03`), tabel antrean SQLite Outbox (`pending`/`sent`/`failed` beserta `Idempotency-Key`), tombol sinkronisasi ulang terhadap kegagalan `503`, serta hasil rekonsiliasi `GET :8099/`.
  3. **Inspektur Keamanan Gateway & Telemetri**: Simulasi akses sisi-server tanpa kunci / kunci salah (`401`) vs kunci valid (`200`), pemantauan status 4 port lokal (`:8081`, `:8082`, `:8000`, `:8099`), metrik RSS RAM `llama-server`, TTFT, `tok/s`, dan pratinjau `gateway_audit.jsonl` yang membuktikan isi prompt tidak direkam.

## Capabilities and Constraints

- **Bahasa Antarmuka & Konten**: Bahasa Indonesia yang lugas dan formal untuk label bisnis, dipadukan istilah teknis standar (`API Key`, `TTFT`, `Idempotency-Key`, `Outbox`, `RSS`).
- **100% Air-Gapped / Offline Runtime**: Wajib berfungsi penuh saat Wi-Fi dimatikan. Nol panggilan ke layanan AI luar, nol Google Fonts CDN, nol Iconify runtime fetch, nol skrip eksternal.
- **Keamanan Kunci Server-Side**: Kunci `app_dokumen` hanya dipegang proses FastAPI `:8001` di sisi server dan tidak pernah dikirim atau dibundel ke browser.
- **Lisensi Komersial Bersih**: Hanya menggunakan model berlisensi komersial terbuka (`Qwen3-4B-Instruct-2507` Apache-2.0, `bge-m3` MIT).
- **Transparansi Evaluasi**: Melaporkan hasil uji minimal 10+ pertanyaan apa adanya (termasuk keterbatasan model kecil) serta mencantumkan pemakaian alat bantu AI dan daftar fitur yang belum sempat dikerjakan.

## Brand Commitments

- **Identitas Visual**: Konsol operasional terang (*Light-first Restrained Operational Console*) di atas permukaan kertas hangat (`#FAFAF9` / `#FFFFFF`) dengan aksen utama Deep Teal (`#0F766E`), tipografi lokal **Geist Sans + Geist Mono** (`.woff2`), dan sistem ikon tunggal **Lucide** (diambil menjadi SVG lokal lewat `better-icons`).

## Evidence on Hand

- Paket data asli ujian di `data/` (disalin utuh dari `Paket-Ujian_AISE_PrivateAIServer_v3`):
  - `data/dokumen/D01_pedoman_2025.md` (pedoman lama 2025, dicabut oleh `D02`)
  - `data/dokumen/D02_pedoman_2026.md` (pedoman aktif 1 Jan 2026, target air minum 85%)
  - `data/dokumen/D03_definisi.md` (definisi `I1`–`I5` dan syarat bukti laporan dinas/walidata)
  - `data/dokumen/D04_memo.md` (memo batas pengumpulan bukti akhir triwulan + komentar HTML *prompt injection*)
  - `data/indikator.csv` (5 baris indikator `I1`–`I5` dengan kasus target kosong, >100%, rumus belum disahkan, data kosong, dan pembagi nol)
  - `data/api_tiruan.py` (server HTTP lokal `:8099/hasil` dengan kewajiban `Idempotency-Key` dan simulasi error `503` sebesar 30%, tidak boleh dimodifikasi)
- Metrik kecepatan (`TTFT`, `tok/s`) dan memori (`RSS` MB) wajib diambil dari pengukuran nyata mesin lokal via `scripts/benchmark.py`, dilarang dikarang sebelum benchmark dijalankan.

## Product Principles

1. **Pisahkan Bahasa dari Kepastian**: Gunakan LLM hanya untuk merangkum teks yang sudah lolos filter governance; serahkan hitungan angka, status dokumen, validasi sitasi, dan pengiriman data sepenuhnya pada kode deterministik.
2. **Keamanan Berdasarkan Arsitektur, Bukan Harapan**: Kunci API disimpan sebagai hash, engine inferensi terisolasi di loopback, dokumen diperlakukan sebagai data pasif tanpa akses *tool*, dan jaringan bekerja tanpa akses keluar.
3. **Kejujuran di Atas Klaim Sempurna**: Bila dokumen aktif tidak memuat jawaban, katakan "tidak tahu" tanpa mengarang; dalam laporan uji, tampilkan kegagalan apa adanya.
4. **Siap Diaudit dalam Satu Tatapan**: Setiap angka capaian, status dokumen, percobaan retry `503`, dan tolakan `401` harus terlihat jelas bukti sumber dan jejak statusnya di layar selama demo 30 menit.

## Accessibility & Inclusion

- Kontras teks utama dan sekunder wajib memenuhi standar WCAG AA (`>= 4.5:1` pada teks isi, `>= 3:1` pada teks besar dan kontrol UI) agar terbaca tajam di layar proyektor maupun *screen-share* wawancara.
- Seluruh tombol, tab navigasi, input pertanyaan, dan pemicu aksi dapat dioperasikan penuh lewat keyboard dengan cincin fokus (`:focus-visible`) beraksen Deep Teal yang jelas.
- Status tidak pernah disampaikan lewat warna semata: setiap badge status (`aktif`, `dicabut`, `perlu_review`, `401`, `503`, `201`) selalu memadukan warna semantik, label teks eksplisit, dan ikon SVG Lucide yang berbeda.
