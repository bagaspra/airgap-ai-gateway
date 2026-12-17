"""Privacy-preserving structured JSONL event logger for audit and security logs.

Enforces ADR-003 at the utility boundary: forbidden content keys (`prompt`,
`messages`, `content`, `response_text`, `jawaban`, `raw_key`, `authorization`,
`api_key`) are rejected recursively across nested dicts and lists.
"""

from __future__ import annotations

import json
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


def append_jsonl_event(log_path: Path, event: dict[str, Any]) -> dict[str, Any]:
    """Validate privacy constraints, attach ISO-8601 UTC timestamp, and append one JSONL line."""
    _assert_no_forbidden_keys(event)
    record: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        **event,
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    return record
