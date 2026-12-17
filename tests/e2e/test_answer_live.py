"""Layer 3 live E2E test for F08: real Qwen3-4B JSON schema output, grounded citations, and unknown short-circuit."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import manage
from src.assistant.guard import LLMJsonPayload, answer_from_retrieval
from src.assistant.llm_client import GatewayChatClient
from src.assistant.prompting import build_grounded_messages
from src.assistant.retrieval import (
    GatewayEmbeddingClient,
    PersistentHybridIndex,
    load_calibrated_thresholds,
)
from src.common.auth import register_or_rotate_key
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_live_grounded_answer_pipeline_json_schema_citations_and_demo_check(
    tmp_path: Path,
) -> None:
    root: Path = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()

    temp_keys_file = tmp_path / "api_keys.yaml"
    app_key, _, _ = register_or_rotate_key(temp_keys_file, "app_dokumen")

    manage.stop_all_services(root=root, settings=settings)
    try:
        manage.start_services(
            settings,
            assets,
            root=root,
            variant="vulkan",
            inference_only=False,
            health_timeout=90.0,
            env={
                "GATEWAY_API_KEYS_PATH": str(temp_keys_file),
                "APP_DOKUMEN_API_KEY": app_key,
            },
        )

        gateway_url = f"http://{settings.gateway_host}:{settings.gateway_port}"
        emb_client = GatewayEmbeddingClient(gateway_url, app_key)
        chat_client = GatewayChatClient(gateway_url, app_key)
        thresholds = load_calibrated_thresholds(root / "reports" / "retrieval_calibration.json")

        idx = PersistentHybridIndex.build_or_load(
            docs_dir=root / "data" / "dokumen",
            index_dir=tmp_path / "index",
            embed_client=emb_client,
        )

        # 1. Confirm real llama-server honours response_format JSON schema and cites D02/D03
        q_in = "Berapa target minimal layanan air minum perpipaan yang berlaku saat ini?"
        ret_in = idx.search(
            q_in,
            embed_client=emb_client,
            as_of=date(2026, 6, 1),
            thresholds=thresholds,
        )
        assert ret_in.passed_gate is True
        raw_completion = chat_client.complete_structured(
            build_grounded_messages(q_in, ret_in.results)
        )
        parsed_schema = LLMJsonPayload.model_validate(json.loads(raw_completion.raw_content))
        assert parsed_schema.tahu is True

        ans_in = answer_from_retrieval(q_in, ret_in, chat_client=chat_client)
        assert ans_in.tahu is True
        assert ans_in.guard_action == "accepted"
        cited_ids = {s.doc_id for s in ans_in.sources}
        assert cited_ids & {"D02", "D03"}
        assert "D01" not in cited_ids
        assert "85%" in ans_in.jawaban
        assert "Sumber:" in ans_in.jawaban

        # 2. Out-of-domain question returns 'tidak tahu' without calling LLM
        calls_before_out = chat_client.call_count
        q_out = "Berapa anggaran belanja modal dinas pekerjaan umum tahun 2026?"
        ret_out = idx.search(
            q_out,
            embed_client=emb_client,
            as_of=date(2026, 6, 1),
            thresholds=thresholds,
        )
        ans_out = answer_from_retrieval(q_out, ret_out, chat_client=chat_client)
        assert ans_out.tahu is False
        assert "tidak tahu" in ans_out.jawaban.lower()
        assert ans_out.sources == []
        assert chat_client.call_count == calls_before_out

        # 3. Registered manage.py demo-check citation scenario passes
        settings_with_key = settings.model_copy(update={"app_dokumen_api_key": app_key})
        demo_results = {r.name: r for r in manage.run_demo_checks(settings_with_key, root=root)}
        assert "grounded_citation_guard" in demo_results
        assert demo_results["grounded_citation_guard"].passed is True, (
            demo_results["grounded_citation_guard"].detail
        )
    finally:
        manage.stop_all_services(root=root, settings=settings)
