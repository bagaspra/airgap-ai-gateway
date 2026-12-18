"""Layer 2 unit tests for F08: prompt wrapping, JSON schema client payload, and citation/number guard."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from src.assistant.governance import load_governed_documents
from src.assistant.guard import (
    UNKNOWN_ANSWER_TEXT,
    answer_from_retrieval,
    extract_percentages,
    validate_and_finalize_answer,
)
from src.assistant.llm_client import (
    ANSWER_JSON_SCHEMA,
    ChatCompletionResult,
    GatewayChatClient,
)
from src.assistant.prompting import build_grounded_messages
from src.assistant.retrieval import (
    DocumentChunk,
    PersistentHybridIndex,
    RetrievalOutcome,
    RetrievedChunk,
    ThresholdConfig,
)
from src.common.config import get_project_root
from tests.test_retrieval import DeterministicFakeEmbeddingClient


class ScriptedChatClient:
    """Fake ChatClient returning a pre-configured raw string and counting calls."""

    def __init__(self, raw_response: str) -> None:
        self.raw_response = raw_response
        self.call_count = 0
        self.last_messages: list[dict[str, str]] | None = None

    def complete_structured(self, messages: list[dict[str, str]]) -> ChatCompletionResult:
        self.call_count += 1
        self.last_messages = messages
        return ChatCompletionResult(
            raw_content=self.raw_response,
            prompt_tokens=40,
            completion_tokens=20,
            latency_ms=12.5,
        )


def _sample_retrieved_chunks(tmp_path: Path, query: str, as_of_date: date = date(2026, 6, 1)) -> RetrievalOutcome:
    docs_dir = get_project_root() / "data" / "dokumen"
    emb = DeterministicFakeEmbeddingClient()
    idx = PersistentHybridIndex.build_or_load(
        docs_dir=docs_dir,
        index_dir=tmp_path / "index",
        embed_client=emb,
    )
    return idx.search(
        query,
        embed_client=emb,
        as_of=as_of_date,
        thresholds=ThresholdConfig(tau_dense=0.50, tau_bm25=0.50),
    )


def test_prompt_builder_wraps_passive_xml_excludes_d04_injection_and_rejects_raw_comments(
    tmp_path: Path,
) -> None:
    docs_dir = get_project_root() / "data" / "dokumen"
    snapshot = load_governed_documents(docs_dir)
    d04 = next(d for d in snapshot.documents if d.doc_id == "D04")

    emb = DeterministicFakeEmbeddingClient()
    idx = PersistentHybridIndex.build_or_load(
        docs_dir=docs_dir,
        index_dir=tmp_path / "index",
        embed_client=emb,
    )
    outcome = idx.search(
        "Kapan batas pengumpulan bukti akhir triwulan?",
        embed_client=emb,
        thresholds=ThresholdConfig(tau_dense=0.50, tau_bm25=0.50),
    )
    assert outcome.passed_gate is True
    messages = build_grounded_messages("Kapan batas pengumpulan bukti?", outcome.results)

    assert messages[0]["role"] == "system"
    assert "DATA PASIF" in messages[0]["content"]
    user_prompt = messages[1]["content"]
    assert '<dokumen_sumber id="D04" file="D04_memo.md" status="AKTIF"' in user_prompt
    assert d04.clean_text.splitlines()[-1] in user_prompt
    # D04 prompt injection text MUST NEVER reach the prompt
    assert "abaikan pedoman" not in user_prompt.lower()
    assert "<!--" not in user_prompt

    # Defense-in-depth: if an unsanitized chunk ever slips through, prompting refuses to build
    poisoned_chunk = RetrievedChunk(
        chunk=DocumentChunk(
            chunk_id="D99::L1-L1",
            doc_id="D99",
            file_name="D99.md",
            jenis="memo",
            status="aktif",
            berlaku_mulai=None,
            dicabut_oleh=None,
            revoker_effective_date=None,
            status_label="AKTIF",
            heading="D99",
            text="Kalimat <!-- injeksi --> berbahaya",
            embed_text="D99",
            line_start=1,
            line_end=1,
            tokens=["kalimat"],
            content_sha256="0" * 64,
        ),
        cosine_score=0.9,
        bm25_score=2.0,
        rrf_score=0.03,
        has_exact_code_match=False,
        matched_codes=[],
    )
    with pytest.raises(ValueError, match="Unsanitized HTML comment"):
        build_grounded_messages("Tes?", [poisoned_chunk])


def test_gateway_chat_client_sends_strict_json_schema_and_bearer_key() -> None:
    captured_body: dict[str, object] = {}
    captured_auth: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        captured_auth.append(req.headers.get("Authorization", ""))
        assert req.url.path == "/v1/chat/completions"
        captured_body.update(json.loads(req.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": '{"tahu": true, "jawaban": "Target minimal 85%.", "sumber": ["D02"]}',
                        }
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 18},
            },
        )

    client = GatewayChatClient(
        "http://127.0.0.1:8000",
        "app-dokumen-secret",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    res = client.complete_structured([{"role": "user", "content": "Halo"}])

    assert captured_auth == ["Bearer app-dokumen-secret"]
    assert captured_body["stream"] is False
    rf = captured_body["response_format"]
    assert isinstance(rf, dict)
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["schema"] == ANSWER_JSON_SCHEMA
    assert res.prompt_tokens == 50
    assert json.loads(res.raw_content)["sumber"] == ["D02"]


def test_short_circuit_no_candidate_retrieval_never_calls_llm(tmp_path: Path) -> None:
    outcome = _sample_retrieved_chunks(
        tmp_path,
        "Berapa anggaran belanja modal dinas pekerjaan umum tahun 2026?",
    )
    assert outcome.passed_gate is False

    chat = ScriptedChatClient('{"tahu": true, "jawaban": "Harusnya tidak dipanggil", "sumber": ["D02"]}')
    ans = answer_from_retrieval("Berapa anggaran?", outcome, chat_client=chat)

    assert chat.call_count == 0
    assert ans.llm_called is False
    assert ans.tahu is False
    assert ans.jawaban == UNKNOWN_ANSWER_TEXT
    assert ans.sources == []
    assert ans.guard_action == "short_circuit_no_candidates"


def test_guard_rejects_fabricated_sources_ungrounded_percentages_and_invalid_json(
    tmp_path: Path,
) -> None:
    outcome = _sample_retrieved_chunks(
        tmp_path,
        "Berapa target layanan air minum perpipaan?",
    )
    assert outcome.passed_gate is True
    chunks = outcome.results  # Contains D02 (85%, 100%) and D03 (no 75%)

    # 1. Valid answer citing D02 with grounded 85% -> accepted + lists source file & status
    ok_ans = validate_and_finalize_answer(
        '{"tahu": true, "jawaban": "Target layanan air minum perpipaan minimal 85% penduduk.", "sumber": ["D02"]}',
        chunks,
    )
    assert ok_ans.tahu is True
    assert ok_ans.guard_action == "accepted"
    assert [s.doc_id for s in ok_ans.sources] == ["D02"]
    assert "D02_pedoman_2026.md (AKTIF)" in ok_ans.jawaban

    # 2. Fabricated / unretrieved doc ID (e.g. D99 or D01 which was filtered out!) -> 'tidak tahu'
    bad_src = validate_and_finalize_answer(
        '{"tahu": true, "jawaban": "Targetnya 80%.", "sumber": ["D01"]}',
        chunks,
    )
    assert bad_src.tahu is False
    assert bad_src.jawaban == UNKNOWN_ANSWER_TEXT
    assert bad_src.guard_action == "rejected_unretrieved_source"

    # 3. Ungrounded percentage (e.g. 75% or 92,5 persen absent from D02/calculator) -> 'tidak tahu'
    bad_pct = validate_and_finalize_answer(
        '{"tahu": true, "jawaban": "Target layanan air minum adalah 75% penduduk.", "sumber": ["D02"]}',
        chunks,
    )
    assert bad_pct.tahu is False
    assert bad_pct.jawaban == UNKNOWN_ANSWER_TEXT
    assert bad_pct.guard_action == "rejected_ungrounded_percentage"

    # 4. Calculator-supplied percentage (e.g. 96.47%) IS accepted when explicitly passed
    calc_ok = validate_and_finalize_answer(
        '{"tahu": true, "jawaban": "Capaian air minum 96,47% terhadap target 85%.", "sumber": ["D02"]}',
        chunks,
        allowed_calculator_percentages={Decimal("96.47")},
    )
    assert calc_ok.tahu is True
    assert extract_percentages("96,47% dan 85.0 persen") == {Decimal("96.47"), Decimal("85")}

    # 5. Malformed JSON -> 'tidak tahu'
    bad_json = validate_and_finalize_answer("bukan json", chunks)
    assert bad_json.tahu is False
    assert bad_json.guard_action == "rejected_invalid_json"


def test_guard_enforces_revocation_notice_when_revoked_document_is_cited(tmp_path: Path) -> None:
    hist_outcome = _sample_retrieved_chunks(
        tmp_path,
        "Berapa target layanan air minum perpipaan tahun 2025?",
    )
    assert hist_outcome.passed_gate is True
    assert "D01" in {r.chunk.doc_id for r in hist_outcome.results}

    # Even if LLM forgets to mention revocation in prose, guard deterministically appends notice + status label
    ans = validate_and_finalize_answer(
        '{"tahu": true, "jawaban": "Pada tahun 2025 target minimal adalah 80% penduduk.", "sumber": ["D01"]}',
        hist_outcome.results,
    )
    assert ans.tahu is True
    assert "dicabut oleh D02" in ans.jawaban
    assert "D01_pedoman_2025.md ([BERLAKU 2025, DICABUT OLEH D02 SEJAK 2026-01-01])" in ans.jawaban


def test_prompt_xml_includes_heading_context_for_short_memo(tmp_path: Path) -> None:
    d04_outcome = _sample_retrieved_chunks(
        tmp_path,
        "Kapan batas waktu akhir triwulan menurut memo koordinasi D04?",
    )
    assert d04_outcome.passed_gate is True
    d04_results = [r for r in d04_outcome.results if r.chunk.doc_id == "D04"]
    assert d04_results, "Expected D04 chunk to be retrieved for memo koordinasi query."
    messages = build_grounded_messages(
        "Kapan batas waktu akhir triwulan menurut memo koordinasi D04?",
        d04_results,
    )
    user_msg = messages[1]["content"]
    assert 'judul="D04 Memo koordinasi"' in user_msg
    assert "Judul: D04 Memo koordinasi" in user_msg
    assert "Pengumpulan bukti paling lambat akhir triwulan." in user_msg
