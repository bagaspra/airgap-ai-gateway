"""Layer 3 live E2E test for F04: real Gateway /v1/telemetry & /metrics from llama-server."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import httpx

import manage
from src.common.auth import register_or_rotate_key
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_gateway_telemetry_reports_real_llama_server_rss_ttft_and_timings(
    tmp_path: Path,
) -> None:
    root: Path = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()

    temp_keys_file = tmp_path / "api_keys.yaml"
    test_key, _, _ = register_or_rotate_key(temp_keys_file, "e2e_telemetry")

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

        expected_chat_pid = manage.read_pid("llama_chat", root=root)
        expected_embed_pid = manage.read_pid("llama_embed", root=root)
        assert expected_chat_pid is not None and expected_embed_pid is not None

        base = f"http://{settings.gateway_host}:{settings.gateway_port}"
        headers = {"Authorization": f"Bearer {test_key}"}

        with httpx.Client(timeout=60.0, trust_env=False) as client:
            # 1. Non-streaming completion -> captures real llama-server timings
            r_chat = client.post(
                f"{base}/v1/chat/completions",
                headers=headers,
                json={
                    "messages": [{"role": "user", "content": "Sebutkan ibukota Indonesia dalam satu kata."}],
                    "max_tokens": 16,
                    "temperature": 0.0,
                },
            )
            assert r_chat.status_code == 200

            # 2. Streaming SSE completion -> captures real TTFT
            with client.stream(
                "POST",
                f"{base}/v1/chat/completions",
                headers=headers,
                json={
                    "messages": [{"role": "user", "content": "Sebutkan 3 warna primer."}],
                    "max_tokens": 24,
                    "temperature": 0.0,
                    "stream": True,
                },
            ) as r_stream:
                assert r_stream.status_code == 200
                sse_text = b"".join(r_stream.iter_bytes()).decode("utf-8", errors="ignore")
            assert "data: [DONE]" in sse_text

            # 3. Query /v1/telemetry
            r_tel = client.get(f"{base}/v1/telemetry", headers=headers)
            assert r_tel.status_code == 200
            tel = r_tel.json()

            # 4. Query /metrics passthrough
            r_met = client.get(f"{base}/metrics", headers=headers)
            assert r_met.status_code == 200
            assert "llamacpp:" in r_met.text

        chat_info = tel["processes"]["llama_chat"]
        embed_info = tel["processes"]["llama_embed"]
        assert chat_info["pid"] == expected_chat_pid
        assert chat_info["alive"] is True
        assert chat_info["rss_mb"] > 0.0
        assert chat_info["ctx_size"] == settings.llama_ctx_size
        assert embed_info["pid"] == expected_embed_pid
        assert embed_info["rss_mb"] > 0.0

        metrics = tel["metrics"]
        assert metrics["last_ttft_ms"] is not None and metrics["last_ttft_ms"] > 0.0
        assert (
            metrics["last_predicted_per_second"] is not None
            and metrics["last_predicted_per_second"] > 0.0
        )

        # Write verification snapshot to tmp_path so routine pytest runs never dirty Git.
        # Only update tracked reports/bagian1_baseline.json when missing or RECORD_BASELINE=1.
        snapshot = {
            "recorded_at": datetime.now(UTC).isoformat(),
            "model_chat": assets.models["chat"].filename,
            "model_embedding": assets.models["embedding"].filename,
            "llama_build": assets.llama_build,
            "telemetry": tel,
        }
        tmp_snapshot = tmp_path / "telemetry_snapshot.json"
        tmp_snapshot.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
        assert json.loads(tmp_snapshot.read_text(encoding="utf-8"))["telemetry"]["processes"]["llama_chat"]["ctx_size_per_slot"] == (
            settings.llama_ctx_size // settings.llama_parallel_slots
        )

        baseline_path = root / "reports" / "bagian1_baseline.json"
        if not baseline_path.is_file() or os.environ.get("RECORD_BASELINE") == "1":
            baseline_path.parent.mkdir(parents=True, exist_ok=True)
            baseline_path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    finally:
        manage.stop_all_services(root=root, settings=settings)
