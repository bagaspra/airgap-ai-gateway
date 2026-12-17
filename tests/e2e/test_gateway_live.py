"""Layer 3 live E2E test for F03: real Gateway (:8000) <-> real llama-server (:8081/:8082)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

import manage
from scripts import new_key
from src.common.auth import register_or_rotate_key
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_gateway_live_contract_with_real_llama_servers(tmp_path: Path) -> None:
    root: Path = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()

    # Use an isolated temporary api_keys.yaml via GATEWAY_API_KEYS_PATH so tracked config is untouched
    temp_keys_file = tmp_path / "api_keys.yaml"
    test_key, _, _ = register_or_rotate_key(temp_keys_file, "e2e_tester")
    assert new_key.main(["--list", "--config", str(temp_keys_file)]) == 0

    manage.stop_all_services(root=root, settings=settings)
    try:
        specs = manage.start_services(
            settings,
            assets,
            root=root,
            variant="vulkan",
            inference_only=False,
            health_timeout=90.0,
            env={"GATEWAY_API_KEYS_PATH": str(temp_keys_file)},
        )
        assert "gateway" in {s.name for s in specs}

        base = f"http://{settings.gateway_host}:{settings.gateway_port}"
        auth_headers = {"Authorization": f"Bearer {test_key}"}

        with httpx.Client(timeout=60.0, trust_env=False) as client:
            # 1. 401 without key (and /openapi.json also protected with 401)
            r_unauth = client.post(
                f"{base}/v1/chat/completions",
                json={"messages": [{"role": "user", "content": "Halo"}]},
            )
            assert r_unauth.status_code == 401
            assert r_unauth.headers.get("WWW-Authenticate") == "Bearer"
            assert client.get(f"{base}/openapi.json").status_code == 401

            # 2. Non-streaming completion
            r_chat = client.post(
                f"{base}/v1/chat/completions",
                headers=auth_headers,
                json={
                    "messages": [{"role": "user", "content": "Jawab singkat: 1+1="}],
                    "max_tokens": 16,
                    "temperature": 0.0,
                },
            )
            assert r_chat.status_code == 200
            chat_json = r_chat.json()
            assert chat_json["choices"][0]["message"]["content"].strip() != ""

            # 3. SSE stream ending in [DONE]
            with client.stream(
                "POST",
                f"{base}/v1/chat/completions",
                headers=auth_headers,
                json={
                    "messages": [{"role": "user", "content": "Sebutkan angka 2."}],
                    "max_tokens": 16,
                    "temperature": 0.0,
                    "stream": True,
                },
            ) as r_stream:
                assert r_stream.status_code == 200
                raw_sse = b"".join(r_stream.iter_bytes()).decode("utf-8", errors="ignore")
            assert "data: [DONE]" in raw_sse

            # 4. Embeddings via bge-m3 (:8082) -> 1024-dim vector
            r_emb = client.post(
                f"{base}/v1/embeddings",
                headers=auth_headers,
                json={"input": "Target layanan air minum perpipaan minimal 85%."},
            )
            assert r_emb.status_code == 200
            emb_json = r_emb.json()
            vec = emb_json["data"][0]["embedding"]
            assert isinstance(vec, list) and len(vec) == 1024

        # 5. Registered manage.py demo-check 401 scenario passes
        demo_results = {r.name: r for r in manage.run_demo_checks(settings, root=root)}
        assert demo_results["health_gateway"].passed is True
        assert demo_results["gateway_auth_401"].passed is True

        # 6. Verify audit log recorded entries without prompt text
        audit_path = root / "logs" / "gateway_audit.jsonl"
        assert audit_path.is_file()
        audit_tail = [
            json.loads(line)
            for line in audit_path.read_text(encoding="utf-8").splitlines()[-6:]
        ]
        assert any(
            row["app"] == "e2e_tester" and row["endpoint"] == "/v1/embeddings"
            for row in audit_tail
        )
        audit_raw = audit_path.read_text(encoding="utf-8")
        assert "Target layanan air minum perpipaan" not in audit_raw
        assert test_key not in audit_raw
    finally:
        manage.stop_all_services(root=root, settings=settings)
