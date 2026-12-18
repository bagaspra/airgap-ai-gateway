"""Safe offline document text extraction for `.md`, `.txt`, `.pdf`, and `.docx` (F18).

Security & operational guards:
- Compressed file-size cap before parsing.
- `.docx` ZIP-bomb protection inspecting ZipInfo uncompressed size and entry count
  before opening with `python-docx`.
- `.pdf` page-count cap and extraction time budget.
- Explicit `"tidak_ada_teks_ekstrak"` status for image-only/scanned PDFs (never silently
  indexing empty chunks).
"""

from __future__ import annotations

import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

DEFAULT_MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MiB
DEFAULT_MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MiB
DEFAULT_MAX_DOCX_ENTRIES = 500
DEFAULT_MAX_PDF_PAGES = 100
DEFAULT_EXTRACTION_TIMEOUT_SEC = 10.0

ExtractionStatus = Literal["ok", "tidak_ada_teks_ekstrak", "rejected"]


@dataclass(frozen=True)
class DocumentExtractionResult:
    """Result of offline text extraction with explicit status for scanned or unsafe files."""

    status: ExtractionStatus
    text: str
    reason: str | None = None
    page_count: int | None = None


def _extract_docx(
    file_path: Path,
    *,
    max_uncompressed_bytes: int,
    max_entries: int,
    timeout_sec: float,
    started_at: float,
) -> DocumentExtractionResult:
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > max_entries:
                return DocumentExtractionResult(
                    status="rejected",
                    text="",
                    reason=f"docx_entry_limit_exceeded ({len(infos)} > {max_entries})",
                )
            total_uncompressed = 0
            for info in infos:
                if ".." in Path(info.filename).parts:
                    return DocumentExtractionResult(
                        status="rejected",
                        text="",
                        reason=f"docx_path_traversal ({info.filename})",
                    )
                total_uncompressed += max(0, int(info.file_size))
                if total_uncompressed > max_uncompressed_bytes:
                    return DocumentExtractionResult(
                        status="rejected",
                        text="",
                        reason=(
                            f"docx_zip_bomb_size_exceeded "
                            f"({total_uncompressed} > {max_uncompressed_bytes} bytes)"
                        ),
                    )
    except zipfile.BadZipFile:
        return DocumentExtractionResult(
            status="rejected",
            text="",
            reason="invalid_docx_zip_archive",
        )

    import docx

    doc = docx.Document(str(file_path))
    parts: list[str] = []
    for para in doc.paragraphs:
        if time.monotonic() - started_at > timeout_sec:
            return DocumentExtractionResult(
                status="rejected",
                text="",
                reason=f"extraction_timeout ({timeout_sec}s)",
            )
        line = para.text.strip()
        if line:
            parts.append(line)

    for table in doc.tables:
        for row in table.rows:
            if time.monotonic() - started_at > timeout_sec:
                return DocumentExtractionResult(
                    status="rejected",
                    text="",
                    reason=f"extraction_timeout ({timeout_sec}s)",
                )
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))

    combined = "\n\n".join(parts).strip()
    if not combined:
        return DocumentExtractionResult(
            status="tidak_ada_teks_ekstrak",
            text="",
            reason="empty_docx_text",
        )
    return DocumentExtractionResult(status="ok", text=combined)


def _extract_pdf(
    file_path: Path,
    *,
    max_pdf_pages: int,
    timeout_sec: float,
    started_at: float,
) -> DocumentExtractionResult:
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(file_path))
    except Exception as exc:
        return DocumentExtractionResult(
            status="rejected",
            text="",
            reason=f"invalid_pdf ({type(exc).__name__})",
        )

    page_count = len(reader.pages)
    if page_count > max_pdf_pages:
        return DocumentExtractionResult(
            status="rejected",
            text="",
            reason=f"pdf_page_limit_exceeded ({page_count} > {max_pdf_pages})",
            page_count=page_count,
        )

    pages_text: list[str] = []
    for page in reader.pages:
        if time.monotonic() - started_at > timeout_sec:
            return DocumentExtractionResult(
                status="rejected",
                text="",
                reason=f"extraction_timeout ({timeout_sec}s)",
                page_count=page_count,
            )
        extracted = (page.extract_text() or "").strip()
        if extracted:
            pages_text.append(extracted)

    combined = "\n\n".join(pages_text).strip()
    if not combined:
        return DocumentExtractionResult(
            status="tidak_ada_teks_ekstrak",
            text="",
            reason="scanned_or_image_only_pdf",
            page_count=page_count,
        )
    return DocumentExtractionResult(status="ok", text=combined, page_count=page_count)


def extract_document_text(
    file_path: Path,
    *,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_docx_uncompressed_bytes: int = DEFAULT_MAX_DOCX_UNCOMPRESSED_BYTES,
    max_docx_entries: int = DEFAULT_MAX_DOCX_ENTRIES,
    max_pdf_pages: int = DEFAULT_MAX_PDF_PAGES,
    timeout_sec: float = DEFAULT_EXTRACTION_TIMEOUT_SEC,
) -> DocumentExtractionResult:
    """Extract text offline from `.md`, `.txt`, `.pdf`, or `.docx` with strict safety guards."""
    started_at = time.monotonic()
    if not file_path.is_file():
        return DocumentExtractionResult(status="rejected", text="", reason="file_not_found")

    file_size = file_path.stat().st_size
    if file_size > max_file_bytes:
        return DocumentExtractionResult(
            status="rejected",
            text="",
            reason=f"file_size_exceeded ({file_size} > {max_file_bytes} bytes)",
        )

    suffix = file_path.suffix.lower()
    if suffix in {".md", ".txt"}:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
        if not raw.strip():
            return DocumentExtractionResult(
                status="tidak_ada_teks_ekstrak",
                text="",
                reason="empty_text_file",
            )
        return DocumentExtractionResult(status="ok", text=raw)

    if suffix == ".docx":
        return _extract_docx(
            file_path,
            max_uncompressed_bytes=max_docx_uncompressed_bytes,
            max_entries=max_docx_entries,
            timeout_sec=timeout_sec,
            started_at=started_at,
        )

    if suffix == ".pdf":
        return _extract_pdf(
            file_path,
            max_pdf_pages=max_pdf_pages,
            timeout_sec=timeout_sec,
            started_at=started_at,
        )

    return DocumentExtractionResult(
        status="rejected",
        text="",
        reason=f"unsupported_extension ({suffix})",
    )
