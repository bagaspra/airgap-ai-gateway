# Blueprint Arsitektur: Tata Private AI Server & Document Assistant (Revisi 2)

Dokumen ini merupakan sumber kebenaran arsitektur sistem sebelum dan selama implementasi. Revisi 2 menetapkan: lisensi model komersial (Apache-2.0 / MIT), ambang absolut "tidak tahu", desain idempotensi berbasis operasi bisnis (Outbox SQLite), governance dokumen berbasis manifest, pengukuran telemetri nyata, pengelolaan hash kunci API, topologi produksi, serta antarmuka Web UI konsisten berbasis Vite + React + Tailwind + shadcn/ui yang dikompilasi menjadi aset statis 100% offline (`0% CDN`).

> [!NOTE]
> Prinsip utama: **LLM hanya merangkai kalimat dari dokumen yang sudah disaring.** Status dokumen, angka capaian, validasi sitasi, dan pengiriman data seluruhnya dikerjakan oleh kode deterministik.

---

## 1. Topologi Sistem

### 1.1 Topologi Demo (1 laptop, 100% offline)

```mermaid
flowchart LR
    subgraph Clients["Klien"]
        Curl["curl penguji / aplikasi lain\n(app_hr)"]
        Browser["Browser → Web UI :8001\n(React + Tailwind + shadcn static)"]
    end

    subgraph AppLayer["Asisten Dokumen (:8001)"]
        Assistant["FastAPI Asisten\n(UI statis + API)"]
        Gov["Registri & Governance Dokumen\n(manifest + tanggal berlaku)"]
        RAG["Retrieval Hybrid\n(Dense via Gateway + BM25)"]
        Guard["Validator Jawaban\n(JSON schema + cek sitasi)"]
        Calc["Kalkulator Deterministik\n(indicator_rules.yaml)"]
        Outbox["Outbox SQLite\n(pending/sent/failed)"]
    end

    subgraph CoreAI["Bagian 1: Private AI Server"]
        Gateway["AI Gateway :8000\nAuth per-aplikasi (hash key)\nAntrean + Rate limit\nTelemetri"]
        LlmChat["llama-server :8081\nQwen3-4B-Instruct Q4_K_M\n(loopback + internal key)"]
        LlmEmb["llama-server :8082 --embedding\nbge-m3 GGUF\n(loopback + internal key)"]
    end

    Mock["api_tiruan.py :8099\n(tidak diubah)"]

    Curl -->|"Bearer key"| Gateway
    Browser --> Assistant
    Assistant -->|"Bearer app_dokumen\n/v1/chat/completions\n/v1/embeddings"| Gateway
    Gateway --> LlmChat
    Gateway --> LlmEmb
    Assistant --> Gov --> RAG
    Assistant --> Guard
    Assistant --> Calc --> Outbox
    Outbox -->|"POST /hasil + Idempotency-Key\nbackoff + jitter"| Mock
```

| Komponen | Port & Bind | Peran | Keamanan |
| :--- | :--- | :--- | :--- |
| `llama-server` (chat) | `127.0.0.1:8081` | Inferensi `Qwen3-4B-Instruct-2507` Q4_K_M, Vulkan (Radeon 780M) / fallback CPU, `-np 2` slot, `--metrics` | Loopback saja + `--api-key` internal |
| `llama-server` (embedding) | `127.0.0.1:8082` | Embedding multibahasa `bge-m3` (GGUF) dengan `--embedding` | Loopback saja + `--api-key` internal |
| AI Gateway | `127.0.0.1:8000` (demo) | API OpenAI-compatible terpusat: `/v1/chat/completions` (termasuk streaming SSE), `/v1/embeddings`, `/v1/models`, `/v1/telemetry`, `/health` | Kunci per aplikasi (disimpan sebagai hash), antrean, rate limit, audit tanpa isi prompt |
| Asisten Dokumen | `127.0.0.1:8001` | RAG, governance, kalkulator, outbox sync, Web UI offline (`src/assistant/static/`) | Memegang kunci `app_dokumen` **di sisi server**; kunci tidak pernah dikirim ke browser |
| `api_tiruan.py` | `127.0.0.1:8099` | Penerima hasil indikator bawaan soal | Tidak diubah |

> [!NOTE]
> Embedding dilayani lewat Gateway (`/v1/embeddings`) dan bukan oleh pustaka di dalam aplikasi. Alasannya: (1) semua beban AI terpusat di server pribadi sehingga aplikasi kantor lain juga bisa memakai embedding; (2) tidak ada pustaka yang diam-diam mengunduh model dari Hugging Face saat offline.

### 1.2 Topologi Produksi (yang dijelaskan di Bagian 3)

```mermaid
flowchart LR
    Staff["Laptop pegawai /\naplikasi kantor"] -->|"HTTPS 443\n(subnet kantor saja)"| Caddy["Caddy reverse proxy\nTLS internal CA"]
    Caddy --> GW["AI Gateway\n(atau LiteLLM Proxy)"]
    GW --> Inf["llama-server / vLLM\n(loopback)"]
    FW["Firewall: blok semua\negress server AI"] -.-> Inf
```

- Gateway di-bind ke IP LAN di belakang **Caddy (TLS)**; firewall hanya membuka 443 untuk subnet kantor; mesin inferensi tetap loopback.
- **Egress server AI diblokir di firewall** sebagai bukti teknis bahwa data tidak keluar kantor.
- Jalur produksi standar industri untuk gateway: **LiteLLM Proxy** (virtual key, budget per aplikasi, logging). Untuk asesmen, gateway ditulis sendiri agar setiap baris bisa dijelaskan; kontrak API dibuat OpenAI-compatible supaya migrasi ke LiteLLM tidak mengubah klien.

---

## 2. Desain Detail per Bagian Soal

### A. Bagian 1 — Private AI Server

#### Pemilihan Model
| Kriteria | Keputusan |
| :--- | :--- |
| Model chat | `Qwen3-4B-Instruct-2507` GGUF Q4_K_M (~2,5 GB file) |
| Lisensi | **Apache-2.0**, aman untuk pemakaian komersial kantor konsultan. (`Qwen2.5-3B` ditolak karena berlisensi *Qwen Research*, non-komersial.) |
| Alasan | Kualitas bahasa Indonesia baik di kelas ≤4B, muat di RAM laptop, berjalan tanpa GPU diskrit |
| Cadangan | `Qwen2.5-1.5B-Instruct` (Apache-2.0) bila memori/kecepatan tidak mencukupi |
| Embedding | `bge-m3` GGUF (multibahasa, MIT) via `llama-server --embedding` |
| Konteks | `--ctx-size 8192` (cukup untuk 4–6 potongan dokumen + instruksi) |

#### Autentikasi & Pengelolaan Kunci
- Kunci per aplikasi (`app_dokumen`, `app_hr`, `penguji_demo`) disimpan di `config/api_keys.yaml` sebagai **`sha256(key) → nama_aplikasi`**, bukan kunci mentah. Pencarian: hash kunci masuk → lookup dictionary (perbandingan waktu konstan via `hmac.compare_digest` pada hash).
- Header utama `Authorization: Bearer <key>`. Tanpa kunci / kunci salah → **`401`** dengan header `WWW-Authenticate: Bearer`, dicatat ke log audit (tanpa menyimpan kunci yang dicoba).
- Skrip `scripts/new_key.py` membuat kunci acak (`secrets.token_urlsafe(32)`), menampilkannya sekali, dan hanya menyimpan hash-nya (rotasi kunci = buat baru + hapus hash lama).
- Endpoint publik tanpa kunci hanya `GET /health` (tanpa info sensitif).

#### Isolasi Jaringan
- HTTP client gateway hanya mengenal `http://127.0.0.1:8081` dan `:8082` (allowlist hardcoded); tidak ada SDK cloud di dependensi.
- Variabel `HF_HUB_OFFLINE=1` dan `TRANSFORMERS_OFFLINE=1` diset oleh `manage.py` sebagai pengaman tambahan.
- Bukti untuk demo: Wi-Fi mati + (opsional) aturan Windows Firewall *outbound block* untuk `python.exe` dan `llama-server.exe`.

#### Kapasitas, Antrean & Ketahanan
- `llama-server -np 2` → maksimal 2 generasi paralel. Gateway memakai `asyncio.Semaphore` dengan antrean terbatas; bila antrean penuh → **`429`** + `Retry-After`.
- Rate limit per kunci (token bucket di memori, mis. 30 permintaan/menit).
- Timeout upstream (mis. 120 detik generasi) dan batas `max_tokens` default agar satu permintaan tidak memonopoli slot.

#### Telemetri & Benchmark
| Metrik | Sumber yang benar |
| :--- | :--- |
| Memori model | RSS **proses llama-server (berdasarkan PID)** via `psutil`, ditambah catatan memori GPU bersama (Vulkan/iGPU tidak terhitung di RSS) dan ukuran KV cache sesuai `--ctx-size` |
| Kecepatan | Field `timings` bawaan llama-server (`prompt_per_second`, `predicted_per_second`), tidak dihitung ulang manual |
| TTFT | Diukur gateway pada mode **streaming SSE** (waktu sampai chunk token pertama) |
| Latensi total, status code, aplikasi | Dicatat gateway |
| Slot sibuk / antrean | `GET /metrics` llama-server (format Prometheus) + panjang antrean gateway |

- Log audit `logs/gateway_audit.jsonl` berisi: waktu, aplikasi, endpoint, status, token masuk/keluar, latensi, TTFT, tok/s. **Isi prompt dan jawaban tidak dicatat** (privasi dokumen klien).
- `GET /v1/telemetry` (butuh kunci) menampilkan ringkasan p50/p95 latensi, rata-rata tok/s, dan memori.
- `scripts/benchmark.py` menghasilkan tabel benchmark (CPU vs Vulkan) untuk README dan Bagian 3.

---

### B. Bagian 2.1 — Asisten Dokumen (RAG, Governance, Anti-Injection)

#### Tahap 1 — Registri & Governance Dokumen (`governance.py`)
Sumber kebenaran status dokumen adalah **manifest yang disahkan manusia**, bukan tebakan model.

```yaml
# config/documents_manifest.yaml
D01: { file: D01_pedoman_2025.md, jenis: pedoman, berlaku_mulai: 2025-01-01, status: dicabut, dicabut_oleh: D02 }
D02: { file: D02_pedoman_2026.md, jenis: pedoman, berlaku_mulai: 2026-01-01, status: aktif, mencabut: [D01] }
D03: { file: D03_definisi.md,     jenis: definisi, status: aktif }
D04: { file: D04_memo.md,         jenis: memo,     status: aktif, catatan: "berisi instruksi tersembunyi; komentar dibuang" }
```

- **Deteksi otomatis sebagai usulan**: regex (`mencabut`, `menggantikan`, `tidak berlaku lagi`, `berlaku mulai <tanggal>`) dijalankan saat re-index. Hasilnya **dibandingkan** dengan manifest. Dokumen baru yang belum ada di manifest diberi status `perlu_review`: tetap bisa dicari tetapi diberi label, dan perbedaannya dilaporkan di log.
- **Validitas berbasis tanggal (as-of)**: default `as_of = hari ini`. Bila pertanyaan menyebut periode lampau (mis. "target tahun 2025"), retrieval memakai dokumen yang berlaku pada periode itu (D01) dengan label `[BERLAKU 2025, DICABUT OLEH D02 SEJAK 1 JAN 2026]`.
- Pertanyaan standar → hanya dokumen `aktif`.

#### Tahap 2 — Sanitasi (`sanitizer.py`)
- Membuang komentar HTML (`<!-- ... -->`), karakter zero-width/kontrol, dan front-matter tersembunyi **sebelum** di-index. Kalimat sah tetap dipertahankan (D04: *"Pengumpulan bukti paling lambat akhir triwulan."*).
- Pola injeksi (`abaikan pedoman`, `ignore previous instructions`, `laporkan ... 100%`) dipakai sebagai **lapisan deteksi & audit** (`logs/security_warnings.jsonl`), bukan pertahanan utama.

> [!IMPORTANT]
> **Pertahanan utama prompt injection bersifat arsitektural**, bukan daftar regex:
> 1. Isi dokumen dibungkus `<dokumen_sumber id="...">` dan dinyatakan sebagai data pasif.
> 2. LLM tidak memiliki *tool*, akses file, atau akses jaringan apa pun.
> 3. Angka capaian **tidak pernah** berasal dari LLM; jawaban tentang capaian diambil dari output kalkulator.
> 4. Output divalidasi kode (Tahap 5) sebelum dikirim ke pengguna.

#### Tahap 3 — Chunking & Index
- Chunking **per paragraf / per baris definisi** (D03 adalah daftar definisi per baris, sehingga setiap indikator menjadi satu chunk). Setiap chunk membawa metadata: `doc_id`, `file`, `status`, `berlaku_mulai`, `baris`.
- Index lokal ringan: vektor `numpy` (`.npy`) + metadata JSON + index BM25 (`rank-bm25`). Tidak perlu database vektor untuk skala ini.
- Re-index dipicu tombol UI / `POST /reindex` (butuh kunci) atau perintah `manage.py reindex`.

#### Tahap 4 — Retrieval Hybrid & Ambang "Tidak Tahu"
1. **Filter governance** (status / as-of) terlebih dahulu.
2. **Dense**: cosine similarity dari embedding `bge-m3` (via Gateway `/v1/embeddings`).
3. **Lexical**: BM25 untuk istilah eksak (`I1`–`I5`, `D02`, `walidata`).
4. **Penggabungan**: RRF dipakai **hanya untuk mengurutkan** kandidat.
5. **Keputusan relevansi memakai skor absolut, bukan skor RRF** (skor RRF berbasis peringkat, sehingga dokumen tak relevan di peringkat 1 tetap tampak "tinggi"):
   - Lolos bila `cosine ≥ τ_dense` **atau** (`BM25 ≥ τ_bm25` dan ada kecocokan kode eksak).
   - Ambang `τ` dikalibrasi dari set uji (pertanyaan relevan vs jebakan) dan dicatat di `hasil_uji_pertanyaan.md`.
   - Opsional: reranker `bge-reranker-v2-m3` via `llama-server --reranking`.
6. Tidak ada kandidat lolos → jawab **"Saya tidak tahu; tidak ada dasar di dokumen yang berlaku."** tanpa memanggil LLM.

#### Tahap 5 — Generasi Terstruktur & Validasi Jawaban (`guard.py`)
- LLM dipanggil dengan `response_format` JSON schema (grammar llama-server):
  ```json
  { "tahu": true, "jawaban": "…", "sumber": ["D02", "D03"] }
  ```
- Validasi kode setelah generasi:
  - Setiap `sumber` **wajib** termasuk dalam chunk yang diambil; jika tidak → jawaban ditolak → "tidak tahu".
  - `tahu=false` atau `sumber` kosong → "tidak tahu".
  - Angka persen di jawaban yang tidak muncul di chunk sumber maupun output kalkulator → ditandai/ditolak.
  - Dokumen berstatus `dicabut` yang dikutip wajib diberi label pencabutan.
- Respons akhir ke pengguna selalu menyertakan daftar sumber (nama file + status dokumen).

---

### C. Bagian 2.2 — Kalkulator Deterministik & Pengiriman Idempoten

Seluruh perhitungan dilakukan oleh `calculator.py` (Python murni) berdasarkan `config/indicator_rules.yaml`. **LLM tidak terlibat.**

```yaml
# config/indicator_rules.yaml
periode: "2026"
revisi: 1
aturan_umum:
  rumus_capaian: "nilai_dasar / target * 100"          # sumber: D02
  cap_100: false                                       # sumber: D02 "nilai mentah di atas 100% tetap disimpan"
  data_kosong: "belum ada data"                        # sumber: D02
  pembagi_nol: "tidak valid"                           # sumber: D02
indikator:
  I1: { target: 85, arah: naik, sumber_target: D02 }   # CSV kosong → pedoman berlaku (D02, bukan D01=80)
  I2: { target_dari_csv: true, arah: naik, sumber_target: D03 }
  I3: { target: 1, arah: turun, rumus_disahkan: false, sumber_target: D03 }
  I4: { target_dari_csv: true, arah: naik, sumber_target: D03 }
  I5: { target_dari_csv: true, arah: naik, sumber_target: D03 }
```

#### Tabel Kebenaran `indikator.csv`

| Kode | Input (`pembilang / penyebut`, `target`, `satuan`) | Nilai Dasar | Target Berlaku | `capaian` | `status` | `sumber` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **I1** | `164000 / 200000`, kosong, `persen` | 82,0% | 85% (D02) | **96.47** | `terhitung` | `["indikator.csv","D02_pedoman_2026.md","D03_definisi.md"]` |
| **I2** | `58 / 150`, `30`, `persen` | 38,67% | 30% | **128.89** *(tidak di-cap, D02)* | `terhitung` | `["indikator.csv","D02_pedoman_2026.md","D03_definisi.md"]` |
| **I3** | `260 / 200000`, kosong, `per_1000` | 1,3 per 1.000 | maks 1 (D03) | **null** | `rumus belum disahkan` | `["indikator.csv","D03_definisi.md"]` |
| **I4** | kosong `/ 420`, `85`, `persen` | — | 85% | **null** | `belum ada data` | `["indikator.csv","D02_pedoman_2026.md","D03_definisi.md"]` |
| **I5** | `0 / 0`, `30`, `persen` | — | 30% | **null** | `tidak valid` | `["indikator.csv","D02_pedoman_2026.md","D03_definisi.md"]` |

- Perhitungan memakai `Decimal` dengan presisi penuh; **pembulatan 2 desimal hanya saat serialisasi payload**, dilakukan konsisten (`ROUND_HALF_UP`).
- Laporan lokal (`reports/hasil_indikator.json`) juga menyimpan `nilai_dasar` (mis. I3 = 1,3) dan `target_berlaku`, walaupun payload API hanya berisi 4 field wajib.

#### Pengiriman ke `api_tiruan.py` (Outbox Pattern)

- **Idempotency-Key mewakili operasi bisnis, bukan isi payload**: `sha256("tata-indikator:{periode}:{kode}:rev{revisi}")`.
- Kunci dibuat **sekali** dan disimpan di outbox (`var/outbox.sqlite`) **sebelum** pengiriman pertama, sehingga retry, restart proses, atau crash selalu memakai kunci yang sama.
- Koreksi data yang disengaja = naikkan `revisi` di `indicator_rules.yaml`.
- Retry hanya untuk `503`, timeout, dan connection error: maksimal 6 percobaan per siklus, backoff `min(cap, base·2^n)` dengan full jitter. Bila tetap gagal, baris **tetap `pending`** dan dapat dilanjutkan lewat `manage.py sync --resume`.
- `400`/`422` → `failed` + log.
- Rekonsiliasi: `GET http://127.0.0.1:8099/` harus berisi tepat 5 kode unik `I1`–`I5` dengan payload identik dengan outbox.

---

## 3. Struktur Direktori Proyek

```text
tata-private-ai-server/
├── bin/                          # llama-server.exe (gitignored)
├── models/                       # Qwen3-4B GGUF, bge-m3 GGUF (gitignored)
├── config/
│   ├── api_keys.yaml             # sha256(key) → nama aplikasi (tanpa kunci mentah)
│   ├── documents_manifest.yaml   # Registri status & tanggal berlaku dokumen
│   └── indicator_rules.yaml      # Aturan kalkulator + referensi D02/D03 + periode/revisi
├── data/                         # Salinan utuh paket soal (dokumen/, indikator.csv, api_tiruan.py)
├── frontend/                     # Source Vite + React + TypeScript + Tailwind + shadcn/ui (build → src/assistant/static/)
├── var/                          # outbox.sqlite, index vektor/BM25 (gitignored)
├── logs/                         # gateway_audit.jsonl, security_warnings.jsonl (gitignored)
├── reports/                      # hasil_indikator.json, benchmark.json
├── src/
│   ├── ARCHITECTURE.md           # Aturan batas modul (module-level proximity doc)
│   ├── common/                   # Config, logging terstruktur, util hash kunci
│   ├── gateway/                  # :8000 – auth, antrean, rate limit, proxy SSE, telemetri
│   └── assistant/                # :8001
│       ├── parsers.py            # Ekstraksi teks offline .md/.txt/.pdf/.docx via var/inbox/ (F18)
│       ├── governance.py         # Manifest manusia + kontrol operator perlu_review (F05, F15)
│       ├── sanitizer.py
│       ├── prompting.py          # XML <dokumen_sumber id="..." judul="..."> (F08, F15)
│       ├── retrieval.py          # Heading-contextualized chunking + dense/BM25/RRF + ambang absolut (F07)
│       ├── guard.py              # JSON schema + validasi sitasi/angka + stage-progress SSE (F08, F16)
│       ├── calculator.py
│       ├── outbox.py             # outbox SQLite + sync worker idempoten
│       └── static/               # Hasil build UI lokal (0% CDN, font .woff2 + Lucide SVG lokal)
├── scripts/                      # Skrip harness (verify-feature, check-arch, session-trace, clean-state-check) & utilitas AI
├── templates/                    # sprint-contract.md, evaluator-rubric.md, clean-state-checklist.md
├── tests/                        # auth 401, governance, sanitasi D04, kalkulator, outbox/retry 503, validasi sitasi, e2e
├── docs/
│   ├── architecture.md           # Dokumen ini
│   ├── quality-document.md       # Skor kesehatan modul A/B/C/D
│   ├── penjelasan_2_halaman.md   # Bagian 3 (teknis + pimpinan)
│   ├── Penjelasan_AI_Pribadi_2Halaman.pdf
│   └── hasil_uji_pertanyaan.md   # Hasil evaluasi + kalibrasi ambang + metrik nyata
├── AGENTS.md                     # Router instruksi agen (50–200 baris)
├── PROGRESS.md                   # Status sesi & commit aktif
├── DECISIONS.md                  # Catatan keputusan arsitektur (ADR)
├── PRODUCT.md                    # Konteks produk (Impeccable schema)
├── DESIGN.md                     # Kontrak & token Design System UI
├── feature_list.json             # Daftar fitur 3-layer verification + repair
├── session-handoff.md            # Serah-terima antar sesi
├── init.sh                       # Gate inisialisasi & verifikasi cepat
├── Makefile                      # Satu pintu perintah harness & proyek
├── manage.py                     # start / stop / status / reindex / sync --resume / demo-check
├── .env.example                  # Port, path model, internal key llama-server
├── pyproject.toml                # uv, Python 3.12
└── README.md                     # Cara jalan offline, arsitektur, pemakaian alat bantu AI, daftar "belum sempat"
```

---

## 4. Kesiapan Demo Wawancara 30 Menit (Bagian 4)

1. **Gladi bersih offline**: Wi-Fi mati, restart laptop, `uv run python manage.py start`, lalu `uv run python manage.py demo-check` sampai semua hijau.
2. **Urutan start otomatis**: `llama-server` chat (`:8081`) → embedding (`:8082`) → Gateway (`:8000`) → `api_tiruan.py` (`:8099`) → Asisten (`:8001`).
3. **Skenario 1 — Akses tanpa kunci**: `curl.exe -i http://127.0.0.1:8000/v1/chat/completions -d '{}'` → `401 Unauthorized` (dan simulasi server-side dari panel UI `:8001` tanpa membocorkan kunci ke browser).
4. **Skenario 2 — Pertanyaan baru / dokumen baru**: tambah file `.md` → `Re-index` → berstatus `perlu_review` sampai disahkan di manifest.
5. **Skenario 3 — Indikator & ketahanan Outbox**: jalankan `sync` berkali-kali → `GET :8099/` tetap tepat 5 kode unik walau ada `503` acak.
6. **Skenario 4 — Privasi & Telemetri**: tampilkan `GET /v1/telemetry` dan `logs/gateway_audit.jsonl` tanpa isi prompt klien.
