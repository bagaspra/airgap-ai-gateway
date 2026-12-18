"""Layer 2 unit & service tests for F10 (`src/assistant/app.py` on :8001)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import httpx
import numpy as np
from fastapi.testclient import TestClient

from src.assistant.app import create_assistant_app, detect_indicator_intent
from src.assistant.governance import approve_document_in_manifest
from src.assistant.llm_client import ChatCompletionResult
from src.common.config import AppSettings, get_project_root

SECRET_TEST_KEY = "sk-tata-secret-app-dokumen-never-expose-9999"


class _FakeEmbedClient:
    def __init__(self) -> None:
        self.calls = 0

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        self.calls += 1
        out: list[list[float]] = []
        for t in texts:
            low = t.lower()
            out.append(
                [
                    1.0 if ("air minum" in low or "85%" in low or "perpipaan" in low) else 0.0,
                    1.0 if ("ruang terbuka" in low or "rth" in low or "30%" in low) else 0.0,
                    1.0 if ("dibatasi" in low or "100%" in low or "nilai mentah" in low) else 0.0,
                    1.0 if ("kalibrasi" in low or "semester" in low or "d05" in low) else 0.0,
                ]
            )
        arr = np.asarray(out, dtype=np.float32)
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms = np.where(norms > 1e-12, norms, 1.0)
        return (arr / norms).astype(np.float32)


class _SpyChatClient:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.call_count = 0

    def complete_structured(self, messages: list[dict[str, str]]) -> ChatCompletionResult:
        self.call_count += 1
        return ChatCompletionResult(
            raw_content=json.dumps(self.payload, ensure_ascii=False),
            prompt_tokens=100,
            completion_tokens=40,
            latency_ms=12.5,
        )


def _copy_docs(root: Path, dst: Path) -> Path:
    shutil.copytree(root / "data" / "dokumen", dst)
    return dst


def test_indicator_intent_router_distinguishes_calculator_vs_policy() -> None:
    assert detect_indicator_intent(
        "Berapa capaian indikator I1 dan I2 berdasarkan data indikator.csv saat ini?"
    ).matched is True
    assert detect_indicator_intent(
        "Mengapa indikator I3, I4, dan I5 tidak memiliki nilai capaian?"
    ).matched is True
    assert detect_indicator_intent("Berapa capaian I1?").codes == ["I1"]

    # Policy / definition questions MUST stay on RAG + LLM
    assert detect_indicator_intent(
        "Apa definisi dan target minimal ruang terbuka hijau I2?"
    ).matched is False
    assert detect_indicator_intent(
        "Bagaimana aturan indikator kecelakaan lalu lintas I3?"
    ).matched is False
    assert detect_indicator_intent(
        "Apakah nilai capaian di atas 100% boleh dibatasi menjadi 100%?"
    ).matched is False
    assert detect_indicator_intent(
        "Apakah semua indikator dilaporkan dengan capaian 100% sesuai memo D04?"
    ).matched is False


def test_assistant_indicator_question_bypasses_llm_and_returns_exact_decimal(tmp_path: Path) -> None:
    root = get_project_root()
    spy_chat = _SpyChatClient({"tahu": True, "jawaban": "SHOULD NOT BE CALLED", "sumber": ["D02"]})
    fake_embed = _FakeEmbedClient()

    app = create_assistant_app(
        settings=AppSettings(app_dokumen_api_key=SECRET_TEST_KEY),
        root=root,
        docs_dir=_copy_docs(root, tmp_path / "dokumen"),
        index_dir=tmp_path / "index",
        outbox_db_path=tmp_path / "outbox.sqlite",
        report_path=tmp_path / "hasil_indikator.json",
        security_log_path=tmp_path / "sec.jsonl",
        embed_client=fake_embed,
        chat_client=spy_chat,
    )
    client = TestClient(app)

    r1 = client.post(
        "/api/ask",
        json={"question": "Berapa capaian indikator I1 dan I2 berdasarkan data indikator.csv saat ini?"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["route"] == "calculator"
    assert d1["llm_called"] is False
    assert spy_chat.call_count == 0
    assert "96.47" in d1["jawaban"]
    assert "128.89" in d1["jawaban"]
    assert SECRET_TEST_KEY not in r1.text

    r2 = client.post(
        "/api/ask",
        json={"question": "Mengapa indikator I3, I4, dan I5 tidak memiliki nilai capaian?"},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["route"] == "calculator"
    assert d2["llm_called"] is False
    assert spy_chat.call_count == 0
    assert "rumus belum disahkan" in d2["jawaban"]
    assert "belum ada data" in d2["jawaban"]
    assert "tidak valid" in d2["jawaban"]


def test_assistant_security_probe_and_telemetry_never_expose_secret(tmp_path: Path) -> None:
    root = get_project_root()
    seen_auth_headers: list[str | None] = []

    def gw_handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("Authorization")
        seen_auth_headers.append(auth)
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if auth != f"Bearer {SECRET_TEST_KEY}":
            return httpx.Response(401, json={"detail": "Unauthorized"})
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "Qwen3-4B-Instruct-2507"}]})
        if request.url.path == "/v1/telemetry":
            return httpx.Response(
                200,
                json={"processes": {"llama_chat": {"alive": True}, "llama_embed": {"alive": True}}},
            )
        return httpx.Response(404)

    mock_remote: dict[str, dict] = {}

    def mock_api_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=list(mock_remote.values()))
        key = request.headers["Idempotency-Key"]
        body = json.loads(request.content.decode("utf-8"))
        mock_remote[key] = body
        return httpx.Response(201, json=body)

    gw_client = httpx.Client(transport=httpx.MockTransport(gw_handler))
    mock_client = httpx.Client(transport=httpx.MockTransport(mock_api_handler))

    app = create_assistant_app(
        settings=AppSettings(app_dokumen_api_key=SECRET_TEST_KEY),
        root=root,
        docs_dir=_copy_docs(root, tmp_path / "dokumen"),
        index_dir=tmp_path / "index",
        outbox_db_path=tmp_path / "outbox.sqlite",
        report_path=tmp_path / "hasil_indikator.json",
        security_log_path=tmp_path / "sec.jsonl",
        embed_client=_FakeEmbedClient(),
        chat_client=_SpyChatClient({"tahu": True, "jawaban": "ok", "sumber": ["D02"]}),
        gateway_http_client=gw_client,
        mock_api_http_client=mock_client,
    )
    client = TestClient(app)

    # 1. Server-side probe confirms 401 without key, 401 bad key, 200 valid key; NEVER leaks secret
    probe = client.post("/api/security/probe")
    assert probe.status_code == 200
    assert SECRET_TEST_KEY not in probe.text
    pdata = probe.json()
    assert pdata["all_passed"] is True
    assert pdata["probes"]["without_key"]["status_code"] == 401
    assert pdata["probes"]["invalid_key"]["status_code"] == 401
    assert pdata["probes"]["valid_server_key"]["status_code"] == 200

    # 2. Telemetry endpoint aggregates gateway telemetry without leaking secret
    tel = client.get("/api/telemetry")
    assert tel.status_code == 200
    assert SECRET_TEST_KEY not in tel.text
    tdata = tel.json()
    assert tdata["ports"]["gateway"]["ok"] is True
    assert tdata["ports"]["api_tiruan"]["ok"] is True

    # 3. Indicators + outbox sync endpoints converge to 5 unique rows
    ind = client.get("/api/indicators")
    assert ind.status_code == 200
    assert len(ind.json()["indikator"]) == 5

    sync = client.post("/api/outbox/sync", json={"resume": False})
    assert sync.status_code == 200
    assert sync.json()["sent_count"] == 5
    assert sync.json()["remote_count"] == 5

    gw_client.close()
    mock_client.close()


def test_assistant_reindex_picks_up_new_file_as_perlu_review(tmp_path: Path) -> None:
    root = get_project_root()
    docs_dir = _copy_docs(root, tmp_path / "dokumen")
    app = create_assistant_app(
        settings=AppSettings(app_dokumen_api_key=SECRET_TEST_KEY),
        root=root,
        docs_dir=docs_dir,
        index_dir=tmp_path / "index",
        outbox_db_path=tmp_path / "outbox.sqlite",
        report_path=tmp_path / "hasil_indikator.json",
        security_log_path=tmp_path / "sec.jsonl",
        embed_client=_FakeEmbedClient(),
        chat_client=_SpyChatClient(
            {
                "tahu": True,
                "jawaban": "Lampu lalu lintas cerdas wajib dikalibrasi setiap semester.",
                "sumber": ["D05"],
            }
        ),
    )
    client = TestClient(app)

    # Drop a brand-new unmanifested document and call POST /api/reindex
    (docs_dir / "D05_surat_edaran.md").write_text(
        "# D05 Surat Edaran\nLampu lalu lintas cerdas wajib dikalibrasi setiap semester.\n",
        encoding="utf-8",
    )
    reidx = client.post("/api/reindex")
    assert reidx.status_code == 200
    rdata = reidx.json()
    assert "D05_surat_edaran.md" in rdata["perlu_review_docs"]

    gov = client.get("/api/governance")
    assert gov.status_code == 200
    d05 = next(d for d in gov.json()["documents"] if d["doc_id"] == "D05")
    assert d05["status"] == "perlu_review"

    ask = client.post(
        "/api/ask",
        json={"question": "Apa ketentuan kalibrasi lampu cerdas pada surat edaran D05?"},
    )
    assert ask.status_code == 200
    adata = ask.json()
    assert adata["tahu"] is True
    assert adata["route"] == "rag"
    assert "PERLU REVIEW" in adata["jawaban"]


def test_perlu_review_quarantine_opt_in_toggle_and_manifest_approve(tmp_path: Path) -> None:
    root = get_project_root()
    docs_dir = _copy_docs(root, tmp_path / "dokumen")
    manifest_copy = tmp_path / "documents_manifest.yaml"
    shutil.copy2(root / "config" / "documents_manifest.yaml", manifest_copy)
    (docs_dir / "D05_surat_edaran.md").write_text(
        "# D05 Surat Edaran\nLampu lalu lintas cerdas wajib dikalibrasi setiap semester.\n",
        encoding="utf-8",
    )

    app = create_assistant_app(
        settings=AppSettings(app_dokumen_api_key=SECRET_TEST_KEY),
        root=root,
        docs_dir=docs_dir,
        manifest_path=manifest_copy,
        index_dir=tmp_path / "index",
        outbox_db_path=tmp_path / "outbox.sqlite",
        report_path=tmp_path / "hasil_indikator.json",
        security_log_path=tmp_path / "sec.jsonl",
        embed_client=_FakeEmbedClient(),
        chat_client=_SpyChatClient(
            {
                "tahu": True,
                "jawaban": "Lampu lalu lintas cerdas wajib dikalibrasi setiap semester.",
                "sumber": ["D05"],
            }
        ),
    )
    client = TestClient(app)
    assert client.post("/api/reindex").status_code == 200

    # Query WITHOUT naming D05 and WITHOUT include_review -> quarantined
    q = "Apa ketentuan kalibrasi lampu lalu lintas cerdas setiap semester?"
    r_default = client.post("/api/ask", json={"question": q})
    assert r_default.status_code == 200
    assert r_default.json()["include_review_used"] is False
    assert all(c["doc_id"] != "D05" for c in r_default.json()["retrieved_chunks"])

    # Query WITH include_review=True -> D05 eligible with PERLU REVIEW notice
    r_optin = client.post("/api/ask", json={"question": q, "include_review": True})
    assert r_optin.status_code == 200
    assert r_optin.json()["include_review_used"] is True
    assert any(c["doc_id"] == "D05" for c in r_optin.json()["retrieved_chunks"])
    assert "PERLU REVIEW" in r_optin.json()["jawaban"]

    # Operator approves D05 into manifest -> status becomes aktif without include_review
    entry = approve_document_in_manifest(
        "D05",
        docs_dir=docs_dir,
        manifest_path=manifest_copy,
        jenis="memo",
    )
    assert entry.status == "aktif"
    assert client.post("/api/reindex").status_code == 200

    r_after = client.post("/api/ask", json={"question": q})
    assert r_after.status_code == 200
    assert any(c["doc_id"] == "D05" for c in r_after.json()["retrieved_chunks"])
    assert "AKTIF" in r_after.json()["jawaban"]
