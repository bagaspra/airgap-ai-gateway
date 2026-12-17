"""Layer 2 tests for F12: provenance, calibration fidelity, and honest held-out reporting."""

from __future__ import annotations

import json

import yaml

from src.common.config import get_project_root


def test_benchmark_report_schema_and_provenance() -> None:
    root = get_project_root()
    bench_path = root / "reports" / "benchmark.json"
    assert bench_path.is_file()
    data = json.loads(bench_path.read_text(encoding="utf-8"))

    prov = data["provenance"]
    assert prov["timestamp_utc"]
    assert prov["git_commit"]
    assert prov["llama_server_build"] == "b13413"
    assert len(prov["models"]["chat"]["sha256"]) == 64
    assert len(prov["models"]["embedding"]["sha256"]) == 64
    assert prov["hardware"]["ram_total_gb"] > 0
    assert prov["runtime_config"]["ctx_size_per_slot"] > 0

    for variant in ("cpu", "vulkan"):
        v = data["variants"][variant]
        assert v["llama_chat_rss_mb"] > 0
        assert v["llama_embed_rss_mb"] > 0
        assert v["ttft_p50_ms"] > 0
        assert len(v["runs"]) == 3


def test_evaluation_report_covers_exact_held_out_set_with_unchanged_thresholds() -> None:
    root = get_project_root()
    eval_path = root / "reports" / "evaluation.json"
    md_path = root / "docs" / "hasil_uji_pertanyaan.md"
    cal_path = root / "reports" / "retrieval_calibration.json"
    q_path = root / "eval" / "questions.yaml"

    assert eval_path.is_file()
    assert md_path.is_file()

    eval_data = json.loads(eval_path.read_text(encoding="utf-8"))
    cal_data = json.loads(cal_path.read_text(encoding="utf-8"))
    q_data = yaml.safe_load(q_path.read_text(encoding="utf-8"))

    assert eval_data["split"] == "held_out"
    expected_ids = [item["id"] for item in q_data["held_out"]]
    actual_ids = [item["id"] for item in eval_data["items"]]
    assert actual_ids == expected_ids
    assert len(actual_ids) >= 12

    # Thresholds MUST match calibration report unchanged
    assert eval_data["calibration_thresholds"] == cal_data["selected_thresholds"]

    # Provenance must be present
    prov = eval_data["provenance"]
    assert prov["timestamp_utc"]
    assert prov["git_commit"]
    assert prov["models"]["chat"]["filename"] == "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"

    # Honest reporting: summary counts must match item-level verdicts and markdown must list all IDs
    summary = eval_data["summary"]
    passed_items = sum(1 for item in eval_data["items"] if item["passed"])
    failed_items = sum(1 for item in eval_data["items"] if not item["passed"])
    assert summary["total"] == len(actual_ids)
    assert summary["passed"] == passed_items
    assert summary["failed"] == failed_items

    md_text = md_path.read_text(encoding="utf-8")
    for qid in expected_ids:
        assert qid in md_text
    if failed_items > 0:
        assert "GAGAL" in md_text
