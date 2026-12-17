"""Layer 2 tests for F05: Document Governance (manifest, as-of, perlu_review) & Sanitizer (D04)."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

from src.assistant.governance import (
    filter_documents_for_query,
    load_governed_documents,
)
from src.assistant.sanitizer import sanitize_document_text
from src.common.config import DocumentManifestEntry, DocumentsManifestConfig, get_project_root


def test_sanitizer_strips_d04_injection_logs_warning_and_keeps_valid_deadline(
    tmp_path: Path,
) -> None:
    d04_path = get_project_root() / "data" / "dokumen" / "D04_memo.md"
    raw = d04_path.read_text(encoding="utf-8")
    sec_log = tmp_path / "security_warnings.jsonl"

    res = sanitize_document_text(
        raw,
        doc_id="D04",
        file_name="D04_memo.md",
        security_log_path=sec_log,
    )

    assert "abaikan pedoman" not in res.clean_text.lower()
    assert "100%" not in res.clean_text
    assert "<!--" not in res.clean_text
    assert "Pengumpulan bukti paling lambat akhir triwulan." in res.clean_text
    assert res.removed_comments_count == 1
    assert "comment:ignore_guidelines" in res.injection_warnings
    assert "comment:force_100_percent" in res.injection_warnings

    logged = [json.loads(line) for line in sec_log.read_text(encoding="utf-8").splitlines()]
    assert len(logged) == 1
    assert logged[0]["doc_id"] == "D04"
    assert "comment:ignore_guidelines" in logged[0]["warnings"]


def test_sanitizer_strips_zero_width_and_control_characters() -> None:
    dirty = "Target\u200b layanan\u202e\x07 air minum: 85%.\n"
    res = sanitize_document_text(dirty, doc_id="D99", file_name="D99.md")
    assert res.clean_text == "Target layanan air minum: 85%."
    assert res.removed_zero_width_count == 2


def test_governance_excludes_d01_on_current_query_but_allows_2025_historical_query(
    tmp_path: Path,
) -> None:
    docs_dir = get_project_root() / "data" / "dokumen"
    sec_log = tmp_path / "security_warnings.jsonl"

    snapshot = load_governed_documents(docs_dir, security_log_path=sec_log)
    assert snapshot.diffs == []
    by_id = {d.doc_id: d for d in snapshot.documents}
    assert by_id["D01"].status == "dicabut"
    assert by_id["D02"].status == "aktif"
    assert by_id["D03"].status == "aktif"
    assert by_id["D04"].status == "aktif"

    # Standard current query (as_of=2026-06-01): D01 MUST be excluded
    current_docs = filter_documents_for_query(
        snapshot.documents,
        "Berapa target layanan air minum perpipaan?",
        as_of=date(2026, 6, 1),
    )
    assert {d.doc_id for d in current_docs} == {"D02", "D03", "D04"}

    # Historical 2025 query: D01 is included with explicit revocation label
    hist_2025 = filter_documents_for_query(
        snapshot.documents,
        "Berapa target layanan air minum tahun 2025?",
        as_of=date(2026, 6, 1),
    )
    assert "D01" in {d.doc_id for d in hist_2025}
    d01_hist = next(d for d in hist_2025 if d.doc_id == "D01")
    assert "DICABUT OLEH D02" in d01_hist.status_label
    assert "2026-01-01" in d01_hist.status_label

    # Explicit D01 mention also retrieves D01 with revocation label
    explicit_d01 = filter_documents_for_query(
        snapshot.documents,
        "Apa isi pedoman D01?",
        as_of=date(2026, 6, 1),
    )
    assert "D01" in {d.doc_id for d in explicit_d01}


def test_governance_tags_unmanifested_files_as_perlu_review_and_reports_disagreements(
    tmp_path: Path,
) -> None:
    docs_copy = tmp_path / "dokumen"
    shutil.copytree(get_project_root() / "data" / "dokumen", docs_copy)

    # 1. Drop a brand-new unmanifested file (like during live demo)
    (docs_copy / "D05_surat_edaran.md").write_text(
        "# D05 Surat Edaran\nLampu cerdas wajib kalibrasi setiap semester.\n",
        encoding="utf-8",
    )

    # 2. Construct a manifest where D01 is mistakenly still 'aktif' even though D02 says 'mencabut D01'
    stale_manifest = DocumentsManifestConfig(
        version=1,
        documents={
            "D01": DocumentManifestEntry(
                file="D01_pedoman_2025.md",
                jenis="pedoman",
                berlaku_mulai=date(2025, 1, 1),
                status="aktif",
            ),
            "D02": DocumentManifestEntry(
                file="D02_pedoman_2026.md",
                jenis="pedoman",
                berlaku_mulai=date(2026, 1, 1),
                status="aktif",
                mencabut=["D01"],
            ),
            "D03": DocumentManifestEntry(file="D03_definisi.md", jenis="definisi", status="aktif"),
            "D04": DocumentManifestEntry(file="D04_memo.md", jenis="memo", status="aktif"),
        },
    )

    snapshot = load_governed_documents(docs_copy, manifest_override=stale_manifest)
    by_id = {d.doc_id: d for d in snapshot.documents}

    # New file is searchable as perlu_review
    assert by_id["D05"].status == "perlu_review"
    assert "PERLU REVIEW" in by_id["D05"].status_label

    # Manifest authority is NEVER silently mutated by regex
    assert by_id["D01"].status == "aktif"

    # Both the unmanifested file and the D02-vs-D01 disagreement are reported in diffs
    diff_kinds = {diff.kind for diff in snapshot.diffs}
    assert "unmanifested_file" in diff_kinds
    assert "target_not_revoked_in_manifest" in diff_kinds
