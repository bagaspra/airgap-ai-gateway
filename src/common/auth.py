"""SHA-256 API key hashing, constant-time verification, and YAML registry persistence.

Security invariants (ADR-003):
- Plaintext keys are generated via `secrets.token_urlsafe(32)` and shown once.
- `config/api_keys.yaml` stores only `sha256_hex -> app_name`.
- Verification compares 64-char SHA-256 hex digests using `hmac.compare_digest`
  across all entries to avoid early-exit timing leaks.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import tempfile
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_APP_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,63}$")


class ApiKeysRegistry(BaseModel):
    """Pydantic schema for `config/api_keys.yaml` (`sha256(key) -> app_name`)."""

    version: int = Field(default=1, ge=1)
    keys: dict[str, str] = Field(default_factory=dict)

    @field_validator("keys")
    @classmethod
    def _validate_hashed_keys(cls, value: dict[str, str]) -> dict[str, str]:
        normalized: dict[str, str] = {}
        for digest, app_name in value.items():
            clean_digest = digest.strip().lower()
            if not _SHA256_HEX_RE.match(clean_digest):
                raise ValueError(
                    "Invalid key entry in api_keys.yaml: keys must be 64-char lowercase "
                    "SHA-256 hex digests (plaintext API keys are forbidden)."
                )
            clean_app = app_name.strip()
            if not _APP_NAME_RE.match(clean_app):
                raise ValueError(
                    f"Invalid application name {app_name!r}: use 2-64 alphanumeric, '_' or '-' chars."
                )
            normalized[clean_digest] = clean_app
        return normalized


def generate_api_key(nbytes: int = 32) -> str:
    """Return a cryptographically strong URL-safe API key token."""
    if nbytes < 24:
        raise ValueError("API key entropy must be at least 24 bytes.")
    return secrets.token_urlsafe(nbytes)


def hash_api_key(raw_key: str) -> str:
    """Compute the lowercase SHA-256 hex digest of a raw API key."""
    if not raw_key or not raw_key.strip():
        raise ValueError("Cannot hash an empty API key.")
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def verify_api_key(raw_key: str | None, registry: ApiKeysRegistry) -> str | None:
    """Verify `raw_key` against `registry` in constant time across registered hashes.

    Returns the bound `app_name` when valid, or `None` when missing/invalid.
    """
    if not raw_key or not raw_key.strip():
        return None
    candidate_digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    matched_app: str | None = None
    for stored_digest, app_name in registry.keys.items():
        if hmac.compare_digest(candidate_digest, stored_digest):
            matched_app = app_name
    return matched_app


def load_api_keys_registry(path: Path) -> ApiKeysRegistry:
    """Load and validate `api_keys.yaml` through `ApiKeysRegistry`."""
    if not path.is_file():
        return ApiKeysRegistry()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}, got {type(raw).__name__}.")
    return ApiKeysRegistry.model_validate(raw)


def save_api_keys_registry(path: Path, registry: ApiKeysRegistry) -> None:
    """Persist validated `ApiKeysRegistry` to `path` (hashes only, deterministic order)."""
    validated = ApiKeysRegistry.model_validate(registry.model_dump())
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# API Keys Registry for Private AI Server Gateway (:8000)\n"
        "# SECURITY INVARIANT: Only SHA-256 hex digests (64 lowercase hex chars) are stored here.\n"
        "# Plaintext keys are NEVER persisted. Generate or rotate keys via `python scripts/new_key.py <app_name>`.\n"
    )
    payload = {
        "version": validated.version,
        "keys": dict(sorted(validated.keys.items(), key=lambda item: (item[1], item[0]))),
    }
    body = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".api_keys_", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(header + body)
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def register_or_rotate_key(
    path: Path,
    app_name: str,
    *,
    rotate: bool = True,
    raw_key: str | None = None,
) -> tuple[str, str, int]:
    """Create (or rotate) a key for `app_name`, persisting ONLY its SHA-256 digest.

    Returns `(plaintext_key, sha256_digest, revoked_previous_count)`.
    """
    clean_app = app_name.strip()
    if not _APP_NAME_RE.match(clean_app):
        raise ValueError(
            f"Invalid application name {app_name!r}: use 2-64 alphanumeric, '_' or '-' chars."
        )

    registry = load_api_keys_registry(path)
    updated_keys = dict(registry.keys)
    revoked_count = 0

    if rotate:
        to_remove = [digest for digest, owner in updated_keys.items() if owner == clean_app]
        for digest in to_remove:
            del updated_keys[digest]
            revoked_count += 1

    secret_token = raw_key if raw_key is not None else generate_api_key(32)
    digest = hash_api_key(secret_token)
    updated_keys[digest] = clean_app

    new_registry = ApiKeysRegistry(version=registry.version, keys=updated_keys)
    save_api_keys_registry(path, new_registry)
    return secret_token, digest, revoked_count
