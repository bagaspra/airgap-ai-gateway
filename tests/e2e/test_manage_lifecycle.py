"""Layer 3 E2E test for F02: real llama-server (:8081 & :8082) start, health, and clean stop."""

from __future__ import annotations

from pathlib import Path

import httpx

import manage
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_real_llama_server_lifecycle_start_health_and_stop() -> None:
    root: Path = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()

    # Ensure assets are provisioned before running Layer 3 real-process test
    exe = manage.resolve_llama_executable(assets, root=root, variant="vulkan")
    assert exe.is_file()
    assert (root / assets.models["chat"].dest).is_file()
    assert (root / assets.models["embedding"].dest).is_file()

    # Guarantee clean ports prior to test
    manage.stop_all_services(root=root)

    try:
        specs = manage.start_services(
            settings,
            assets,
            root=root,
            variant="vulkan",
            inference_only=True,
            health_timeout=90.0,
        )
        assert [s.name for s in specs] == ["llama_chat", "llama_embed"]

        # Verify PID files exist and processes are alive
        chat_pid = manage.read_pid("llama_chat", root=root)
        embed_pid = manage.read_pid("llama_embed", root=root)
        assert manage.is_pid_running(chat_pid)
        assert manage.is_pid_running(embed_pid)

        # Verify /health responds 200 on both loopback ports
        headers = {"Authorization": f"Bearer {settings.llama_internal_api_key}"}
        with httpx.Client(timeout=5.0) as client:
            r_chat = client.get(
                f"http://{settings.llama_chat_host}:{settings.llama_chat_port}/health",
                headers=headers,
            )
            r_embed = client.get(
                f"http://{settings.llama_embed_host}:{settings.llama_embed_port}/health",
                headers=headers,
            )
        assert r_chat.status_code == 200
        assert r_embed.status_code == 200

        # Verify demo-check baseline health scenarios pass
        results = manage.run_demo_checks(settings, root=root)
        by_name = {r.name: r for r in results}
        assert by_name["health_llama_chat"].passed is True
        assert by_name["health_llama_embed"].passed is True
    finally:
        manage.stop_all_services(root=root)

    # Confirm zero orphan processes and free ports after stop
    assert manage.read_pid("llama_chat", root=root) is None
    assert manage.read_pid("llama_embed", root=root) is None
    assert not manage.is_port_in_use(settings.llama_chat_host, settings.llama_chat_port)
    assert not manage.is_port_in_use(settings.llama_embed_host, settings.llama_embed_port)
