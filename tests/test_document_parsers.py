"""Layer 2 tests for F18: offline .pdf/.docx extraction, zip-bomb & page guards, scanned PDF status."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import docx
import numpy as np
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from src.assistant.app import create_assistant_app
from src.assistant.llm_client import ChatCompletionResult
from src.assistant.parsers import extract_document_text
from src.common.config import AppSettings, get_project_root


def _make_text_pdf(path: Path, pages: list[str]) -> Path:
    c = canvas.Canvas(str(path), pagesize=A4)
    for page_text in pages:
        if page_text:
            c.drawString(72, 750, page_text)
        c.showPage()
    c.save()
    return path


def _make_docx(path: Path, paragraphs: list[str]) -> Path:
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    d.save(str(path))
    return path


def test_valid_pdf_and_docx_extraction(tmp_path: Path) -> None:
    pdf_file = _make_text_pdf(
        tmp_path / "D07_panduan.pdf",
        ["Panduan Keamanan Jaringan Lokal", "Semua port AI hanya mengikat loopback."],
    )
    res_pdf = extract_document_text(pdf_file)
    assert res_pdf.status == "ok"
    assert res_pdf.page_count == 2
    assert "loopback" in res_pdf.text

    docx_file = _make_docx(
        tmp_path / "D08_sop.docx",
        ["D08 SOP Backup Mingguan", "Cadangan basis data dilakukan setiap Jumat pukul 17.00."],
    )
    res_docx = extract_document_text(docx_file)
    assert res_docx.status == "ok"
    assert "Jumat" in res_docx.text


def test_docx_zip_bomb_entry_and_size_guards(tmp_path: Path) -> None:
    # 1. Excessive Zip entry count guard
    many_entries_docx = tmp_path / "many.docx"
    with zipfile.ZipFile(many_entries_docx, "w") as zf:
        for i in range(15):
            zf.writestr(f"word/part_{i}.xml", "<x/>")
    res_entries = extract_document_text(many_entries_docx, max_docx_entries=10)
    assert res_entries.status == "rejected"
    assert "entry_limit" in (res_entries.reason or "")

    # 2. Uncompressed size guard (zip-bomb protection)
    large_payload_docx = tmp_path / "bomb.docx"
    with zipfile.ZipFile(large_payload_docx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", "A" * 50_000)
    res_size = extract_document_text(large_payload_docx, max_docx_uncompressed_bytes=10_000)
    assert res_size.status == "rejected"
    assert "zip_bomb_size_exceeded" in (res_size.reason or "")


def test_pdf_page_limit_and_scanned_pdf_status(tmp_path: Path) -> None:
    # 1. Exceeding page cap -> rejected
    too_many_pages = _make_text_pdf(tmp_path / "big.pdf", ["halaman"] * 6)
    res_pages = extract_document_text(too_many_pages, max_pdf_pages=3)
    assert res_pages.status == "rejected"
    assert "pdf_page_limit_exceeded" in (res_pages.reason or "")

    # 2. Scanned / image-only PDF (zero extractable text) -> explicit tidak_ada_teks_ekstrak
    scanned_pdf = _make_text_pdf(tmp_path / "D09_scan_tanpa_teks.pdf", [""])
    res_scan = extract_document_text(scanned_pdf)
    assert res_scan.status == "tidak_ada_teks_ekstrak"
    assert res_scan.reason == "scanned_or_image_only_pdf"


class _FakeEmbedClient:
    def embed_texts(self, texts: list[str]) -> np.ndarray:
        out = []
        for t in texts:
            low = t.lower()
            v = np.array(
                [
                    1.0 if ("jumat" in low or "backup" in low or "d08" in low) else 0.05,
                    1.0 if ("air minum" in low or "85%" in low) else 0.05,
                    0.1,
                ],
                dtype=np.float32,
            )
            out.append(v / (float(np.linalg.norm(v)) or 1.0))
        return np.vstack(out)


class _FakeChatClient:
    def complete_structured(self, messages: list[dict[str, str]]) -> ChatCompletionResult:
        _ = messages
        return ChatCompletionResult(
            raw_content='{"tahu": true, "jawaban": "Backup dilakukan setiap Jumat pukul 17.00.", "sumber": ["D08"]}',
            prompt_tokens=50,
            completion_tokens=15,
            latency_ms=10.0,
        )


def test_inbox_overlay_indexes_docx_as_perlu_review_and_surfaces_scanned_pdf_diff(
    tmp_path: Path,
) -> None:
    root = get_project_root()
    docs_dir = tmp_path / "dokumen"
    docs_dir.mkdir()
    for src in (root / "data" / "dokumen").iterdir():
        if src.is_file():
            shutil.copy2(src, docs_dir / src.name)

    inbox_dir = tmp_path / "inbox"
    inbox_dir.mkdir()
    _make_docx(
        inbox_dir / "D08_sop_backup.docx",
        ["D08 SOP Backup Mingguan", "Cadangan basis data dilakukan setiap Jumat pukul 17.00."],
    )
    _make_text_pdf(inbox_dir / "D09_scan_kosong.pdf", [""])

    app = create_assistant_app(
        settings=AppSettings(app_dokumen_api_key="sk-f18-test"),
        root=root,
        docs_dir=docs_dir,
        inbox_dir=inbox_dir,
        index_dir=tmp_path / "index",
        outbox_db_path=tmp_path / "outbox.sqlite",
        report_path=tmp_path / "hasil_indikator.json",
        security_log_path=tmp_path / "sec.jsonl",
        embed_client=_FakeEmbedClient(),
        chat_client=_FakeChatClient(),
    )
    client = TestClient(app)

    reidx = client.post("/api/reindex")
    assert reidx.status_code == 200
    assert "D08_sop_backup.docx" in reidx.json()["perlu_review_docs"]

    gov = client.get("/api/governance")
    assert gov.status_code == 200
    diffs = gov.json()["diffs"]
    assert any(
        d["file_name"] == "D09_scan_kosong.pdf" and d["kind"] == "tidak_ada_teks_ekstrak"
        for d in diffs
    )

    # Query with include_review=True reaches D08_sop_backup.docx with PERLU REVIEW notice
    ask = client.post(
        "/api/ask",
        json={"question": "Kapan jadwal backup basis data?", "include_review": True},
    )
    assert ask.status_code == 200
    assert ask.json()["tahu"] is True
    assert "PERLU REVIEW" in ask.json()["jawaban"]
