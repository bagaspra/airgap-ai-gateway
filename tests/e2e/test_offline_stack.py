"""Layer 3 E2E test for F12: live offline stack verification with HF_HUB_OFFLINE=1."""

from __future__ import annotations

import os

import httpx

import manage
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_live_offline_stack_with_hf_hub_offline(monkeypatch) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    assert os.environ.get("HF_HUB_OFFLINE") == "1"

    root = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()
    manage.stop_all_services(root=root, settings=settings)

    try:
        manage.start_services(settings, assets, root=root, variant="vulkan")
        base = f"http://{settings.assistant_host}:{settings.assistant_port}"
        with httpx.Client(timeout=60.0, trust_env=False) as client:
            r_ask = client.post(
                f"{base}/api/ask",
                json={
                    "question": "Apa definisi dan target minimal ruang terbuka hijau I2?"
                },
            )
            assert r_ask.status_code == 200
            data = r_ask.json()
            assert data["tahu"] is True
            assert "30%" in data["jawaban"]
            assert any(s["doc_id"] == "D03" for s in data["sources"])

            r_tel = client.get(f"{base}/api/telemetry")
            assert r_tel.status_code == 200
            tel = r_tel.json()
            assert tel["ports"]["gateway"]["ok"] is True
            assert tel["ports"]["llama_chat"]["ok"] is True
            assert tel["ports"]["llama_embed"]["ok"] is True
    finally:
        manage.stop_all_services(root=root, settings=settings)
