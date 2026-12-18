"""Layer 2 unit tests for F02: asset checksum verification & Windows-safe orchestrator."""

from __future__ import annotations

import hashlib
import io
import os
import socket
import zipfile
from pathlib import Path

import httpx
import pytest

import manage
from scripts.setup_assets import (
    ChecksumMismatchError,
    download_with_resume,
    extract_zip_archive,
    verify_file_sha256,
)
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_manage_project_root_matches_repository_root() -> None:
    assert manage.PROJECT_ROOT == get_project_root()
    assert (manage.PROJECT_ROOT / "manage.py").is_file()


def test_assets_yaml_pins_commercial_licenses_and_sha256() -> None:
    assets = load_assets_config()
    assert assets.llama_build.startswith("b")
    assert set(assets.binaries.keys()) == {"vulkan", "cpu"}
    assert assets.models["chat"].license == "Apache-2.0"
    assert assets.models["embedding"].license == "MIT"
    assert "Qwen3-4B-Instruct-2507" in assets.models["chat"].filename
    assert "bge-m3" in assets.models["embedding"].filename


def test_verify_file_sha256_and_download_with_resume_refuse_mismatch(tmp_path: Path) -> None:
    sample = tmp_path / "model.gguf"
    sample.write_bytes(b"corrupted-payload")
    good_hash = hashlib.sha256(b"expected-payload").hexdigest()

    with pytest.raises(ChecksumMismatchError, match="SHA-256 mismatch"):
        verify_file_sha256(sample, good_hash)

    # 1. Existing tampered file on disk MUST be refused without silently deleting it
    with pytest.raises(ChecksumMismatchError, match="SHA-256 mismatch"):
        download_with_resume(
            "https://example.invalid/model.gguf",
            sample,
            good_hash,
            force_redownload=False,
        )
    assert sample.is_file(), "Tampered local file should not be silently unlinked without --force-redownload"

    # 2. Fresh download whose server bytes mismatch SHA-256 MUST abort and quarantine .bad
    fresh_dest = tmp_path / "downloaded.gguf"
    mock_client = httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, content=b"wrong-server-bytes"))
    )
    with pytest.raises(ChecksumMismatchError, match="SHA-256 mismatch"):
        download_with_resume(
            "https://example.invalid/downloaded.gguf",
            fresh_dest,
            good_hash,
            client=mock_client,
        )
    assert not fresh_dest.exists()
    assert fresh_dest.with_suffix(".gguf.bad").is_file()


def test_extract_zip_archive_blocks_path_traversal_and_sibling_prefix(tmp_path: Path) -> None:
    for evil_member in ("../../outside.txt", "../out_evil/pwn.txt"):
        bad_zip = tmp_path / "evil.zip"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(evil_member, "evil")
        bad_zip.write_bytes(buf.getvalue())

        with pytest.raises(ValueError, match="Unsafe zip path traversal"):
            extract_zip_archive(bad_zip, tmp_path / "out", "llama-server.exe")


def test_resolve_llama_executable_does_not_cross_fallback_between_variants(tmp_path: Path) -> None:
    assets = load_assets_config()
    # Even if bin/vulkan/llama-server.exe and top-level bin/llama-server.exe exist,
    # requesting variant="cpu" without bin/cpu/llama-server.exe MUST raise FileNotFoundError.
    (tmp_path / "bin" / "vulkan").mkdir(parents=True)
    (tmp_path / "bin" / "vulkan" / "llama-server.exe").write_bytes(b"vk")
    (tmp_path / "bin" / "llama-server.exe").write_bytes(b"vk-top")

    assert manage.resolve_llama_executable(assets, root=tmp_path, variant="vulkan").is_file()
    with pytest.raises(FileNotFoundError, match="variant='cpu'"):
        manage.resolve_llama_executable(assets, root=tmp_path, variant="cpu")


def test_manage_builds_loopback_offline_specs_and_pid_files(tmp_path: Path) -> None:
    settings = load_app_settings(None)
    assets = load_assets_config()
    fake_exe = tmp_path / "llama-server.exe"
    fake_exe.write_bytes(b"exe")

    env = manage.build_offline_env({"PATH": "C:\\Windows"})
    assert env["HF_HUB_OFFLINE"] == "1"
    assert env["TRANSFORMERS_OFFLINE"] == "1"

    specs = manage.build_service_specs(
        settings,
        assets,
        root=tmp_path,
        variant="cpu",
        inference_only=True,
        llama_exe_override=fake_exe,
    )
    assert [s.name for s in specs] == ["llama_chat", "llama_embed"]

    chat_spec, embed_spec = specs
    assert chat_spec.host == "127.0.0.1"
    assert chat_spec.port == 8081
    assert "--host" in chat_spec.cmd and "127.0.0.1" in chat_spec.cmd
    assert "--api-key" not in chat_spec.cmd
    assert "--metrics" in chat_spec.cmd
    assert "-ngl" in chat_spec.cmd and "0" in chat_spec.cmd

    assert embed_spec.host == "127.0.0.1"
    assert embed_spec.port == 8082
    assert "--embedding" in embed_spec.cmd
    assert "--batch-size" in embed_spec.cmd and "512" in embed_spec.cmd
    assert "--ubatch-size" in embed_spec.cmd

    pid_path = manage.write_pid("llama_chat", 12345, root=tmp_path)
    assert pid_path == tmp_path / "var" / "run" / "llama_chat.pid"
    assert manage.read_pid("llama_chat", root=tmp_path) == 12345
    manage.remove_pid("llama_chat", root=tmp_path)
    assert manage.read_pid("llama_chat", root=tmp_path) is None


def test_preflight_occupied_port_aborts_without_killing_existing_session_and_pid_reuse_safe(
    tmp_path: Path,
) -> None:
    # Write current pytest PID into llama_chat.pid — process is python/pytest, NOT llama-server!
    # stop_all_services MUST detect identity mismatch and remove stale .pid WITHOUT killing pytest!
    manage.write_pid("llama_chat", os.getpid(), root=tmp_path)
    assert manage.is_managed_service_pid("llama_chat", os.getpid()) is False
    stopped = manage.stop_all_services(root=tmp_path, settings=load_app_settings(None))
    assert stopped == []
    assert manage.read_pid("llama_chat", root=tmp_path) is None

    # Occupied port preflight refuses before spawning
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        port = occupied.getsockname()[1]

        spec = manage.ServiceSpec(
            name="llama_chat",
            host="127.0.0.1",
            port=port,
            cmd=["python", "-V"],
            health_url=f"http://127.0.0.1:{port}/health",
            health_headers={},
            cwd=tmp_path,
        )
        with pytest.raises(RuntimeError, match="already in use"):
            manage.preflight_check_ports([spec], root=tmp_path)


def test_demo_scenario_registry_is_pluggable(tmp_path: Path) -> None:
    settings = load_app_settings(None)
    manage.register_demo_scenario(
        "test_custom_probe",
        lambda _s, _r: manage.DemoScenarioResult(
            name="test_custom_probe", passed=True, detail="ok"
        ),
    )
    registered = dict(manage.get_registered_demo_scenarios())
    assert "test_custom_probe" in registered
    assert registered["test_custom_probe"](settings, tmp_path).passed is True
