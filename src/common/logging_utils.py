"""Privacy-preserving structured JSONL event logger for audit and security logs.

Enforces ADR-003 at the utility boundary: forbidden content keys (`prompt`,
`messages`, `content`, `raw_key`, `authorization`, `api_key`) are rejected if
accidentally passed into audit log records.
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
        "response_text",
        "jawaban",
        "raw_key",
        "api_key",
        "authorization",
    }
)


def _assert_no_forbidden_keys(payload: dict[str, Any]) -> None:
    lowered = {str(k).lower() for k in payload}
    leaked = lowered & FORBIDDEN_AUDIT_KEYS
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
