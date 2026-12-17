"""Layer 2 tests for F05: Document Governance (manifest, true as-of, diffs) & Sanitizer (D04)."""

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


def test_sanitizer_preserves_paragraphs_and_logs_zero_width_spoofing(tmp_path: Path) -> None:
    dirty = "Paragraf pertama.\n\n\nTarget\u200b layanan\u202e\x07 air minum: 85%.\n"
    sec_log = tmp_path / "security_warnings.jsonl"
    res = sanitize_document_text(
        dirty,
        doc_id="D99",
        file_name="D99.md",
        security_log_path=sec_log,
    )
    assert res.clean_text == "Paragraf pertama.\n\nTarget layanan air minum: 85%."
    assert res.removed_zero_width_count == 2
    assert sec_log.is_file()
    logged = json.loads(sec_log.read_text(encoding="utf-8").strip())
    assert logged["removed_zero_width_count"] == 2


def test_governance_true_as_of_date_filtering_and_explicit_doc_comparison(
    tmp_path: Path,
) -> None:
    docs_dir = get_project_root() / "data" / "dokumen"
    sec_log = tmp_path / "security_warnings.jsonl"

    snapshot = load_governed_documents(docs_dir, security_log_path=sec_log)
    assert snapshot.diffs == []
    by_id = {d.doc_id: d for d in snapshot.documents}
    assert by_id["D01"].status == "dicabut"
    assert by_id["D01"].revoker_effective_date == date(2026, 1, 1)
    assert by_id["D02"].status == "aktif"

    # 1. Standard current query (as_of=2026-06-01): D02/D03/D04 only; D01 excluded
    current_docs = filter_documents_for_query(
        snapshot.documents,
        "Berapa target layanan air minum perpipaan?",
        as_of=date(2026, 6, 1),
    )
    assert {d.doc_id for d in current_docs} == {"D02", "D03", "D04"}

    # 2. Explicit UI date-picker as_of=2025-06-01 (no year in query text!):
    #    D01 WAS active, D02 was NOT effective yet!
    picker_2025 = filter_documents_for_query(
        snapshot.documents,
        "Berapa target layanan air minum perpipaan?",
        as_of=date(2025, 6, 1),
    )
    assert {d.doc_id for d in picker_2025} == {"D01", "D03", "D04"}
    d01_picker = next(d for d in picker_2025 if d.doc_id == "D01")
    assert "DICABUT OLEH D02" in d01_picker.status_label

    # 3. Historical 2025 query from 2026: selects D01 (labeled revoked) and excludes 2026 D02
    hist_2025 = filter_documents_for_query(
        snapshot.documents,
        "Berapa target layanan air minum tahun 2025?",
        as_of=date(2026, 6, 1),
    )
    assert {d.doc_id for d in hist_2025} == {"D01", "D03", "D04"}

    # 4. Explicit comparison naming both D01 and D02 returns both with distinct labels
    compare_docs = filter_documents_for_query(
        snapshot.documents,
        "Bandingkan target di D01 dan D02.",
        as_of=date(2026, 6, 1),
    )
    assert {"D01", "D02"} <= {d.doc_id for d in compare_docs}


def test_governance_reports_perlu_review_unmanifested_revocation_and_missing_files(
    tmp_path: Path,
) -> None:
    docs_copy = tmp_path / "dokumen"
    shutil.copytree(get_project_root() / "data" / "dokumen", docs_copy)

    # 1. Drop an unmanifested file proposing to revoke D02 (live demo scenario)
    (docs_copy / "D05_pedoman_2027.md").write_text(
        "# D05 Pedoman 2027 (mencabut D02)\nTarget baru 90%.\n",
        encoding="utf-8",
    )
    # 2. Remove D04 from disk to verify missing_manifest_file diff reporting
    (docs_copy / "D04_memo.md").unlink()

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

    assert by_id["D05"].status == "perlu_review"
    # Manifest authority is NEVER silently mutated by regex
    assert by_id["D01"].status == "aktif"
    assert by_id["D02"].status == "aktif"

    diff_kinds = {diff.kind for diff in snapshot.diffs}
    assert {
        "unmanifested_file",
        "proposed_revocation_from_unmanifested",
        "target_not_revoked_in_manifest",
        "missing_manifest_file",
    } <= diff_kinds
