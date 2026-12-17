# Surface Brief: Operational Console (`:8001`)

- **Scope:** Single-page React/Tailwind/shadcn operational console served statically by FastAPI `:8001` (`frontend/` → `src/assistant/static/`).
- **Mode:** Operate
- **Audience:** Konsultan/staf kantor (30 orang) dan penguji wawancara live demo 30 menit dengan Wi-Fi dimatikan.
- **Primary Tasks:** (1) Tanya-jawab dokumen dengan filter `as-of`, bukti sitasi `guard.py`, dan registri governance (`D01` dicabut, `D04` disanitasi, dokumen baru `perlu_review`); (2) Hitung deterministik `indikator.csv` & sinkronisasi Outbox idempoten ke `api_tiruan.py` (`:8099`); (3) Uji penolakan `401` tanpa kunci pada Gateway `:8000` & inspeksi telemetri tanpa kebocoran isi prompt.

## Direction contract

THESIS: Konsol buku besar audit on-premise yang membuktikan pemisahan tegas antara bahasa LLM dan kepastian kode deterministik; menolak tampilan chatbot AI gelap bergaya gradien/kaca tanpa bukti sumber.
OWN-WORLD: Kertas hangat `#FAFAF9` dengan lembar kerja putih `#FFFFFF`, garis `1px` `#E7E5E4`, satu aksen otoritas Deep Teal `#0F766E`, angka tabular Geist Mono, ikon garis tunggal Lucide `1.75px`, dan tiga sinyal status tegas (Emerald `aktif`/`201`, Amber `perlu_review`/`503`, Crimson `dicabut`/`401`).
STORY: Penguji dan staf kantor langsung melihat keempat proses lokal hidup secara offline, membuktikan akses tanpa kunci ditolak `401`, mendapatkan jawaban pedoman dengan sitasi dokumen aktif yang terverifikasi (atau "tidak tahu"), serta mengaudit lima baris indikator hingga tersimpan tepat lima entri unik di `:8099`.
FIRST VIEWPORT: Top bar `52px` menampilkan status live `:8081`, `:8082`, `:8000`, `:8099` dan badge `OFFLINE`; rail kiri `248px` memuat 3 ruang kerja; area utama membuka ruang *Asisten & Governance Dokumen* terbelah dua—kolom tanya-jawab dengan pemilih tanggal `as-of` dan tombol primer `Tanya Dokumen` di kiri, serta panel *Bukti Sitasi & Registri Manifest (`D01`–`D04` + tombol `Re-index`)* di kanan.
FORM: Audited Ledger App Shell with Split Evidence Inspector; `seed: none (pinned)` "Light-first Restrained Operational Console — Warm Paper & Deep Teal (#0F766E di atas permukaan #FAFAF9 / #FFFFFF, teks #09090B), Geist Sans + Geist Mono (.woff2 lokal), ikon SVG lokal Lucide".
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
