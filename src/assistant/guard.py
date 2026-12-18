"""Deterministic post-generation citation & number guard + grounded Q&A pipeline (F08).

Enforces ADR-005 after LLM generation:
1. Empty/rejected retrieval short-circuits directly to `"tidak tahu"` with ZERO LLM call.
2. Raw LLM output must parse as strict JSON matching `LLMJsonPayload` (`tahu`, `jawaban`, `sumber`).
3. Every entry in `sumber` MUST belong to the retrieved chunk set; any fabricated or
   unretrieved source rejects the entire answer -> `"tidak tahu"`.
4. Any percentage (`%` / `persen`) in `jawaban` that does not appear in the cited
   retrieved chunks (or explicitly supplied calculator percentages) rejects the answer
   -> `"tidak tahu"`.
5. Citations to `dicabut` or `perlu_review` documents are guaranteed to carry explicit
   governance notices, and every accepted answer lists its source files with their status.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, ValidationError

from src.assistant.llm_client import ChatClient
from src.assistant.prompting import build_grounded_messages
from src.assistant.retrieval import RetrievalOutcome, RetrievedChunk

UNKNOWN_ANSWER_TEXT = "Saya tidak tahu; tidak ada dasar di dokumen yang berlaku."

_PERCENTAGE_RE = re.compile(
    r"(?<![A-Za-z0-9_])(\d+(?:[.,]\d+)?)\s*(?:%|persen\b)",
    re.IGNORECASE,
)
_THOUSANDS_DOT_RE = re.compile(r"(?<=\d)\.(?=\d{3}(?!\d))")
_LIST_ENUM_RE = re.compile(r"(?m)^\s*\d+[.)]\s+")
_STANDALONE_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:[.,]\d+)?)(?![A-Za-z0-9_])")


class LLMJsonPayload(BaseModel):
    """Strict Pydantic contract for `response_format` JSON output."""

    model_config = ConfigDict(extra="forbid", strict=True)

    tahu: bool
    jawaban: str
    sumber: list[str]


@dataclass(frozen=True)
class CitedSource:
    """Verified source document cited by an accepted answer."""

    doc_id: str
    file_name: str
    status: str
    status_label: str
    dicabut_oleh: str | None


@dataclass(frozen=True)
class GuardedAnswer:
    """Final validated answer returned to the user/API."""

    tahu: bool
    jawaban: str
    raw_jawaban: str
    sources: list[CitedSource]
    llm_called: bool
    guard_action: str


def extract_percentages(text: str) -> set[Decimal]:
    """Extract normalized `Decimal` percentage values (e.g. `85%`, `96,47 persen`) from `text`."""
    values: set[Decimal] = set()
    for raw_num in _PERCENTAGE_RE.findall(text):
        normalized = raw_num.replace(",", ".")
        try:
            # normalize() collapses Decimal('85.00') and Decimal('85') to identical representation
            values.add(Decimal(normalized).normalize())
        except InvalidOperation:
            continue
    return values


def extract_standalone_numbers(text: str) -> set[Decimal]:
    """Extract normalized standalone numbers (e.g. `1.000`, `2026`, `1,3`) excluding IDs and list prefixes."""
    without_lists = _LIST_ENUM_RE.sub(" ", text)
    normalized_text = _THOUSANDS_DOT_RE.sub("", without_lists)
    values: set[Decimal] = set()
    for raw_num in _STANDALONE_NUMBER_RE.findall(normalized_text):
        cleaned = raw_num.replace(",", ".")
        try:
            values.add(Decimal(cleaned).normalize())
        except InvalidOperation:
            continue
    return values


def _unknown_result(*, llm_called: bool, guard_action: str, raw_jawaban: str = "") -> GuardedAnswer:
    return GuardedAnswer(
        tahu=False,
        jawaban=UNKNOWN_ANSWER_TEXT,
        raw_jawaban=raw_jawaban,
        sources=[],
        llm_called=llm_called,
        guard_action=guard_action,
    )


def _resolve_source_id(
    raw_ref: str,
    by_doc_id: dict[str, CitedSource],
    by_file_name: dict[str, CitedSource],
) -> CitedSource | None:
    cleaned = raw_ref.strip()
    if not cleaned:
        return None
    upper = cleaned.upper()
    if upper in by_doc_id:
        return by_doc_id[upper]
    lower = cleaned.lower()
    if lower in by_file_name:
        return by_file_name[lower]
    return None


def validate_and_finalize_answer(
    raw_llm_content: str,
    retrieved_chunks: list[RetrievedChunk],
    *,
    allowed_calculator_percentages: set[Decimal] | None = None,
) -> GuardedAnswer:
    """Validate LLM JSON output against retrieved chunks and enrich with source/status labels."""
    try:
        parsed_obj = json.loads(raw_llm_content)
        payload = LLMJsonPayload.model_validate(parsed_obj)
    except (ValueError, ValidationError):
        return _unknown_result(
            llm_called=True,
            guard_action="rejected_invalid_json",
            raw_jawaban=raw_llm_content,
        )

    clean_body = payload.jawaban.strip()
    if not payload.tahu:
        return _unknown_result(
            llm_called=True,
            guard_action="model_abstained",
            raw_jawaban=clean_body,
        )

    if not clean_body or not payload.sumber:
        return _unknown_result(
            llm_called=True,
            guard_action="rejected_empty_sources",
            raw_jawaban=clean_body,
        )

    # Index retrieved documents so only retrieved doc IDs / filenames can be cited
    by_doc_id: dict[str, CitedSource] = {}
    by_file_name: dict[str, CitedSource] = {}
    chunks_by_doc_id: dict[str, list[RetrievedChunk]] = {}
    for item in retrieved_chunks:
        c = item.chunk
        doc_key = c.doc_id.upper()
        chunks_by_doc_id.setdefault(doc_key, []).append(item)
        if doc_key not in by_doc_id:
            src = CitedSource(
                doc_id=c.doc_id,
                file_name=c.file_name,
                status=c.status,
                status_label=c.status_label,
                dicabut_oleh=c.dicabut_oleh,
            )
            by_doc_id[doc_key] = src
            by_file_name[c.file_name.lower()] = src

    resolved_sources: list[CitedSource] = []
    seen_doc_ids: set[str] = set()
    for raw_ref in payload.sumber:
        resolved = _resolve_source_id(raw_ref, by_doc_id, by_file_name)
        if resolved is None:
            return _unknown_result(
                llm_called=True,
                guard_action="rejected_unretrieved_source",
                raw_jawaban=clean_body,
            )
        if resolved.doc_id not in seen_doc_ids:
            seen_doc_ids.add(resolved.doc_id)
            resolved_sources.append(resolved)

    # Verify every percentage AND standalone number in jawaban exists in CITED retrieved chunks
    answer_pcts = extract_percentages(clean_body)
    if answer_pcts:
        grounded_pcts: set[Decimal] = set()
        for src in resolved_sources:
            for item in chunks_by_doc_id.get(src.doc_id.upper(), []):
                grounded_pcts.update(extract_percentages(item.chunk.text))
                grounded_pcts.update(extract_percentages(item.chunk.heading))
        if allowed_calculator_percentages:
            grounded_pcts.update(d.normalize() for d in allowed_calculator_percentages)

        if not answer_pcts.issubset(grounded_pcts):
            return _unknown_result(
                llm_called=True,
                guard_action="rejected_ungrounded_percentage",
                raw_jawaban=clean_body,
            )

    answer_nums = extract_standalone_numbers(clean_body)
    if answer_nums:
        grounded_nums: set[Decimal] = set()
        for src in resolved_sources:
            for item in chunks_by_doc_id.get(src.doc_id.upper(), []):
                grounded_nums.update(extract_standalone_numbers(item.chunk.text))
                grounded_nums.update(extract_standalone_numbers(item.chunk.heading))
                # Also allow dates/years appearing in governance status label (e.g. 2026-01-01)
                grounded_nums.update(extract_standalone_numbers(item.chunk.status_label))
        if allowed_calculator_percentages:
            grounded_nums.update(d.normalize() for d in allowed_calculator_percentages)

        if not answer_nums.issubset(grounded_nums):
            return _unknown_result(
                llm_called=True,
                guard_action="rejected_ungrounded_number",
                raw_jawaban=clean_body,
            )

    # Enforce governance notices for revoked or perlu_review citations
    notices: list[str] = []
    lower_body = clean_body.lower()
    for src in resolved_sources:
        if src.status == "dicabut":
            revoker_info = f" oleh {src.dicabut_oleh}" if src.dicabut_oleh else ""
            if "dicabut" not in lower_body or (
                src.dicabut_oleh and src.dicabut_oleh.lower() not in lower_body
            ):
                notices.append(
                    f"Catatan Governance: Dokumen {src.doc_id} ({src.file_name}) sudah dicabut{revoker_info}."
                )
        elif src.status == "perlu_review" and "perlu review" not in lower_body:
            notices.append(
                f"Catatan Governance: Dokumen {src.doc_id} ({src.file_name}) berstatus PERLU REVIEW (belum disahkan di manifest)."
            )

    source_list_str = ", ".join(f"{s.file_name} ({s.status_label})" for s in resolved_sources)
    parts = [clean_body, *notices, f"Sumber: {source_list_str}"]
    final_text = "\n\n".join(parts)

    return GuardedAnswer(
        tahu=True,
        jawaban=final_text,
        raw_jawaban=clean_body,
        sources=resolved_sources,
        llm_called=True,
        guard_action="accepted",
    )


def answer_from_retrieval(
    question: str,
    retrieval: RetrievalOutcome,
    *,
    chat_client: ChatClient,
    allowed_calculator_percentages: set[Decimal] | None = None,
) -> GuardedAnswer:
    """Run grounded answer generation from `RetrievalOutcome`, short-circuiting if empty."""
    if not retrieval.passed_gate or not retrieval.results:
        return _unknown_result(
            llm_called=False,
            guard_action="short_circuit_no_candidates",
        )

    messages = build_grounded_messages(question, retrieval.results)
    completion = chat_client.complete_structured(messages)
    return validate_and_finalize_answer(
        completion.raw_content,
        retrieval.results,
        allowed_calculator_percentages=allowed_calculator_percentages,
    )
