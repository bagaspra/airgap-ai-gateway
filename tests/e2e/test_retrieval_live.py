"""Layer 3 live E2E test for F07: real Gateway /v1/embeddings (`bge-m3`) index build & calibration."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import manage
from src.assistant.retrieval import (
    GatewayEmbeddingClient,
    PersistentHybridIndex,
    calibrate_on_question_bank,
    load_calibrated_thresholds,
)
from src.common.auth import register_or_rotate_key
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_live_retrieval_index_build_reload_and_calibration(tmp_path: Path) -> None:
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
            env={"GATEWAY_API_KEYS_PATH": str(temp_keys_file)},
        )

        gateway_url = f"http://{settings.gateway_host}:{settings.gateway_port}"
        emb_client = GatewayEmbeddingClient(gateway_url, app_key)

        index_dir = tmp_path / "var_index"
        docs_dir = root / "data" / "dokumen"

        # 1. Build persistent index through real Gateway /v1/embeddings (bge-m3 1024-dim)
        idx = PersistentHybridIndex.build_or_load(
            docs_dir=docs_dir,
            index_dir=index_dir,
            embed_client=emb_client,
        )
        assert idx.vectors.shape == (len(idx.chunks), 1024)
        calls_after_build = emb_client.call_count
        assert calls_after_build >= 1

        # 2. Reload index from disk -> ZERO additional embedding HTTP calls
        _ = PersistentHybridIndex.build_or_load(
            docs_dir=docs_dir,
            index_dir=index_dir,
            embed_client=emb_client,
            rebuild=False,
        )
        assert emb_client.call_count == calls_after_build

        # 3. Run calibration strictly on F06 calibration set (never touching held_out)
        tmp_report_path = tmp_path / "retrieval_calibration.json"
        report = calibrate_on_question_bank(
            index=idx,
            embed_client=emb_client,
            output_report_path=tmp_report_path,
            as_of=date(2026, 6, 1),
        )
        assert report["held_out_touched"] is False
        assert report["score_distribution"]["separation_margin"] > 0.0
        assert (
            report["calibration_accuracy"]["passed"]
            == report["calibration_accuracy"]["total"]
        )

        # Persist official reports/retrieval_calibration.json only when missing or RECORD_CALIBRATION=1
        # so routine pytest runs keep the git working tree clean.
        official_report = root / "reports" / "retrieval_calibration.json"
        if not official_report.is_file() or os.environ.get("RECORD_CALIBRATION") == "1":
            official_report.parent.mkdir(parents=True, exist_ok=True)
            official_report.write_text(
                json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

        assert official_report.is_file()
        loaded_thresholds = load_calibrated_thresholds(official_report)
        assert 0.1 < loaded_thresholds.tau_dense < 0.95
        assert loaded_thresholds.tau_bm25 > 0.0
    finally:
        manage.stop_all_services(root=root, settings=settings)
