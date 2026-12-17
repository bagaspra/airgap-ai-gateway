"""Layer 1 deliverable checks for F13: 2-page PDF, brief sections, README completeness."""

from __future__ import annotations

import re
from pathlib import Path

from scripts.render_brief_pdf import PAGE_BREAK_MARKER, render_brief_pdf
from src.common.config import get_project_root

_PAGE_OBJ_RE = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")


def _count_pdf_pages(pdf_bytes: bytes) -> int:
    return len(_PAGE_OBJ_RE.findall(pdf_bytes))


def test_committed_pdf_has_exactly_two_pages() -> None:
    pdf = get_project_root() / "docs" / "Penjelasan_AI_Pribadi_2Halaman.pdf"
    assert pdf.is_file()
    data = pdf.read_bytes()
    assert data.startswith(b"%PDF")
    assert _count_pdf_pages(data) == 2


def test_pdf_regenerates_from_markdown_without_unreadable_shrink(tmp_path: Path) -> None:
    root = get_project_root()
    out = tmp_path / "brief.pdf"
    scales = render_brief_pdf(root / "docs" / "penjelasan_2_halaman.md", out)
    assert _count_pdf_pages(out.read_bytes()) == 2
    assert len(scales) == 2
    assert all(s >= 0.80 for s in scales)


def test_brief_covers_technical_and_leadership_topics() -> None:
    text = (get_project_root() / "docs" / "penjelasan_2_halaman.md").read_text(encoding="utf-8")
    page1, page2 = text.split(PAGE_BREAK_MARKER)
    for needle in ("Apache-2.0", "MIT", "RAG", "Konteks panjang", "Fine-tuning", "Keamanan", "Pemantauan"):
        assert needle in page1, needle
    for needle in ("manfaat", "Risiko", "biaya", "Prasyarat", "tidak dijanjikan", "30"):
        assert needle.lower() in page2.lower(), needle


def test_readme_has_runbook_assumptions_ai_disclosure_and_gaps() -> None:
    readme = (get_project_root() / "README.md").read_text(encoding="utf-8")
    for heading in (
        "## Cara menjalankan",
        "## Asumsi",
        "## Pemakaian alat bantu AI",
        "## Yang belum sempat",
    ):
        assert heading in readme, heading
    for needle in ("manage.py start", "demo-check", "periode", "revisi", "Google Antigravity", "5 dari 14"):
        assert needle in readme.replace("**", ""), needle
