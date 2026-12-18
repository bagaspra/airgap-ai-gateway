"""Privacy-preserving structured JSONL event logger for audit and security logs.

Enforces ADR-003 at the utility boundary: forbidden content keys (`prompt`,
`messages`, `content`, `response_text`, `jawaban`, `raw_key`, `authorization`,
`api_key`) are rejected recursively across nested dicts and lists.
Includes bounded size-based log rotation and reverse-seek tail reading (BUG-05).
"""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FORBIDDEN_AUDIT_KEYS = frozenset(
    {
        "prompt",
        "messages",
        "content",
        "response_text",
        "jawaban",
        "raw_key",
        "api_key",
        "authorization",
    }
)

DEFAULT_MAX_LOG_BYTES = 10 * 1024 * 1024  # 10 MiB rotation cap
_LOG_WRITE_LOCK = threading.Lock()


def _find_forbidden_keys(obj: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        for key, val in obj.items():
            lowered = str(key).lower()
            if lowered in FORBIDDEN_AUDIT_KEYS:
                found.add(lowered)
            found.update(_find_forbidden_keys(val))
    elif isinstance(obj, list | tuple):
        for item in obj:
            found.update(_find_forbidden_keys(item))
    return found


def _assert_no_forbidden_keys(payload: dict[str, Any]) -> None:
    leaked = _find_forbidden_keys(payload)
    if leaked:
        raise ValueError(
            f"Refusing to write sensitive fields {sorted(leaked)} to structured audit JSONL."
        )


def append_jsonl_event(
    log_path: Path,
    event: dict[str, Any],
    *,
    max_bytes: int = DEFAULT_MAX_LOG_BYTES,
) -> dict[str, Any]:
    """Validate privacy constraints, attach ISO-8601 UTC timestamp, rotate if needed, and append."""
    _assert_no_forbidden_keys(event)
    record: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        **event,
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    with _LOG_WRITE_LOCK:
        if max_bytes > 0 and log_path.is_file():
            try:
                if log_path.stat().st_size >= max_bytes:
                    rotated = log_path.with_suffix(f"{log_path.suffix}.1")
                    os.replace(log_path, rotated)
            except OSError:
                pass
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    return record


def read_jsonl_tail_lines(
    log_path: Path,
    *,
    max_lines: int = 1000,
    max_bytes: int = 262_144,
) -> list[str]:
    """Read at most `max_lines` from EOF within `max_bytes` without loading the whole file."""
    if max_lines <= 0 or not log_path.is_file():
        return []
    try:
        file_size = log_path.stat().st_size
        if file_size == 0:
            return []
        read_size = min(file_size, max_bytes)
        with log_path.open("rb") as handle:
            handle.seek(file_size - read_size)
            chunk = handle.read(read_size)
    except OSError:
        return []

    text = chunk.decode("utf-8", errors="ignore")
    lines = text.splitlines()
    # If we started mid-file, discard the potentially truncated first line
    if read_size < file_size and lines:
        lines = lines[1:]
    return lines[-max_lines:]
