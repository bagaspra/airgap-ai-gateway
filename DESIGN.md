---
name: Tata Private AI Server Console
description: Light-first Apple Fluid Interface & translucent material operational console for on-premise enterprise AI.
colors:
  deep-teal: "#0F766E"
  deep-teal-hover: "#115E59"
  teal-wash: "#F0FDFA"
  teal-border: "#99F6E4"
  warm-paper: "#F5F5F7"
  pure-sheet: "#FFFFFF"
  stone-panel: "#F2F2F7"
  ledger-border: "rgba(0, 0, 0, 0.08)"
  ledger-border-strong: "rgba(0, 0, 0, 0.14)"
  obsidian-ink: "#09090B"
  slate-secondary: "#57534E"
  muted-stone: "#78716C"
  status-active-fg: "#15803D"
  status-active-bg: "#DCFCE7"
  status-active-border: "#86EFAC"
  status-review-fg: "#B45309"
  status-review-bg: "#FEF3C7"
  status-review-border: "#FCD34D"
  status-revoked-fg: "#BE123C"
  status-revoked-bg: "#FFE4E6"
  status-revoked-border: "#FDA4AF"
typography:
  display:
    fontFamily: "'Geist Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "1.5rem"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "'Geist Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "1.125rem"
    fontWeight: 600
    lineHeight: 1.35
    letterSpacing: "-0.015em"
  title:
    fontFamily: "'Geist Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "-0.01em"
  body:
    fontFamily: "'Geist Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.6
    letterSpacing: "0em"
  label:
    fontFamily: "'Geist Mono', ui-monospace, 'Cascadia Code', Consolas, monospace"
    fontSize: "0.75rem"
    fontWeight: 500
    lineHeight: 1.4
    letterSpacing: "0.01em"
rounded:
  xs: "4px"
  sm: "6px"
  md: "8px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.deep-teal}"
    textColor: "{colors.pure-sheet}"
    typography: "{typography.title}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.deep-teal-hover}"
  button-secondary:
    backgroundColor: "{colors.pure-sheet}"
    textColor: "{colors.obsidian-ink}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "8px 14px"
    height: "36px"
  chip-active:
    backgroundColor: "{colors.status-active-bg}"
    textColor: "{colors.status-active-fg}"
    typography: "{typography.label}"
    rounded: "{rounded.xs}"
    padding: "2px 8px"
  chip-review:
    backgroundColor: "{colors.status-review-bg}"
    textColor: "{colors.status-review-fg}"
    typography: "{typography.label}"
    rounded: "{rounded.xs}"
    padding: "2px 8px"
  chip-revoked:
    backgroundColor: "{colors.status-revoked-bg}"
    textColor: "{colors.status-revoked-fg}"
    typography: "{typography.label}"
    rounded: "{rounded.xs}"
    padding: "2px 8px"
  card-sheet:
    backgroundColor: "{colors.pure-sheet}"
    textColor: "{colors.obsidian-ink}"
    rounded: "{rounded.md}"
    padding: "20px"
  input-field:
    backgroundColor: "{colors.pure-sheet}"
    textColor: "{colors.obsidian-ink}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "8px 12px"
    height: "38px"
---

# Design System: Tata Private AI Server Console

## Overview

**Creative North Star: "Apple Fluid Audited Console"**

Antarmuka ini memadukan kejelasan **buku besar audit** dengan prinsip **Apple Designing Fluid Interfaces** (*Response, Interruptibility, Translucent Materials, Optical Typography, & Restraint*):
- **Translucent Floating Chrome:** Toolbar atas (`52px`) dan sidebar menggunakan material kaca tembus cahaya (`backdrop-filter: blur(20px) saturate(180%)`) dengan tepi spekular halus, sementara konten menggulir mulus di bawahnya.
- **Critically Damped Springs (`damping 1.0`, `bounce 0`, `response 0.35s`):** Transisi tab segmented control, panel kutipan yang mengembang, dan *drawer* mobile menggunakan pegas yang dapat diinterupsi kapan saja (*interruptible*), dengan umpan balik *pointer-down* instan (`scale(0.97)` dalam `100ms`).
- **1:1 Direct Manipulation & Rubber-Banding:** *Drawer* navigasi mobile mendukung geser jari/pointer 1:1 (`setPointerCapture`), proyeksi momentum (`project(v, 0.998)`), dan *rubber-banding* di batas tepi.
- **Aksesibilitas Tiga Sinyal:** Mendukung `prefers-reduced-motion`, `prefers-reduced-transparency`, dan `prefers-contrast: more` secara penuh.

Setiap layar mengutamakan keterbacaan instan di proyektor ruang rapat maupun layar *screen-share*. Ketika dokumen sudah dicabut (`D01`), mengandung komentar injeksi yang disanitasi (`D04`), ditolak `401 Unauthorized`, atau sedang di-retry akibat `503`, status tersebut langsung berbicara melalui kontras warna semantik, label eksplisit, dan ikon garis yang konsisten tanpa efek dekoratif berlebihan.

**Key Characteristics:**
- **Light-First High-Clarity Surfaces:** Kanvas kertas hangat (`#FAFAF9`) yang membingkai lembar kerja putih bersih (`#FFFFFF`) dengan kontras teks utama di atas `15:1`.
- **Single Authoritative Accent:** Deep Teal (`#0F766E`) hanya digunakan untuk aksi utama, rute aktif, dan cincin fokus keyboard.
- **Audit-Grade Tabular Precision:** Seluruh angka indikator (`96.47%`, `128.89%`), kode HTTP (`401`, `503`, `201`), latensi (`ms`, `tok/s`), dan potongan hash `Idempotency-Key` menggunakan **Geist Mono** dengan `tabular-nums`.
- **100% Air-Gapped Asset Discipline:** Seluruh berkas font `.woff2` dan ikon SVG **Lucide** (melalui `better-icons`) dibundel lokal tanpa satu pun permintaan CDN eksternal.

## Colors

Palet menggunakan strategi *Restrained*: warna netral batu hangat mendominasi 90% ruang layar sehingga aksen Deep Teal dan tiga warna sinyal semantik langsung menarik mata pada keputusan penting.

### Primary
- **Deep Teal** (`#0F766E`): Warna otoritas utama untuk tombol aksi primer (`Kirim Pertanyaan`, `Hitung & Sinkronkan`, `Re-index`), indikator menu aktif di sidebar, dan cincin fokus `:focus-visible`.
- **Deep Teal Hover** (`#115E59`): Status tekan dan *hover* pada tombol primer.
- **Teal Wash** (`#F0FDFA`) & **Teal Border** (`#99F6E4`): Latar lembut untuk item navigasi terpilih dan kotak kutipan dokumen aktif yang sedang diinspeksi.

### Secondary
- **Active Emerald** (`#15803D` di atas `#DCFCE7`, border `#86EFAC`): Menandai dokumen berstatus `aktif` (`D02`, `D03`, `D04`), port layanan lokal yang sehat, respons sukses `200`/`201`, dan baris Outbox `sent`.
- **Review Amber** (`#B45309` di atas `#FEF3C7`, border `#FCD34D`): Menandai dokumen baru berstatus `perlu_review`, indikator `belum ada data` / `rumus belum disahkan`, peringatan sanitasi komentar HTML (`D04`), serta percobaan retry `503` / Outbox `pending`.

### Tertiary
- **Revoked Crimson** (`#BE123C` di atas `#FFE4E6`, border `#FDA4AF`): Menandai dokumen berstatus `dicabut` (`D01`), indikator `tidak valid` (pembagi nol `I5`), penolakan autentikasi `401 Unauthorized`, antrean penuh `429`, dan Outbox `failed`.

### Neutral
- **Warm Paper** (`#FAFAF9`): Latar belakang utama aplikasi (`--background`) dan bilah samping agar mata tidak cepat lelah.
- **Pure Sheet** (`#FFFFFF`): Permukaan kartu kerja, tabel indikator, area percakapan, dan panel drawer sitasi (`--card`).
- **Stone Panel** (`#F5F5F4`): Header tabel, blok kode JSON/curl, dan permukaan sekunder non-aktif (`--muted`).
- **Ledger Border** (`#E7E5E4`) & **Ledger Border Strong** (`#D6D3D1`): Garis pemisah struktural `1px` antar panel, baris tabel, dan border input (`--border`).
- **Obsidian Ink** (`#09090B`): Teks utama, judul halaman, dan angka capaian (`--foreground`).
- **Slate Secondary** (`#57534E`) & **Muted Stone** (`#78716C`): Metadata sekunder, keterangan waktu, dan teks placeholder (`--muted-foreground`, kontras tetap `>= 4.6:1` di atas putih).

### Named Rules
**The One Voice Accent Rule.** Deep Teal hanya boleh menempati maksimal 10% luas layar pada satu waktu—khusus untuk CTA utama, penanda rute aktif, dan fokus input. Jangan mewarnai header besar atau latar kartu penuh dengan Deep Teal.

**The Semantic Signal Rule.** Hijau, Kuning Amber, dan Merah Crimson adalah warna khusus status sistem dan tata kelola dokumen (`aktif`/`dicabut`/`perlu_review`, kode HTTP, status Outbox). Ketiganya dilarang dipakai sebagai hiasan visual.

**The Tinted Secondary Ink Rule.** Teks sekunder di dalam chip berwarna wajib memakai warna gelap dari keluarga hue yang sama (mis. `#15803D` di atas `#DCFCE7`), tidak pernah abu-abu netral di atas latar berwarna.

## Typography

**Display Font:** Geist Sans (self-hosted `.woff2`, fallback `-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif`)
**Body Font:** Geist Sans (self-hosted `.woff2`, fallback `-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif`)
**Label/Mono Font:** Geist Mono (self-hosted `.woff2`, fallback `ui-monospace, 'Cascadia Code', Consolas, monospace`)

**Character:** Pasangan *font-pairing* modern bergaya neo-grotesk teknis yang jernih dan netral untuk teks kebijakan berbahasa Indonesia (**Geist Sans**), disandingkan dengan monospace berkarakter tegas (**Geist Mono**) khusus untuk kode dokumen (`D01`–`D04`), kode indikator (`I1`–`I5`), nilai `Decimal`, hash SHA-256, serta telemetri `ms` dan `tok/s`.

### Hierarchy
- **Display** (600, `1.5rem` / 24px, line-height `1.25`, tracking `-0.02em`): Judul utama layar aktif di header workspace; skala tetap (`rem`), bukan `clamp()` cair.
- **Headline** (600, `1.125rem` / 18px, line-height `1.35`, tracking `-0.015em`): Judul panel utama seperti *Registri & Governance Dokumen* atau *Tabel Rekonsiliasi Indikator*.
- **Title** (600, `0.9375rem` / 15px, line-height `1.4`, tracking `-0.01em`): Sub-judul kartu sitasi, label tombol primer, dan nama bagian drawer.
- **Body** (400, `0.875rem` / 14px, line-height `1.6`): Jawaban asisten dokumen, kutipan isi pedoman, dan deskripsi aturan bisnis (lebar baca optimal `65–75ch` pada area jawaban).
- **Label** (500, `0.75rem` / 12px, line-height `1.4`, tracking `0.01em`, **Geist Mono**): Kode dokumen, badge status HTTP, sel angka tabel, nama port `:8000`, dan cap waktu audit.

### Named Rules
**The Tabular Numerals Rule.** Setiap elemen yang merender angka perhitungan, persentase, skor cosine/BM25, ukuran memori MB, latensi `ms`, atau `tok/s` wajib mengaktifkan `font-variant-numeric: tabular-nums` dalam **Geist Mono**.

**The Zero-CDN Self-Hosted Font Rule.** Seluruh varian berat `400`, `500`, dan `600` untuk Geist Sans dan Geist Mono wajib dimuat dari `/fonts/*.woff2` lokal dengan `font-display: swap`. Pemanggilan `fonts.googleapis.com` atau `fonts.gstatic.com` dilarang keras.

**The No-Eyebrow Kicker Rule.** Jangan pernah menaruh label kecil huruf kapital (*eyebrow/kicker*) tepat di atas judul `h1`/`h2`. Biarkan judul berbicara langsung dengan bobotnya sendiri.

## Layout

Aplikasi menggunakan struktur **Operational App Shell** berbasis CSS Grid dan Flexbox yang stabil pada ukuran proyektor laptop (`1280px–1440px`) maupun layar sempit:

- **Top Live Status Bar (`height: 52px`, sticky top):** Memuat identitas sistem di kiri dan 4 indikator kesehatan proses lokal secara langsung di kanan (`:8081 Chat`, `:8082 Embed`, `:8000 Gateway`, `:8099 Mock API`) beserta lencana mode `OFFLINE AIR-GAPPED`.
- **Left Navigation Rail (`width: 248px` di desktop `>= 1024px`, menciut menjadi drawer di `< 1024px`):** Berisi tepat 3 ruang kerja utama sesuai alur demo wawancara:
  1. **Asisten & Governance Dokumen** (split layout: kolom Tanya-Jawab utama + panel kanan `360px` untuk *Bukti Sitasi & Registri Manifest Dokumen*).
  2. **Kalkulator Indikator & Outbox** (baris kontrol perhitungan & sinkronisasi di atas, tabel kebenaran `I1`–`I5` penuh di tengah, tabel SQLite Outbox & rekonsiliasi `GET :8099/` di bawah).
  3. **Keamanan Gateway & Telemetri** (panel penguji akses server-side `Tanpa Kunci / Kunci Salah / Kunci Valid` berdampingan dengan metrik `RSS`, `TTFT`, `tok/s`, dan log `gateway_audit.jsonl` tanpa isi prompt).
- **Spacing Rhythm:** Kelipatan dasar `4px` (`4, 8, 12, 16, 20, 24, 32px`), dengan jarak di atas judul bagian minimal `1.5x` lebih besar daripada jarak ke konten di bawahnya.

## Elevation & Depth

Sistem ini menganut pendekatan **Flat-By-Default & Hairline Structural Layering**. Kedalaman ruang tidak diciptakan oleh bayangan tebal, melainkan oleh kontras tonal antara kanvas `#FAFAF9`, lembar konten `#FFFFFF`, panel kode `#F5F5F4`, dan garis batas `1px solid #E7E5E4`.

### Shadow Vocabulary
- **Sheet Rest** (`box-shadow: none`): Seluruh kartu, tabel, dan panel statis rata di atas kanvas dengan border penuh `1px solid #E7E5E4`.
- **Control Subtle** (`box-shadow: 0 1px 2px rgba(9, 9, 11, 0.05)`): Hanya pada tombol interaktif dan input aktif untuk memberi umpan balik taktil ringan.
- **Popover Lift** (`box-shadow: 0 8px 24px -4px rgba(9, 9, 11, 0.08), 0 2px 6px -1px rgba(9, 9, 11, 0.04)`): Khusus untuk komponen mengambang seperti dropdown tanggal `as-of` atau dialog detail log.

### Named Rules
**The No One-Sided Accent Bar Rule.** Dilarang memakai garis tebal di satu sisi kotak (`border-left: 4px solid ...`) untuk callout atau kartu sitasi. Gunakan border penuh `1px` yang diwarnai sesuai token status beserta latar tint lembut dan ikon Lucide di awal baris.

## Shapes

Bahasa bentuk bersifat lugas, siku-tegas namun ramah disentuh, selaras dengan komponen **shadcn/ui** bertema korporat-teknis:
- **Sharp Code & Status Chips (`4px` / `{rounded.xs}`):** Dipakai pada badge kode dokumen (`D02`), status (`AKTIF`, `DICABUT`, `401`), dan potongan hash SHA-256 agar terasa seperti cap registrasi.
- **Tactile Controls (`6px` / `{rounded.sm}`):** Dipakai konsisten pada semua tombol, input teks, pemilih tanggal `as-of`, dan item menu navigasi.
- **Work Sheets & Tables (`8px` / `{rounded.md}`):** Dipakai pada kontainer tabel, lembar jawaban asisten, dan panel telemetri dengan `1px` border utuh.
- **Live Pulse Dots (`9999px` / `{rounded.full}`):** Hanya untuk titik status port (`8px x 8px`).

## Components

Seluruh komponen dibangun di atas primitif **shadcn/ui + Tailwind CSS** yang dipetakan langsung ke CSS Custom Properties token di atas, dilengkapi semua 6 state wajib (`default`, `hover`, `focus-visible`, `active`, `disabled`, `loading`/`error`).

### Buttons
- **Shape:** Sudut terkendali (`6px` radius), tinggi standar `36px`.
- **Primary:** Latar Deep Teal (`#0F766E`), teks putih (`#FFFFFF`), ikon Lucide `16px` di kiri teks dengan jarak `8px`.
- **Hover / Focus:** Berubah ke Deep Teal Hover (`#115E59`) dalam `150ms cubic-bezier(0.2, 0, 0, 1)`; fokus keyboard menampilkan ring `2px` Deep Teal dengan offset `2px`.
- **Secondary / Destructive Test:** Latar putih (`#FFFFFF`) dengan border `#D6D3D1` untuk aksi sekunder (`Re-index`, `Refresh Telemetri`), serta varian outline Crimson khusus tombol demo `Uji Akses Tanpa Kunci (401)`.

### Chips
- **Style:** Sudut `4px`, font **Geist Mono** `12px` berat `500`, border penuh `1px` sesuai keluarga status, didahului ikon SVG Lucide `14px`.
- **State:** Tiga varian kanonik: `aktif` / `201` (Emerald), `perlu_review` / `503 retry` (Amber), dan `dicabut` / `401` (Crimson).

### Cards / Containers
- **Corner Style:** Sudut `8px` tanpa kartu bersarang berlebihan (*no nested cards inside cards*; gunakan garis pemisah horizontal `1px solid #E7E5E4` di dalam satu lembar kerja).
- **Background:** Putih bersih (`#FFFFFF`) di atas `#FAFAF9`, atau `#F5F5F4` untuk blok bukti mentah.
- **Shadow Strategy:** Rata (`none`), mengandalkan border `1px solid #E7E5E4`.
- **Internal Padding:** `20px` untuk lembar utama, `12px 16px` untuk header lembar.

### Inputs / Fields
- **Style:** Tinggi `38px`, latar `#FFFFFF`, border `1px solid #D6D3D1`, sudut `6px`.
- **Focus:** Border berubah ke `#0F766E` dengan ring `0 0 0 3px rgba(15, 118, 110, 0.15)`.
- **Error / Disabled:** Border `#BE123C` dengan pesan pemulihan spesifik di bawah input; disabled memakai latar `#F5F5F4` dan kursor `not-allowed`.

### Navigation
- **Style:** Rail kiri `248px` berlatar `#FAFAF9` dengan pemisah kanan `1px solid #E7E5E4`. Item aktif berlatar `#F0FDFA`, teks `#0F766E` berat `600`, border `1px solid #99F6E4`, dan ikon Lucide `#0F766E`.

### Verified Citation & Governance Card (Signature Component)
Setiap jawaban Asisten Dokumen merender daftar sumber yang lolos validasi `guard.py` sebagai kartu bukti ringkas: memuat lencana kode dokumen (`D02`), nama berkas (`D02_pedoman_2026.md`), chip status manifest (`aktif` atau `dicabut oleh D02`), skor relevansi absolut (`cosine` / `BM25` dalam Geist Mono), serta kutipan baris aslinya yang dapat dibuka-tutup tanpa modal.

### Canonical Icon System (`better-icons` — `lucide:*` Only)
Seluruh ikon diambil melalui CLI `better-icons get lucide:<name>` pada waktu pengembangan dan disimpan sebagai komponen SVG lokal (`stroke-width="1.75"`, `width="16"`, `height="16"`, `stroke="currentColor"`):
- Navigasi & Layanan: `lucide:message-square-text` (Asisten), `lucide:calculator` (Indikator & Outbox), `lucide:shield-check` (Keamanan & Telemetri), `lucide:activity` (Status Port & Metrik).
- Governance & Dokumen: `lucide:file-text` (Dokumen Aktif), `lucide:file-warning` (Perlu Review / Sanitasi `D04`), `lucide:shield-x` (Dokumen Dicabut / Tolakan `401`).
- Operasi & Sinkronisasi: `lucide:refresh-cw` (Re-index / Retry Sync), `lucide:key-round` (Simulasi API Key), `lucide:arrow-up-right` (Buka Kutipan Sumber).

## Do's and Don'ts

### Do:
- **Do** bundel seluruh berkas font Geist Sans & Geist Mono (`.woff2`) serta seluruh SVG `lucide:*` secara lokal agar UI tampil identik 100% ketika Wi-Fi dimatikan saat wawancara.
- **Do** aktifkan `font-variant-numeric: tabular-nums` dengan **Geist Mono** pada setiap angka indikator, persentase, kode HTTP, hash `Idempotency-Key`, dan metrik latensi/memori.
- **Do** jalankan tombol simulasi "Uji Akses Tanpa Kunci (`401`)" melalui endpoint backend `:8001` agar API key `app_dokumen` tidak pernah terkirim atau terekspos di DevTools browser.
- **Do** tampilkan skeleton baris tabel atau indikator progres inline berdurasi `150–200ms` saat menunggu inferensi SSE atau retry `503`.
- **Do** pasangkan setiap warna status semantik dengan teks label yang tegas (`AKTIF`, `DICABUT OLEH D02`, `PERLU REVIEW`, `401 DITOLAK`) dan ikon SVG Lucide.

### Don't:
- **Don't** memuat aset apa pun dari internet (`fonts.googleapis.com`, `api.iconify.design`, `unpkg`, `jsdelivr`, gambar eksternal).
- **Don't** menggunakan karakter emoji atau simbol Unicode (`✅`, `⚠️`, `🔒`, `📄`) sebagai pengganti ikon SVG Lucide.
- **Don't** memakai gradien ungu/neon, teks bergradien, efek kaca (*glassmorphism* dekoratif), bayangan blok kasar (`4px 4px 0`), atau *eyebrow kicker* huruf kapital di atas judul.
- **Don't** menumpuk kartu di dalam kartu (*nested cards*) atau memakai garis aksen satu sisi (`border-left: 4px`) pada kotak bersudut lengkung.
- **Don't** membuka *modal dialog* untuk menampilkan sitasi dokumen atau hasil retry `503`—tampilkan secara inline atau lewat panel bukti di sisi kanan agar penguji dapat membandingkan jawaban dan sumber sekaligus.
