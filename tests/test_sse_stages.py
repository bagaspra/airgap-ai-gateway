"""Layer 2 verification tests for F16: stage-progress guarded SSE on :8001."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from src.assistant.app import create_assistant_app
from src.assistant.guard import UNKNOWN_ANSWER_TEXT
from src.assistant.llm_client import ChatCompletionResult
from src.common.config import AppSettings, get_project_root


class _FakeEmbedClient:
    def embed_texts(self, texts: list[str]) -> np.ndarray:
        out = []
        for text in texts:
            low = text.lower()
            vec = np.array(
                [
                    1.0 if ("air minum" in low or "85%" in low or "d02" in low) else 0.05,
                    1.0 if ("rth" in low or "30%" in low or "i2" in low) else 0.05,
                    0.1,
                ],
                dtype=np.float32,
            )
            norm = float(np.linalg.norm(vec))
            out.append(vec / (norm or 1.0))
        return np.vstack(out)


class _ScriptedChatClient:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    def complete_structured(self, messages: list[dict[str, str]]) -> ChatCompletionResult:
        _ = messages
        return ChatCompletionResult(
            raw_content=json.dumps(self.payload, ensure_ascii=False),
            prompt_tokens=80,
            completion_tokens=20,
            latency_ms=12.0,
        )


def _parse_sse_events(raw_body: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    for block in raw_body.strip().split("\n\n"):
        if not block.strip():
            continue
        evt = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                evt = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            events.append((evt, json.loads("\n".join(data_lines))))
    return events


def _build_test_client(tmp_path: Path, chat_payload: dict[str, object]) -> TestClient:
    root = get_project_root()
    docs_dir = tmp_path / "dokumen"
    docs_dir.mkdir(parents=True, exist_ok=True)
    for src in (root / "data" / "dokumen").iterdir():
        if src.is_file():
            shutil.copy2(src, docs_dir / src.name)

    app = create_assistant_app(
        settings=AppSettings(app_dokumen_api_key="sk-sse-test-secret"),
        root=root,
        docs_dir=docs_dir,
        index_dir=tmp_path / "index",
        outbox_db_path=tmp_path / "outbox.sqlite",
        report_path=tmp_path / "hasil_indikator.json",
        security_log_path=tmp_path / "sec.jsonl",
        embed_client=_FakeEmbedClient(),
        chat_client=_ScriptedChatClient(chat_payload),
    )
    return TestClient(app)


def test_sse_stream_emits_ordered_stages_and_never_leaks_ungrounded_numbers(tmp_path: Path) -> None:
    # 1. Ungrounded LLM output (77% is fabricated) -> guard.py rejects -> ZERO events may leak 77%!
    client = _build_test_client(
        tmp_path / "case1",
        {
            "tahu": True,
            "jawaban": "Target layanan air minum perpipaan adalah 77% penduduk.",
            "sumber": ["D02"],
        },
    )
    resp = client.post(
        "/api/ask/stream",
        json={"question": "Berapa target minimal layanan air minum perpipaan?"},
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers.get("content-type", "")
    assert "77%" not in resp.text

    events = _parse_sse_events(resp.text)
    stage_names = [payload["stage"] for name, payload in events if name == "stage"]
    assert "governance_filter" in stage_names
    assert "hybrid_retrieval" in stage_names
    assert "llm_generation" in stage_names
    assert "citation_number_guard" in stage_names
    assert events[-1][0] == "final"

    final_resp = events[-1][1]["response"]
    assert isinstance(final_resp, dict)
    assert final_resp["tahu"] is False
    assert final_resp["jawaban"] == UNKNOWN_ANSWER_TEXT
    assert final_resp["guard_action"] == "rejected_ungrounded_percentage"


def test_sse_stream_calculator_route_and_accepted_rag_route(tmp_path: Path) -> None:
    client = _build_test_client(
        tmp_path / "case2",
        {
            "tahu": True,
            "jawaban": "Target minimal layanan air minum perpipaan adalah 85% penduduk.",
            "sumber": ["D02"],
        },
    )
    # 1. Calculator route streams calculator_route stage with llm_called=False
    r_calc = client.post(
        "/api/ask/stream",
        json={"question": "Berapa capaian indikator I1 dan I2 pada indikator.csv?"},
    )
    assert r_calc.status_code == 200
    calc_events = _parse_sse_events(r_calc.text)
    assert any(
        name == "stage" and payload.get("stage") == "calculator_route"
        for name, payload in calc_events
    )
    calc_final = calc_events[-1][1]["response"]
    assert isinstance(calc_final, dict)
    assert calc_final["route"] == "calculator"
    assert calc_final["llm_called"] is False
    assert "96.47%" in calc_final["jawaban"]

    # 2. Grounded RAG route streams accepted final answer
    r_rag = client.post(
        "/api/ask/stream",
        json={"question": "Berapa target minimal layanan air minum perpipaan?"},
    )
    assert r_rag.status_code == 200
    rag_events = _parse_sse_events(r_rag.text)
    rag_final = rag_events[-1][1]["response"]
    assert isinstance(rag_final, dict)
    assert rag_final["tahu"] is True
    assert "85%" in rag_final["jawaban"]
