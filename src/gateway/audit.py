"""Privacy-preserving audit logger for the Private AI Gateway (:8000)."""

from __future__ import annotations

from pathlib import Path

from src.common.logging_utils import append_jsonl_event


def record_gateway_audit(
    audit_log_path: Path,
    *,
    app_name: str,
    endpoint: str,
    method: str,
    status_code: int,
    latency_ms: float,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    ttft_ms: float | None = None,
    predicted_per_second: float | None = None,
    prompt_per_second: float | None = None,
    error: str | None = None,
) -> dict[str, object]:
    """Append one prompt-free audit record to `logs/gateway_audit.jsonl`."""
    event: dict[str, object] = {
        "app": app_name,
        "endpoint": endpoint,
        "method": method,
        "status": status_code,
        "latency_ms": round(latency_ms, 2),
    }
    if prompt_tokens is not None:
        event["prompt_tokens"] = prompt_tokens
    if completion_tokens is not None:
        event["completion_tokens"] = completion_tokens
    if ttft_ms is not None:
        event["ttft_ms"] = round(ttft_ms, 2)
    if predicted_per_second is not None:
        event["predicted_per_second"] = round(predicted_per_second, 2)
    if prompt_per_second is not None:
        event["prompt_per_second"] = round(prompt_per_second, 2)
    if error is not None:
        event["error"] = error
    return append_jsonl_event(audit_log_path, event)
