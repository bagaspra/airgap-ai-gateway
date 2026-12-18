"""Layer 3 live E2E test for F15: calibration v2 and honest v1/v2 evaluation verification."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import manage
from scripts.run_evaluation import run_held_out_evaluation
from src.assistant.retrieval import (
    GatewayEmbeddingClient,
    PersistentHybridIndex,
    calibrate_on_question_bank,
)
from src.common.auth import register_or_rotate_key
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_live_calibration_v2_and_dual_v1_v2_reports(tmp_path: Path) -> None:
    root = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()

    cal_v2_path = root / "reports" / "retrieval_calibration_v2.json"
    eval_v1_diag_path = root / "reports" / "evaluation_v1_postfix_diagnostic.json"
    eval_v2_path = root / "reports" / "evaluation_v2.json"

    # 1. Calibrate on eval/questions_v2.yaml calibration split ONLY (never touching held_out)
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
        emb_client = GatewayEmbeddingClient(
            f"http://{settings.gateway_host}:{settings.gateway_port}",
            app_key,
        )
        idx = PersistentHybridIndex.build_or_load(
            docs_dir=root / "data" / "dokumen",
            index_dir=tmp_path / "var_index",
            embed_client=emb_client,
        )
        target_cal = (
            cal_v2_path
            if not cal_v2_path.is_file() or os.environ.get("RECORD_EVAL_V2") == "1"
            else (tmp_path / "retrieval_calibration_v2.json")
        )
        cal_report = calibrate_on_question_bank(
            index=idx,
            embed_client=emb_client,
            questions_yaml_path=root / "eval" / "questions_v2.yaml",
            output_report_path=target_cal,
            as_of=date(2026, 6, 1),
        )
        assert cal_report["held_out_touched"] is False
        assert cal_report["score_distribution"]["separation_margin"] > 0.0
        assert (
            cal_report["calibration_accuracy"]["passed"]
            == cal_report["calibration_accuracy"]["total"]
        )
    finally:
        manage.stop_all_services(root=root, settings=settings)

    assert cal_v2_path.is_file(), "reports/retrieval_calibration_v2.json must exist"

    # 2. Verify v1 diagnostic + v2 generalization reports when RECORD_EVAL_V2=1 or missing
    if not eval_v1_diag_path.is_file() or os.environ.get("RECORD_EVAL_V2") == "1":
        run_held_out_evaluation(
            root=root,
            questions_path=root / "eval" / "questions.yaml",
            calibration_path=root / "reports" / "retrieval_calibration.json",
            output_json=eval_v1_diag_path,
            write_markdown=False,
        )
    if not eval_v2_path.is_file() or os.environ.get("RECORD_EVAL_V2") == "1":
        run_held_out_evaluation(
            root=root,
            questions_path=root / "eval" / "questions_v2.yaml",
            calibration_path=cal_v2_path,
            output_json=eval_v2_path,
            write_markdown=False,
        )

    assert eval_v1_diag_path.is_file()
    assert eval_v2_path.is_file()

    v1_diag = json.loads(eval_v1_diag_path.read_text(encoding="utf-8"))
    v2_data = json.loads(eval_v2_path.read_text(encoding="utf-8"))
    assert v1_diag["summary"]["total"] == 14
    assert v2_data["summary"]["total"] == 14
    # Confirm D04 short-memo prompt heading fix resolved HELD-07 & HELD2-07
    v1_items = {it["id"]: it for it in v1_diag["items"]}
    v2_items = {it["id"]: it for it in v2_data["items"]}
    assert v1_items["HELD-07"]["passed"] is True
    assert v2_items["HELD2-07"]["passed"] is True
