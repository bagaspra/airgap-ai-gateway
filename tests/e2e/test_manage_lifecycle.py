"""Layer 3 E2E test for F02: real CLI `python manage.py start/status/stop` lifecycle."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import httpx

import manage
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_real_manage_cli_start_double_start_refusal_health_and_stop() -> None:
    root: Path = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()

    exe = manage.resolve_llama_executable(assets, root=root, variant="vulkan")
    assert exe.is_file()
    assert (root / assets.models["chat"].dest).is_file()
    assert (root / assets.models["embedding"].dest).is_file()

    manage.stop_all_services(root=root, settings=settings)

    try:
        # 1. Start real llama-server processes via actual CLI subprocess (`python manage.py start`)
        start_res = subprocess.run(
            [sys.executable, "manage.py", "start", "--inference-only"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        assert start_res.returncode == 0, f"manage.py start failed: {start_res.stderr}\n{start_res.stdout}"

        chat_pid = manage.read_pid("llama_chat", root=root)
        embed_pid = manage.read_pid("llama_embed", root=root)
        assert manage.is_managed_service_pid("llama_chat", chat_pid)
        assert manage.is_managed_service_pid("llama_embed", embed_pid)

        # 2. Attempting a second `manage.py start` while ports are occupied MUST fail non-zero
        #    AND must NOT kill the already-running session!
        dup_res = subprocess.run(
            [sys.executable, "manage.py", "start", "--inference-only"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert dup_res.returncode != 0
        assert "already in use" in dup_res.stderr
        assert manage.is_managed_service_pid("llama_chat", chat_pid)
        assert manage.is_managed_service_pid("llama_embed", embed_pid)

        # 3. Verify `manage.py status` CLI reports UP and /health responds 200 on :8081 & :8082
        status_res = subprocess.run(
            [sys.executable, "manage.py", "status"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert status_res.returncode == 0
        assert "UP" in status_res.stdout

        headers = {"Authorization": f"Bearer {settings.llama_internal_api_key}"}
        with httpx.Client(timeout=5.0, trust_env=False) as client:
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
    finally:
        stop_res = subprocess.run(
            [sys.executable, "manage.py", "stop"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert stop_res.returncode == 0

    # 4. Confirm zero orphan processes and free ports after `manage.py stop`
    assert manage.read_pid("llama_chat", root=root) is None
    assert manage.read_pid("llama_embed", root=root) is None
    assert not manage.is_port_in_use(settings.llama_chat_host, settings.llama_chat_port)
    assert not manage.is_port_in_use(settings.llama_embed_host, settings.llama_embed_port)
