"""Manifest-driven Document Governance & As-Of Date Filtering (ADR-004).

`config/documents_manifest.yaml` is the authoritative source of truth for
document status (`aktif`, `dicabut`, `perlu_review`), effective dates, and
revocations. Regex extraction proposes revocations/dates on re-index and
reports any disagreement against the manifest without ever mutating it silently.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from src.assistant.parsers import extract_document_text
from src.assistant.sanitizer import SanitizationResult, sanitize_document_text
from src.common.config import (
    DocumentKind,
    DocumentManifestEntry,
    DocumentsManifestConfig,
    DocumentStatus,
    load_documents_manifest,
)

SUPPORTED_DOC_EXTENSIONS = {".md", ".txt", ".pdf", ".docx"}

_DOC_ID_PREFIX_RE = re.compile(r"^(D\d+)(?:_|$)", re.IGNORECASE)
_REVOKES_RE = re.compile(r"(?:mencabut|menggantikan)\s+(D\d+)", re.IGNORECASE)
_EFFECTIVE_ISO_RE = re.compile(r"berlaku(?:\s+mulai)?\s+(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
_EFFECTIVE_ID_RE = re.compile(
    r"berlaku(?:\s+mulai)?\s+(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", re.IGNORECASE
)
_QUERY_YEAR_RE = re.compile(r"\b(20\d{2})\b")
_QUERY_DOC_ID_RE = re.compile(r"\b(D\d+)\b", re.IGNORECASE)

_INDONESIAN_MONTHS = {
    "januari": 1,
    "februari": 2,
    "maret": 3,
    "april": 4,
    "mei": 5,
    "juni": 6,
    "juli": 7,
    "agustus": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "desember": 12,
}


@dataclass(frozen=True)
class GovernedDocument:
    """Sanitized document enriched with authoritative manifest governance metadata."""

    doc_id: str
    file_name: str
    file_path: Path
    jenis: DocumentKind
    status: DocumentStatus
    berlaku_mulai: date | None
    dicabut_oleh: str | None
    revoker_effective_date: date | None
    mencabut: list[str]
    clean_text: str
    sanitization: SanitizationResult
    status_label: str


@dataclass(frozen=True)
class GovernanceDiff:
    """Reported discrepancy between regex-detected document text and manifest."""

    doc_id: str
    file_name: str
    kind: str
    detail: str


@dataclass(frozen=True)
class GovernanceSnapshot:
    """Complete governance scan output across `data/dokumen/`."""

    documents: list[GovernedDocument]
    diffs: list[GovernanceDiff] = field(default_factory=list)


def extract_doc_id(file_path: Path) -> str:
    """Extract canonical document ID (e.g. `D01` from `D01_pedoman_2025.md`)."""
    match = _DOC_ID_PREFIX_RE.match(file_path.stem)
    if match:
        return match.group(1).upper()
    return file_path.stem


def detect_regex_proposals(clean_text: str) -> tuple[list[str], date | None]:
    """Extract proposed revocation targets and effective date from sanitized text."""
    revokes = sorted({m.upper() for m in _REVOKES_RE.findall(clean_text)})
    proposed_date: date | None = None

    iso_match = _EFFECTIVE_ISO_RE.search(clean_text)
    if iso_match:
        try:
            proposed_date = date.fromisoformat(iso_match.group(1))
        except ValueError:
            proposed_date = None
    else:
        id_match = _EFFECTIVE_ID_RE.search(clean_text)
        if id_match:
            day_str, month_name, year_str = id_match.groups()
            month = _INDONESIAN_MONTHS.get(month_name.lower())
            if month is not None:
                try:
                    proposed_date = date(int(year_str), month, int(day_str))
                except ValueError:
                    proposed_date = None
    return revokes, proposed_date


def _build_status_label(
    status: DocumentStatus,
    berlaku_mulai: date | None,
    dicabut_oleh: str | None,
    revoker_effective: date | None = None,
) -> str:
    if status == "aktif":
        return "AKTIF"
    if status == "perlu_review":
        return "PERLU REVIEW (BELUM DI MANIFEST)"
    year_part = f"BERLAKU {berlaku_mulai.year}, " if berlaku_mulai else ""
    since_part = f" SEJAK {revoker_effective.isoformat()}" if revoker_effective else ""
    return f"[{year_part}DICABUT OLEH {dicabut_oleh}{since_part}]"


def load_governed_documents(
    docs_dir: Path,
    *,
    inbox_dir: Path | None = None,
    manifest_path: Path | None = None,
    manifest_override: DocumentsManifestConfig | None = None,
    security_log_path: Path | None = None,
) -> GovernanceSnapshot:
    """Scan `docs_dir` (and optional `inbox_dir`), sanitize each file, apply manifest authority, and report diffs."""
    manifest = manifest_override or load_documents_manifest(manifest_path)
    by_file = {entry.file: (doc_id, entry) for doc_id, entry in manifest.documents.items()}

    documents: list[GovernedDocument] = []
    diffs: list[GovernanceDiff] = []

    files: list[Path] = []
    if docs_dir.is_dir():
        files.extend(
            sorted(
                p
                for p in docs_dir.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED_DOC_EXTENSIONS
            )
        )
    if inbox_dir is not None and inbox_dir.is_dir():
        files.extend(
            sorted(
                p
                for p in inbox_dir.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED_DOC_EXTENSIONS
            )
        )

    if not files and not docs_dir.is_dir() and (inbox_dir is None or not inbox_dir.is_dir()):
        return GovernanceSnapshot(documents=[], diffs=[])

    seen_doc_ids: set[str] = set()

    for file_path in files:
        extraction = extract_document_text(file_path)
        if extraction.status != "ok":
            doc_id = extract_doc_id(file_path)
            diffs.append(
                GovernanceDiff(
                    doc_id=doc_id,
                    file_name=file_path.name,
                    kind=extraction.status,
                    detail=(
                        f"{file_path.name}: {extraction.status} "
                        f"({extraction.reason or 'no_extractable_text'})."
                    ),
                )
            )
            continue

        raw_text = extraction.text
        if file_path.name in by_file:
            doc_id, entry = by_file[file_path.name]
            status: DocumentStatus = entry.status
            jenis: DocumentKind = entry.jenis
            berlaku_mulai = entry.berlaku_mulai
            dicabut_oleh = entry.dicabut_oleh
            mencabut = list(entry.mencabut)
        else:
            doc_id = extract_doc_id(file_path)
            entry = manifest.documents.get(doc_id)
            if entry is not None:
                status = entry.status
                jenis = entry.jenis
                berlaku_mulai = entry.berlaku_mulai
                dicabut_oleh = entry.dicabut_oleh
                mencabut = list(entry.mencabut)
            else:
                status = "perlu_review"
                jenis = "lainnya"
                berlaku_mulai = None
                dicabut_oleh = None
                mencabut = []
                diffs.append(
                    GovernanceDiff(
                        doc_id=doc_id,
                        file_name=file_path.name,
                        kind="unmanifested_file",
                        detail=(
                            f"File {file_path.name} is not in documents_manifest.yaml; "
                            "tagged as perlu_review."
                        ),
                    )
                )

        seen_doc_ids.add(doc_id)
        san = sanitize_document_text(
            raw_text,
            doc_id=doc_id,
            file_name=file_path.name,
            security_log_path=security_log_path,
        )

        # Compare regex proposals against manifest without modifying manifest
        proposed_revokes, proposed_date = detect_regex_proposals(san.clean_text)
        if status == "perlu_review":
            for target_id in proposed_revokes:
                diffs.append(
                    GovernanceDiff(
                        doc_id=doc_id,
                        file_name=file_path.name,
                        kind="proposed_revocation_from_unmanifested",
                        detail=(
                            f"Unmanifested file {file_path.name} proposes revoking {target_id}; "
                            "requires human manifest approval."
                        ),
                    )
                )
        else:
            if set(proposed_revokes) != set(mencabut):
                diffs.append(
                    GovernanceDiff(
                        doc_id=doc_id,
                        file_name=file_path.name,
                        kind="revocation_mismatch",
                        detail=(
                            f"Regex detected mencabut={proposed_revokes} vs "
                            f"manifest mencabut={sorted(mencabut)}."
                        ),
                    )
                )
            if proposed_date is not None and berlaku_mulai is not None and proposed_date != berlaku_mulai:
                diffs.append(
                    GovernanceDiff(
                        doc_id=doc_id,
                        file_name=file_path.name,
                        kind="effective_date_mismatch",
                        detail=(
                            f"Regex detected berlaku_mulai={proposed_date.isoformat()} vs "
                            f"manifest={berlaku_mulai.isoformat()}."
                        ),
                    )
                )
            for target_id in proposed_revokes:
                target_entry = manifest.documents.get(target_id)
                if target_entry and target_entry.status != "dicabut":
                    diffs.append(
                        GovernanceDiff(
                            doc_id=target_id,
                            file_name=target_entry.file,
                            kind="target_not_revoked_in_manifest",
                            detail=(
                                f"{doc_id} proposes revoking {target_id}, but manifest still "
                                f"marks {target_id} as status={target_entry.status!r}."
                            ),
                        )
                    )

        revoker_date = (
            manifest.documents[dicabut_oleh].berlaku_mulai
            if dicabut_oleh and dicabut_oleh in manifest.documents
            else None
        )
        label = _build_status_label(status, berlaku_mulai, dicabut_oleh, revoker_date)

        documents.append(
            GovernedDocument(
                doc_id=doc_id,
                file_name=file_path.name,
                file_path=file_path,
                jenis=jenis,
                status=status,
                berlaku_mulai=berlaku_mulai,
                dicabut_oleh=dicabut_oleh,
                revoker_effective_date=revoker_date,
                mencabut=mencabut,
                clean_text=san.clean_text,
                sanitization=san,
                status_label=label,
            )
        )

    # Report manifest entries whose files are missing on disk
    for doc_id, entry in manifest.documents.items():
        if doc_id not in seen_doc_ids:
            diffs.append(
                GovernanceDiff(
                    doc_id=doc_id,
                    file_name=entry.file,
                    kind="missing_manifest_file",
                    detail=f"Manifest entry {doc_id} ({entry.file}) was not found in {docs_dir}.",
                )
            )

    return GovernanceSnapshot(documents=documents, diffs=diffs)


def filter_documents_for_query(
    documents: list[GovernedDocument],
    query: str,
    *,
    as_of: date | None = None,
    include_review: bool = False,
) -> list[GovernedDocument]:
    """Select documents eligible for retrieval using true `as_of` date & manifest status.

    - Default `as_of` is `date.today()`.
    - If `query` mentions a historical year `< as_of.year` (e.g. "tahun 2025"),
      `effective_as_of` shifts to Dec 31 of that year so rules active then (e.g. D01)
      are selected and future rules not yet effective then (e.g. D02) are excluded.
    - Passing an explicit past `as_of` (e.g. `date(2025, 6, 1)` from the UI date picker)
      evaluates `berlaku_mulai <= effective_as_of < revoker_effective_date` directly.
    - Any document whose `doc_id` is explicitly named in `query` (e.g. "D01" or "D01 dan D02")
      is always included with its governance status label intact.
    """
    reference_date = as_of or date.today()
    mentioned_years = {int(y) for y in _QUERY_YEAR_RE.findall(query)}
    mentioned_doc_ids = {d.upper() for d in _QUERY_DOC_ID_RE.findall(query)}

    past_years = [y for y in mentioned_years if y < reference_date.year]
    effective_as_of = date(min(past_years), 12, 31) if past_years else reference_date

    eligible: list[GovernedDocument] = []
    for doc in documents:
        explicit_doc_match = doc.doc_id.upper() in mentioned_doc_ids
        if explicit_doc_match:
            eligible.append(doc)
            continue

        not_yet_effective = doc.berlaku_mulai is not None and doc.berlaku_mulai > effective_as_of
        if not_yet_effective:
            continue

        if doc.status == "aktif":
            eligible.append(doc)
        elif doc.status == "perlu_review" and include_review:
            eligible.append(doc)
        elif doc.status == "dicabut":
            was_active_on_date = (
                doc.revoker_effective_date is not None
                and effective_as_of < doc.revoker_effective_date
            )
            if was_active_on_date:
                eligible.append(doc)

    return eligible


def approve_document_in_manifest(
    doc_id: str,
    *,
    docs_dir: Path,
    manifest_path: Path,
    file_name: str | None = None,
    jenis: DocumentKind = "lainnya",
    berlaku_mulai: date | None = None,
    catatan: str | None = None,
) -> DocumentManifestEntry:
    """Promote/register `doc_id` as `aktif` in `documents_manifest.yaml` atomically (F15)."""
    normalized_id = doc_id.strip().upper()
    if not normalized_id:
        raise ValueError("doc_id must not be empty.")

    raw: dict[str, Any] = {}
    if manifest_path.is_file():
        loaded = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = dict(loaded)
    docs_map: dict[str, Any] = dict(raw.get("documents") or {})
    existing = dict(docs_map.get(normalized_id) or {})

    resolved_file = file_name or existing.get("file")
    if not resolved_file and docs_dir.is_dir():
        candidates = sorted(
            p.name
            for p in docs_dir.iterdir()
            if p.is_file() and extract_doc_id(p) == normalized_id
        )
        if candidates:
            resolved_file = candidates[0]

    if not resolved_file:
        raise FileNotFoundError(
            f"Could not find a file matching {normalized_id!r} in {docs_dir}; pass --file."
        )
    if not (docs_dir / resolved_file).is_file():
        raise FileNotFoundError(f"Document file not found: {docs_dir / resolved_file}")

    entry_dict: dict[str, Any] = {
        "file": resolved_file,
        "jenis": jenis if file_name or "jenis" not in existing else existing["jenis"],
        "status": "aktif",
    }
    effective_date = berlaku_mulai or existing.get("berlaku_mulai")
    if effective_date is not None:
        entry_dict["berlaku_mulai"] = (
            effective_date.isoformat() if isinstance(effective_date, date) else str(effective_date)
        )
    if catatan:
        entry_dict["catatan"] = catatan
    elif existing.get("catatan"):
        entry_dict["catatan"] = existing["catatan"]
    if existing.get("mencabut"):
        entry_dict["mencabut"] = list(existing["mencabut"])

    docs_map[normalized_id] = entry_dict
    raw["version"] = raw.get("version", 1)
    raw["documents"] = docs_map

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = yaml.safe_dump(raw, sort_keys=False, allow_unicode=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(manifest_path.parent), prefix=".manifest.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(rendered)
        os.replace(tmp_name, manifest_path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)

    raw_eff = entry_dict.get("berlaku_mulai")
    parsed_eff = (
        raw_eff
        if isinstance(raw_eff, date)
        else (date.fromisoformat(str(raw_eff)) if raw_eff else None)
    )
    return DocumentManifestEntry(
        doc_id=normalized_id,
        file=str(entry_dict["file"]),
        jenis=entry_dict["jenis"],
        status="aktif",
        berlaku_mulai=parsed_eff,
        mencabut=list(entry_dict.get("mencabut") or []),
        catatan=entry_dict.get("catatan"),
    )
