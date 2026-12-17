"""Layer 2 tests for F01: Pydantic config schemas, SHA-256 key hashing, CLI, and audit privacy."""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts import new_key
from src.common.auth import (
    ApiKeysRegistry,
    generate_api_key,
    hash_api_key,
    load_api_keys_registry,
    register_or_rotate_key,
    verify_api_key,
)
from src.common.config import (
    get_project_root,
    load_app_settings,
    load_documents_manifest,
    load_indicator_rules,
)
from src.common.logging_utils import append_jsonl_event


def test_committed_config_yamls_parse_cleanly() -> None:
    root = get_project_root()

    keys_reg = load_api_keys_registry(root / "config" / "api_keys.yaml")
    assert keys_reg.version == 1
    for digest in keys_reg.keys:
        assert re.fullmatch(r"[0-9a-f]{64}", digest)

    manifest = load_documents_manifest()
    assert set(manifest.documents.keys()) == {"D01", "D02", "D03", "D04"}
    assert manifest.documents["D01"].status == "dicabut"
    assert manifest.documents["D01"].dicabut_oleh == "D02"
    assert manifest.documents["D01"].berlaku_mulai == date(2025, 1, 1)
    assert manifest.documents["D02"].status == "aktif"
    assert manifest.documents["D02"].mencabut == ["D01"]
    assert manifest.documents["D02"].berlaku_mulai == date(2026, 1, 1)

    rules = load_indicator_rules()
    assert rules.periode == "2026"
    assert rules.revisi == 1
    assert rules.aturan_umum.cap_100 is False
    assert rules.aturan_umum.data_kosong == "belum ada data"
    assert rules.aturan_umum.pembagi_nol == "tidak valid"
    assert rules.indikator["I1"].target == Decimal("85")
    assert rules.indikator["I1"].sumber_target == "D02"
    assert rules.indikator["I3"].rumus_disahkan is False
    assert rules.indikator["I3"].arah == "turun"

    settings = load_app_settings(root / ".env.example")
    assert settings.gateway_port == 8000
    assert settings.assistant_port == 8001
    assert settings.hf_hub_offline == 1


def test_api_keys_registry_rejects_plaintext_keys() -> None:
    raw_secret = generate_api_key(32)
    with pytest.raises(ValidationError, match="SHA-256 hex digests"):
        ApiKeysRegistry(version=1, keys={raw_secret: "app_dokumen"})


def test_documents_manifest_rejects_inconsistent_revocation(tmp_path: Path) -> None:
    bad_manifest = tmp_path / "bad_manifest.yaml"
    bad_manifest.write_text(
        "version: 1\ndocuments:\n  D01:\n    file: D01.md\n    status: dicabut\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match="dicabut_oleh"):
        load_documents_manifest(bad_manifest)


def test_new_key_cli_persists_only_sha256_and_rotates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = tmp_path / "api_keys.yaml"

    rc1 = new_key.main(["app_dokumen", "--config", str(cfg)])
    assert rc1 == 0
    out1 = capsys.readouterr().out

    match = re.search(r"API Key\s*:\s*(\S+)", out1)
    assert match is not None
    key_v1 = match.group(1)
    assert len(key_v1) >= 40

    disk_text = cfg.read_text(encoding="utf-8")
    assert key_v1 not in disk_text, "Plaintext API key leaked into api_keys.yaml!"
    assert hash_api_key(key_v1) in disk_text

    registry_v1 = load_api_keys_registry(cfg)
    assert verify_api_key(key_v1, registry_v1) == "app_dokumen"
    assert verify_api_key("wrong-token", registry_v1) is None
    assert verify_api_key("   ", registry_v1) is None
    assert verify_api_key(None, registry_v1) is None
    assert list(tmp_path.glob("*.tmp")) == []

    # Register second application without affecting app_dokumen
    key_hr, _, revoked_hr = register_or_rotate_key(cfg, "app_hr")
    assert revoked_hr == 0

    # Rotate app_dokumen: old key must stop working, app_hr must keep working
    rc2 = new_key.main(["app_dokumen", "--config", str(cfg)])
    assert rc2 == 0
    out2 = capsys.readouterr().out
    key_v2 = re.search(r"API Key\s*:\s*(\S+)", out2).group(1)  # type: ignore[union-attr]
    assert "Revoked old : 1" in out2

    registry_v2 = load_api_keys_registry(cfg)
    assert verify_api_key(key_v1, registry_v2) is None
    assert verify_api_key(key_v2, registry_v2) == "app_dokumen"
    assert verify_api_key(key_hr, registry_v2) == "app_hr"
    assert key_v2 not in cfg.read_text(encoding="utf-8")


def test_structured_jsonl_logger_blocks_prompt_and_key_leakage(tmp_path: Path) -> None:
    audit_log = tmp_path / "gateway_audit.jsonl"
    written = append_jsonl_event(
        audit_log,
        {"app": "app_dokumen", "endpoint": "/v1/chat/completions", "status": 200, "latency_ms": 42.5},
    )
    assert "timestamp" in written
    parsed_line = json.loads(audit_log.read_text(encoding="utf-8").strip())
    assert parsed_line["app"] == "app_dokumen"
    assert parsed_line["status"] == 200

    for forbidden_field in ("prompt", "messages", "content", "raw_key", "authorization", "api_key"):
        with pytest.raises(ValueError, match="Refusing to write sensitive fields"):
            append_jsonl_event(audit_log, {"app": "app_dokumen", forbidden_field: "rahasia"})

    # Nested dicts and lists must also be rejected recursively
    with pytest.raises(ValueError, match="Refusing to write sensitive fields"):
        append_jsonl_event(audit_log, {"app": "app_dokumen", "detail": {"prompt": "rahasia"}})
    with pytest.raises(ValueError, match="Refusing to write sensitive fields"):
        append_jsonl_event(audit_log, {"app": "app_dokumen", "items": [{"content": "rahasia"}]})
