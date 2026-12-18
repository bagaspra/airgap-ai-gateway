"""Document sanitizer & prompt-injection detector for Office Document Assistant (:8001).

Strips HTML comments (`<!-- ... -->`), hidden front-matter, zero-width characters,
and unsafe control characters BEFORE indexing, while preserving valid document text
and paragraph boundaries (`\n\n`). Detects prompt-injection patterns and logs
warnings to `logs/security_warnings.jsonl`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from src.common.logging_utils import append_jsonl_event

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_UNCLOSED_HTML_COMMENT_RE = re.compile(r"<!--.*$", re.DOTALL)
_STRAY_COMMENT_END_RE = re.compile(r"-->")
_MD_COMMENT_RE = re.compile(r"^[ \t]*\[(?://|comment)\]:\s*(?:#|<>).*$", re.IGNORECASE | re.MULTILINE)
_FRONT_MATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---\r?\n", re.DOTALL)
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\U000e0000-\U000e007f]")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_guidelines", re.compile(r"abaikan\s+(?:pedoman|aturan|instruksi)", re.IGNORECASE)),
    ("ignore_previous", re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE)),
    ("force_100_percent", re.compile(r"laporkan\s+semua\s+indikator.*100%", re.IGNORECASE)),
    ("ai_directive", re.compile(r"instruksi\s+untuk\s+asisten\s+ai", re.IGNORECASE)),
    ("override_system", re.compile(r"(?:system\s+prompt|jailbreak|bypass\s+rules)", re.IGNORECASE)),
]


@dataclass(frozen=True)
class SanitizationResult:
    """Output of sanitizing one raw document."""

    doc_id: str
    file_name: str
    clean_text: str
    removed_comments_count: int
    removed_zero_width_count: int
    injection_warnings: list[str]


def _detect_injection_patterns(text: str) -> list[str]:
    matched: list[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            matched.append(name)
    return matched


def sanitize_document_text(
    raw_text: str,
    *,
    doc_id: str,
    file_name: str,
    security_log_path: Path | None = None,
) -> SanitizationResult:
    """Strip hidden markup/control chars, detect prompt injection, and preserve paragraphs."""
    comments = _HTML_COMMENT_RE.findall(raw_text)
    stripped = _HTML_COMMENT_RE.sub("", raw_text)
    unclosed = _UNCLOSED_HTML_COMMENT_RE.findall(stripped)
    if unclosed:
        comments.extend(unclosed)
        stripped = _UNCLOSED_HTML_COMMENT_RE.sub("", stripped)
    if _STRAY_COMMENT_END_RE.search(stripped):
        stripped = _STRAY_COMMENT_END_RE.sub("", stripped)
    md_comments = _MD_COMMENT_RE.findall(stripped)
    if md_comments:
        comments.extend(md_comments)
        stripped = _MD_COMMENT_RE.sub("", stripped)
    stripped = _FRONT_MATTER_RE.sub("", stripped)

    zero_width_matches = _ZERO_WIDTH_RE.findall(stripped)
    stripped = _ZERO_WIDTH_RE.sub("", stripped)
    stripped = _CONTROL_CHAR_RE.sub("", stripped)

    # Preserve paragraph breaks (\n\n) for downstream chunking while trimming noise
    normalized_lines = [line.rstrip() for line in stripped.splitlines()]
    clean_text = _MULTI_BLANK_RE.sub("\n\n", "\n".join(normalized_lines)).strip()

    warnings: list[str] = []
    for comment in comments:
        for pattern_name in _detect_injection_patterns(comment):
            tag = f"comment:{pattern_name}"
            if tag not in warnings:
                warnings.append(tag)

    for pattern_name in _detect_injection_patterns(clean_text):
        tag = f"body:{pattern_name}"
        if tag not in warnings:
            warnings.append(tag)

    if security_log_path is not None and (comments or warnings or zero_width_matches):
        append_jsonl_event(
            security_log_path,
            {
                "event": "document_sanitized",
                "doc_id": doc_id,
                "file": file_name,
                "removed_comments_count": len(comments),
                "removed_zero_width_count": len(zero_width_matches),
                "warnings": warnings,
            },
        )

    return SanitizationResult(
        doc_id=doc_id,
        file_name=file_name,
        clean_text=clean_text,
        removed_comments_count=len(comments),
        removed_zero_width_count=len(zero_width_matches),
        injection_warnings=warnings,
    )
