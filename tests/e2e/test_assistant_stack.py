"""Layer 3 Full-Stack E2E test for F10 across all 5 processes (:8081, :8082, :8000, :8099, :8001)."""

from __future__ import annotations

import httpx

import manage
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_full_five_process_offline_stack() -> None:
    root = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()
    manage.stop_all_services(root=root, settings=settings)

    try:
        specs = manage.start_services(settings, assets, root=root, variant="vulkan")
        started_names = {s.name for s in specs}
        assert started_names == {"llama_chat", "llama_embed", "gateway", "api_tiruan", "assistant"}

        base = f"http://{settings.assistant_host}:{settings.assistant_port}"
        with httpx.Client(timeout=60.0, trust_env=False) as client:
            # 1. Health & Governance
            rh = client.get(f"{base}/health")
            assert rh.status_code == 200
            assert rh.json()["status"] == "ok"

            rg = client.get(f"{base}/api/governance")
            assert rg.status_code == 200
            doc_ids = {d["doc_id"] for d in rg.json()["documents"]}
            assert {"D01", "D02", "D03", "D04"} <= doc_ids

            # 2. Indicator intent routing -> deterministic calculator (ZERO LLM call)
            r_ind = client.post(
                f"{base}/api/ask",
                json={
                    "question": "Berapa capaian indikator I1 dan I2 berdasarkan data indikator.csv saat ini?"
                },
            )
            assert r_ind.status_code == 200
            d_ind = r_ind.json()
            assert d_ind["route"] == "calculator"
            assert d_ind["llm_called"] is False
            assert "96.47" in d_ind["jawaban"]
            assert "128.89" in d_ind["jawaban"]

            # 3. Grounded RAG Q&A -> live Qwen3-4B via Gateway :8000
            r_rag = client.post(
                f"{base}/api/ask",
                json={
                    "question": "Berapa target minimal layanan air minum perpipaan yang berlaku saat ini?"
                },
            )
            assert r_rag.status_code == 200
            d_rag = r_rag.json()
            assert d_rag["route"] == "rag"
            assert d_rag["tahu"] is True
            assert "85%" in d_rag["jawaban"]
            assert {s["doc_id"] for s in d_rag["sources"]} & {"D02", "D03"}

            # 4. Out-of-domain -> short-circuit 'tidak tahu' without calling LLM
            r_ood = client.post(
                f"{base}/api/ask",
                json={"question": "Berapa anggaran belanja modal dinas pekerjaan umum tahun 2026?"},
            )
            assert r_ood.status_code == 200
            d_ood = r_ood.json()
            assert d_ood["tahu"] is False
            assert d_ood["llm_called"] is False
            assert "tidak tahu" in d_ood["jawaban"].lower()

            # 5. Server-side Gateway 401/200 probe
            r_probe = client.post(f"{base}/api/security/probe")
            assert r_probe.status_code == 200
            assert r_probe.json()["all_passed"] is True

            # 6. Outbox sync to real api_tiruan.py (:8099)
            r_sync = client.post(f"{base}/api/outbox/sync", json={"resume": False})
            assert r_sync.status_code == 200
            assert r_sync.json()["sent_count"] == 5
            assert r_sync.json()["remote_count"] == 5
    finally:
        manage.stop_all_services(root=root, settings=settings)
