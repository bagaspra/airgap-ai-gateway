"""Pydantic schemas and YAML/env configuration loaders for all project configs."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DocumentStatus = Literal["aktif", "dicabut", "perlu_review"]
DocumentKind = Literal["pedoman", "definisi", "memo", "lainnya"]
IndicatorDirection = Literal["naik", "turun"]


def get_project_root() -> Path:
    """Return the repository root directory."""
    return Path(__file__).resolve().parents[2]


class DocumentManifestEntry(BaseModel):
    """Schema for a single document entry in `config/documents_manifest.yaml`."""

    file: str = Field(min_length=1)
    jenis: DocumentKind = "lainnya"
    berlaku_mulai: date | None = None
    status: DocumentStatus
    dicabut_oleh: str | None = None
    mencabut: list[str] = Field(default_factory=list)
    catatan: str | None = None

    @model_validator(mode="after")
    def _check_revocation_consistency(self) -> DocumentManifestEntry:
        if self.status == "dicabut" and not self.dicabut_oleh:
            raise ValueError("A document with status='dicabut' must specify 'dicabut_oleh'.")
        return self


class DocumentsManifestConfig(BaseModel):
    """Top-level schema for `config/documents_manifest.yaml`."""

    version: int = Field(default=1, ge=1)
    documents: dict[str, DocumentManifestEntry]

    @model_validator(mode="after")
    def _check_cross_references(self) -> DocumentsManifestConfig:
        known_ids = set(self.documents.keys())
        for doc_id, entry in self.documents.items():
            if entry.dicabut_oleh and entry.dicabut_oleh not in known_ids:
                raise ValueError(
                    f"Document {doc_id} references unknown dicabut_oleh={entry.dicabut_oleh!r}."
                )
            for target in entry.mencabut:
                if target not in known_ids:
                    raise ValueError(
                        f"Document {doc_id} references unknown mencabut target {target!r}."
                    )
        return self


class GeneralIndicatorRules(BaseModel):
    """General rules block in `config/indicator_rules.yaml` (sourced from D02)."""

    rumus_capaian: str = Field(min_length=1)
    cap_100: bool = False
    data_kosong: str = "belum ada data"
    pembagi_nol: str = "tidak valid"


class IndicatorRuleEntry(BaseModel):
    """Per-indicator calculation policy in `config/indicator_rules.yaml`."""

    target: Decimal | None = None
    target_dari_csv: bool = False
    arah: IndicatorDirection = "naik"
    rumus_disahkan: bool = True
    sumber_target: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_target_source(self) -> IndicatorRuleEntry:
        if self.target is None and not self.target_dari_csv:
            raise ValueError(
                "Indicator rule must either define explicit 'target' or set 'target_dari_csv: true'."
            )
        if self.target is not None and self.target <= Decimal("0"):
            raise ValueError("Indicator 'target' must be greater than 0.")
        return self


class IndicatorRulesConfig(BaseModel):
    """Top-level schema for `config/indicator_rules.yaml` (ADR-006)."""

    periode: str = Field(min_length=4)
    revisi: int = Field(ge=1)
    aturan_umum: GeneralIndicatorRules
    indikator: dict[str, IndicatorRuleEntry]

    @model_validator(mode="after")
    def _ensure_non_empty_indicators(self) -> IndicatorRulesConfig:
        if not self.indikator:
            raise ValueError("indicator_rules.yaml must define at least one indicator entry.")
        return self


class BinaryAssetSpec(BaseModel):
    """Pinned binary archive specification in `config/assets.yaml`."""

    filename: str = Field(min_length=1)
    url: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(gt=0)
    extract_dir: str = Field(min_length=1)
    executable: str = Field(min_length=1)

    @field_validator("sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        clean = value.strip().lower()
        if len(clean) != 64 or any(c not in "0123456789abcdef" for c in clean):
            raise ValueError("sha256 must be a 64-character lowercase hex digest.")
        return clean


class ModelAssetSpec(BaseModel):
    """Pinned GGUF model specification in `config/assets.yaml`."""

    repo: str = Field(min_length=1)
    license: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    url: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(gt=0)
    dest: str = Field(min_length=1)

    @field_validator("sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        clean = value.strip().lower()
        if len(clean) != 64 or any(c not in "0123456789abcdef" for c in clean):
            raise ValueError("sha256 must be a 64-character lowercase hex digest.")
        return clean


class AssetsConfig(BaseModel):
    """Top-level schema for `config/assets.yaml`."""

    version: int = Field(default=1, ge=1)
    llama_build: str = Field(min_length=1)
    binaries: dict[str, BinaryAssetSpec]
    models: dict[str, ModelAssetSpec]


class AppSettings(BaseSettings):
    """Environment settings shared by manage.py, Gateway (:8000), and Assistant (:8001)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llama_chat_host: str = "127.0.0.1"
    llama_chat_port: int = Field(default=8081, ge=1024, le=65535)
    llama_embed_host: str = "127.0.0.1"
    llama_embed_port: int = Field(default=8082, ge=1024, le=65535)
    llama_internal_api_key: str = "internal-loopback-dev-key"
    llama_ctx_size: int = Field(default=8192, ge=512)
    llama_parallel_slots: int = Field(default=2, ge=1)

    gateway_host: str = "127.0.0.1"
    gateway_port: int = Field(default=8000, ge=1024, le=65535)
    gateway_api_keys_path: str = ""
    gateway_max_queue: int = Field(default=8, ge=1)
    gateway_rate_limit_rpm: int = Field(default=30, ge=1)
    gateway_upstream_timeout_sec: float = Field(default=120.0, gt=0)
    gateway_default_max_tokens: int = Field(default=1024, ge=16)
    gateway_telemetry_apps: str = "app_dokumen,admin,ops"
    gateway_auth_fail_rpm: int = Field(default=60, ge=1)

    assistant_host: str = "127.0.0.1"
    assistant_port: int = Field(default=8001, ge=1024, le=65535)
    gateway_base_url: str = "http://127.0.0.1:8000"
    app_dokumen_api_key: str = ""
    assistant_api_token: str = ""
    assistant_rate_limit_rpm: int = Field(default=60, ge=1)

    mock_api_base_url: str = "http://127.0.0.1:8099"

    hf_hub_offline: int = 1
    transformers_offline: int = 1


def _load_yaml_dict(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"Required configuration file not found: {path}")
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"Expected YAML mapping in {path}, got {type(loaded).__name__}.")
    return loaded


def load_documents_manifest(path: Path | None = None) -> DocumentsManifestConfig:
    """Load and validate `config/documents_manifest.yaml`."""
    target = path or (get_project_root() / "config" / "documents_manifest.yaml")
    return DocumentsManifestConfig.model_validate(_load_yaml_dict(target))


def load_indicator_rules(path: Path | None = None) -> IndicatorRulesConfig:
    """Load and validate `config/indicator_rules.yaml`."""
    target = path or (get_project_root() / "config" / "indicator_rules.yaml")
    return IndicatorRulesConfig.model_validate(_load_yaml_dict(target))


def load_assets_config(path: Path | None = None) -> AssetsConfig:
    """Load and validate `config/assets.yaml`."""
    target = path or (get_project_root() / "config" / "assets.yaml")
    return AssetsConfig.model_validate(_load_yaml_dict(target))


def load_app_settings(env_file: Path | str | None = None) -> AppSettings:
    """Load `AppSettings` from environment variables and optional `.env` file."""
    if env_file is not None:
        return AppSettings(_env_file=env_file)
    default_env = get_project_root() / ".env"
    if default_env.is_file():
        return AppSettings(_env_file=default_env)
    return AppSettings(_env_file=None)
