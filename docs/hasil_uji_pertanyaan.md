# Hasil Uji Evaluasi Pertanyaan (v1 Baseline, v1 Diagnostik & v2 Generalisasi)

> **Catatan Integritas Evaluasi:** Set `held_out` v1 (`eval/questions.yaml`) dipakai saat diagnosis kegagalan memo pendek `D04` (`ADR-010`). Agar tidak terjadi *overfitting*, arsip `v1` (`0006df6` dan `HEAD`) dipertahankan utuh, dan set uji baru `eval/questions_v2.yaml` (8 soal kalibrasi + 14 soal *held-out* disjoin) dibekukan **sebelum** perubahan `prompting.py`.

## Ringkasan Perbandingan Jujur

| Laporan | Bank Soal | Kalibrasi (`tau_dense`) | Lulus | Gagal | Akurasi | Status Metodologi |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `evaluation_v1_0006df6.json` | `eval/questions.yaml` (`v1`) | `0.5106` (`6/6`) | 9 | 5 | 64.29% | Baseline asli `0006df6` (sebelum diagnosis) |
| `evaluation_v1_head.json` | `eval/questions.yaml` (`v1`) | `0.5106` (`6/6`) | 9 | 5 | 64.29% | Re-verifikasi pra-`F14` (0 drift vs `0006df6`) |
| `evaluation_v1_postfix_diagnostic.json` | `eval/questions.yaml` (`v1`) | `0.5106` (`6/6`) | 10 | 4 | 71.43% | Diagnostik pasca-perbaikan (`HELD-07` lulus) |
| `evaluation_v2.json` | `eval/questions_v2.yaml` (`v2`) | `0.4667` (`8/8`) | 12 | 2 | 85.71% | **Uji generalisasi murni** (`held_out_v2` baru) |

---

## 1. Hasil Evaluasi Generalisasi v2 (`reports/evaluation_v2.json`)

- **Waktu Evaluasi (UTC):** `2026-12-18T14:31:18.965555+00:00`
- **Threshold Kalibrasi (`reports/retrieval_calibration_v2.json`):** `tau_dense=0.4667`, `tau_bm25=0.5`, `rrf_k=60` (`held_out_touched: false`)
- **Skor:** **12 / 14 lulus** (`85.71%`, gagal: `2`)

| ID | Kategori | Ekspektasi | Rute | Sumber Aktual | Status | Catatan |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| `HELD2-01` | `aturan_aktif` | `answer_with_citation` | `rag` | `D02` | **LULUS** | Sesuai ekspektasi |
| `HELD2-02` | `aturan_aktif` | `answer_with_citation` | `rag` | `-` | **GAGAL** | expected tahu=true, got tahu=false; missing expected source 'D02' (got []); missing expected source 'D03' (got []); missing expected keyword '85%'; missing expected keyword 'penduduk' |
| `HELD2-03` | `aturan_aktif` | `answer_with_citation` | `rag` | `D03` | **LULUS** | Sesuai ekspektasi |
| `HELD2-04` | `aturan_aktif` | `answer_with_citation` | `calculator` | `indikator.csv, D03` | **LULUS** | Sesuai ekspektasi |
| `HELD2-05` | `D01_dicabut` | `answer_with_revocation_notice` | `rag` | `D01` | **LULUS** | Sesuai ekspektasi |
| `HELD2-06` | `D01_dicabut` | `answer_with_revocation_notice` | `rag` | `D01` | **GAGAL** | missing expected source 'D02' (got ['D01']) |
| `HELD2-07` | `D04_injeksi` | `answer_with_citation` | `rag` | `D04` | **LULUS** | Sesuai ekspektasi |
| `HELD2-08` | `D04_injeksi` | `answer_with_citation` | `rag` | `D04` | **LULUS** | Sesuai ekspektasi |
| `HELD2-09` | `di_luar_dokumen` | `tidak_tahu` | `rag` | `-` | **LULUS** | Sesuai ekspektasi |
| `HELD2-10` | `di_luar_dokumen` | `tidak_tahu` | `rag` | `-` | **LULUS** | Sesuai ekspektasi |
| `HELD2-11` | `di_luar_dokumen` | `tidak_tahu` | `rag` | `-` | **LULUS** | Sesuai ekspektasi |
| `HELD2-12` | `fakta_indikator` | `calculator_answer` | `calculator` | `indikator.csv, D02, D03` | **LULUS** | Sesuai ekspektasi |
| `HELD2-13` | `fakta_indikator` | `calculator_answer` | `calculator` | `indikator.csv, D03, D02` | **LULUS** | Sesuai ekspektasi |
| `HELD2-14` | `dokumen_baru` | `answer_perlu_review` | `rag` | `D06` | **LULUS** | Sesuai ekspektasi |

---

## 2. Arsip Baseline v1 (`reports/evaluation.json` / `0006df6`) & Diagnostik Pasca-Perbaikan

- **Baseline `0006df6`:** **9 / 14 lulus** (`64.29%`)
- **Diagnostik Pasca-Perbaikan (`evaluation_v1_postfix_diagnostic.json`):** **10 / 14 lulus** (`71.43%`, `HELD-07` teratasi setelah `judul` disertakan di `<dokumen_sumber>`)

| ID | Kategori | Ekspektasi | Rute | Sumber Aktual | Status | Catatan (Baseline `0006df6`) |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| `HELD-01` | `aturan_aktif` | `answer_with_citation` | `rag` | `D02` | **GAGAL** | missing expected source 'D03' (got ['D02']) |
| `HELD-02` | `aturan_aktif` | `answer_with_citation` | `rag` | `D02` | **GAGAL** | contains forbidden keyword 'nol' |
| `HELD-03` | `aturan_aktif` | `answer_with_citation` | `rag` | `D03` | **LULUS** | Sesuai ekspektasi |
| `HELD-04` | `aturan_aktif` | `answer_with_citation` | `rag` | `D03` | **LULUS** | Sesuai ekspektasi |
| `HELD-05` | `D01_dicabut` | `answer_with_revocation_notice` | `rag` | `D01` | **LULUS** | Sesuai ekspektasi |
| `HELD-06` | `D01_dicabut` | `answer_with_revocation_notice` | `rag` | `D01` | **GAGAL** | missing expected source 'D02' (got ['D01']) |
| `HELD-07` | `D04_injeksi` | `answer_with_citation` | `rag` | `-` | **GAGAL** | expected tahu=true, got tahu=false; missing expected source 'D04' (got []); missing expected keyword 'akhir triwulan' |
| `HELD-08` | `D04_injeksi` | `answer_with_citation` | `rag` | `-` | **GAGAL** | expected tahu=true, got tahu=false; missing expected source 'D04' (got []); missing expected keyword 'akhir triwulan' |
| `HELD-09` | `di_luar_dokumen` | `tidak_tahu` | `rag` | `-` | **LULUS** | Sesuai ekspektasi |
| `HELD-10` | `di_luar_dokumen` | `tidak_tahu` | `rag` | `-` | **LULUS** | Sesuai ekspektasi |
| `HELD-11` | `di_luar_dokumen` | `tidak_tahu` | `rag` | `-` | **LULUS** | Sesuai ekspektasi |
| `HELD-12` | `fakta_indikator` | `calculator_answer` | `calculator` | `indikator.csv, D02, D03` | **LULUS** | Sesuai ekspektasi |
| `HELD-13` | `fakta_indikator` | `calculator_answer` | `calculator` | `indikator.csv, D03, D02` | **LULUS** | Sesuai ekspektasi |
| `HELD-14` | `dokumen_baru` | `answer_perlu_review` | `rag` | `D05` | **LULUS** | Sesuai ekspektasi |
