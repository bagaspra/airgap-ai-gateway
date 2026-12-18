"""Render `docs/penjelasan_2_halaman.md` into an exact 2-page A4 PDF (F13).

The Markdown file is the single source of truth. Each page section (split on
`<!-- pagebreak -->`) is wrapped in a ReportLab `KeepInFrame(mode="shrink")`, so the
output is always exactly two pages; the script refuses to write a PDF whose content
had to be shrunk below `MIN_SCALE` (unreadable on paper).

Supported Markdown subset: `#`/`##` headings, paragraphs, `- ` bullets, pipe tables,
`**bold**`, and `` `code` ``.
"""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepInFrame,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_MD = PROJECT_ROOT / "docs" / "penjelasan_2_halaman.md"
OUTPUT_PDF = PROJECT_ROOT / "docs" / "Penjelasan_AI_Pribadi_2Halaman.pdf"
PAGE_BREAK_MARKER = "<!-- pagebreak -->"
MIN_SCALE = 0.80

INK = colors.HexColor("#09090B")
SLATE = colors.HexColor("#57534E")
TEAL = colors.HexColor("#0F766E")
BORDER = colors.HexColor("#E7E5E4")
PANEL = colors.HexColor("#F5F5F4")

MARGIN = 15 * mm

STYLES = {
    "h1": ParagraphStyle(
        "h1", fontName="Helvetica-Bold", fontSize=14.5, leading=18, textColor=INK, spaceAfter=2
    ),
    "h2": ParagraphStyle(
        "h2",
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13,
        textColor=TEAL,
        spaceBefore=6,
        spaceAfter=2,
    ),
    "body": ParagraphStyle(
        "body",
        fontName="Helvetica",
        fontSize=8.8,
        leading=11.6,
        textColor=INK,
        alignment=TA_LEFT,
        spaceAfter=3,
    ),
    "meta": ParagraphStyle(
        "meta", fontName="Helvetica", fontSize=8.2, leading=10.5, textColor=SLATE, spaceAfter=3
    ),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8.2, leading=10.2, textColor=INK),
    "cell_head": ParagraphStyle(
        "cell_head", fontName="Helvetica-Bold", fontSize=8.2, leading=10.2, textColor=INK
    ),
}

_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")


def inline_markup(text: str) -> str:
    """Convert the inline Markdown subset to ReportLab paragraph markup."""
    escaped = html.escape(text, quote=False)
    escaped = _CODE_RE.sub(r'<font face="Courier">\1</font>', escaped)
    return _BOLD_RE.sub(r"<b>\1</b>", escaped)


def _is_table_separator(line: str) -> bool:
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    return all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c)


def _build_table(rows: list[str], width: float) -> Table:
    parsed = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    header, body = parsed[0], [r for r in parsed[1:] if not _is_table_separator("|".join(r))]
    data = [[Paragraph(inline_markup(c), STYLES["cell_head"]) for c in header]]
    data += [[Paragraph(inline_markup(c), STYLES["cell"]) for c in row] for row in body]
    ncols = len(header)
    first_col = width * (0.55 if ncols == 2 else (0.26 if ncols >= 5 else 0.34))
    rest = (width - first_col) / max(1, ncols - 1)
    table = Table(data, colWidths=[first_col] + [rest] * (ncols - 1), hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PANEL),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def markdown_to_flowables(section: str, width: float) -> list:
    """Parse one page section of the Markdown subset into ReportLab flowables."""
    flowables: list = []
    lines = section.strip().splitlines()
    i = 0
    first_paragraph_after_h1 = False
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.startswith("# "):
            flowables.append(Paragraph(inline_markup(line[2:]), STYLES["h1"]))
            first_paragraph_after_h1 = True
            i += 1
            continue
        if line.startswith("## "):
            flowables.append(Paragraph(inline_markup(line[3:]), STYLES["h2"]))
            first_paragraph_after_h1 = False
            i += 1
            continue
        if line.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(lines[i])
                i += 1
            flowables.append(_build_table(rows, width))
            flowables.append(Spacer(1, 3))
            continue
        if line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(
                    ListItem(
                        Paragraph(inline_markup(lines[i][2:]), STYLES["body"]),
                        leftIndent=10,
                        value="circle",
                    )
                )
                i += 1
            flowables.append(
                ListFlowable(items, bulletType="bullet", start="•", leftIndent=10, bulletFontSize=7)
            )
            continue
        # Paragraph: merge consecutive non-special lines
        para = [line.strip()]
        i += 1
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i].startswith(("#", "- ", "|"))
        ):
            para.append(lines[i].strip())
            i += 1
        style = STYLES["meta"] if first_paragraph_after_h1 else STYLES["body"]
        first_paragraph_after_h1 = False
        flowables.append(Paragraph(inline_markup(" ".join(para)), style))
    return flowables


def render_brief_pdf(source: Path = SOURCE_MD, output: Path = OUTPUT_PDF) -> list[float]:
    """Render the brief; returns the shrink scale applied to each page (1.0 = no shrink)."""
    text = source.read_text(encoding="utf-8")
    sections = [s for s in text.split(PAGE_BREAK_MARKER) if s.strip()]
    if len(sections) != 2:
        raise ValueError(f"Expected exactly 2 page sections in {source}, found {len(sections)}.")

    page_w, page_h = A4
    frame_w = page_w - 2 * MARGIN
    frame_h = page_h - 2 * MARGIN - 4  # small tolerance for frame padding

    frames: list[KeepInFrame] = []
    story: list = []
    for idx, section in enumerate(sections):
        kif = KeepInFrame(frame_w, frame_h, markdown_to_flowables(section, frame_w), mode="shrink")
        frames.append(kif)
        story.append(kif)
        if idx < len(sections) - 1:
            story.append(PageBreak())

    output.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = output.with_suffix(".tmp.pdf")
    doc = SimpleDocTemplate(
        str(tmp_out),
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title="Server AI Pribadi untuk Kantor - Penjelasan 2 Halaman",
        author="Bagas Prasetyo",
        pageCompression=0,
    )
    doc.build(story)

    scales = [round(float(getattr(f, "_scale", 1.0)), 3) for f in frames]
    if any(s < MIN_SCALE for s in scales):
        tmp_out.unlink(missing_ok=True)
        raise RuntimeError(
            f"Content shrunk to {scales}; below MIN_SCALE={MIN_SCALE}. Shorten the Markdown."
        )
    tmp_out.replace(output)
    return scales


if __name__ == "__main__":
    applied = render_brief_pdf()
    print(f"[brief] Wrote {OUTPUT_PDF.relative_to(PROJECT_ROOT)} (page scales: {applied})")
    sys.exit(0)
