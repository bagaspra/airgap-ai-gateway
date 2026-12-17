"""Layer 2 unit tests for F02: asset checksum verification & Windows-safe orchestrator."""

from __future__ import annotations

import hashlib
import io
import socket
import zipfile
from pathlib import Path

import pytest

import manage
from scripts.setup_assets import (
    ChecksumMismatchError,
    extract_zip_archive,
    verify_file_sha256,
)
from src.common.config import load_app_settings, load_assets_config


def test_assets_yaml_pins_commercial_licenses_and_sha256() -> None:
    assets = load_assets_config()
    assert assets.llama_build.startswith("b")
    assert set(assets.binaries.keys()) == {"vulkan", "cpu"}
    assert assets.models["chat"].license == "Apache-2.0"
    assert assets.models["embedding"].license == "MIT"
    assert "Qwen3-4B-Instruct-2507" in assets.models["chat"].filename
    assert "bge-m3" in assets.models["embedding"].filename


def test_verify_file_sha256_refuses_mismatch(tmp_path: Path) -> None:
    sample = tmp_path / "model.gguf"
    sample.write_bytes(b"corrupted-payload")
    good_hash = hashlib.sha256(b"expected-payload").hexdigest()

    with pytest.raises(ChecksumMismatchError, match="SHA-256 mismatch"):
        verify_file_sha256(sample, good_hash)

    sample.write_bytes(b"expected-payload")
    verify_file_sha256(sample, good_hash)


def test_extract_zip_archive_blocks_path_traversal(tmp_path: Path) -> None:
    bad_zip = tmp_path / "evil.zip"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../outside.txt", "evil")
    bad_zip.write_bytes(buf.getvalue())

    with pytest.raises(ValueError, match="Unsafe zip path traversal"):
        extract_zip_archive(bad_zip, tmp_path / "out", "llama-server.exe")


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
        inference_only=True,
        llama_exe_override=fake_exe,
    )
    assert [s.name for s in specs] == ["llama_chat", "llama_embed"]

    chat_spec, embed_spec = specs
    assert chat_spec.host == "127.0.0.1"
    assert chat_spec.port == 8081
    assert "--host" in chat_spec.cmd and "127.0.0.1" in chat_spec.cmd
    assert "--api-key" in chat_spec.cmd
    assert "--metrics" in chat_spec.cmd

    assert embed_spec.host == "127.0.0.1"
    assert embed_spec.port == 8082
    assert "--embedding" in embed_spec.cmd
    assert "--api-key" in embed_spec.cmd

    pid_path = manage.write_pid("llama_chat", 12345, root=tmp_path)
    assert pid_path == tmp_path / "var" / "run" / "llama_chat.pid"
    assert manage.read_pid("llama_chat", root=tmp_path) == 12345
    manage.remove_pid("llama_chat", root=tmp_path)
    assert manage.read_pid("llama_chat", root=tmp_path) is None


def test_spawn_service_refuses_occupied_port(tmp_path: Path) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        port = occupied.getsockname()[1]

        spec = manage.ServiceSpec(
            name="test_svc",
            host="127.0.0.1",
            port=port,
            cmd=["python", "-V"],
            health_url=f"http://127.0.0.1:{port}/health",
            health_headers={},
            cwd=tmp_path,
        )
        with pytest.raises(RuntimeError, match="already in use"):
            manage.spawn_service(spec, root=tmp_path)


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
