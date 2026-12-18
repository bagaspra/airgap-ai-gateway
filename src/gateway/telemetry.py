"""Runtime telemetry collector for Gateway (:8000): llama-server PID RSS & audit stats."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import psutil

from src.common.config import AppSettings
from src.common.logging_utils import read_jsonl_tail_lines

_INFERENCE_ENDPOINTS = frozenset({"/v1/chat/completions", "/v1/embeddings"})


def read_process_rss_by_pid_file(pid_file: Path) -> dict[str, Any]:
    """Read RSS memory (MB) from the target PID stored in `pid_file`."""
    if not pid_file.is_file():
        return {"pid": None, "alive": False, "rss_bytes": 0, "rss_mb": 0.0}
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
    except ValueError:
        return {"pid": None, "alive": False, "rss_bytes": 0, "rss_mb": 0.0}

    try:
        proc = psutil.Process(pid)
        if not proc.is_running():
            return {"pid": pid, "alive": False, "rss_bytes": 0, "rss_mb": 0.0}
        rss_bytes = int(proc.memory_info().rss)
        return {
            "pid": pid,
            "alive": True,
            "rss_bytes": rss_bytes,
            "rss_mb": round(rss_bytes / (1024 * 1024), 2),
        }
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return {"pid": pid, "alive": False, "rss_bytes": 0, "rss_mb": 0.0}


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return round(ordered[low], 2)
    frac = rank - low
    val = ordered[low] + frac * (ordered[high] - ordered[low])
    return round(val, 2)


def summarize_audit_metrics(audit_log_path: Path, max_lines: int = 1000) -> dict[str, Any]:
    """Compute p50/p95 latency, TTFT, and llama-server timings from `gateway_audit.jsonl`."""
    if not audit_log_path.is_file():
        return {
            "total_requests": 0,
            "status_401_count": 0,
            "status_429_count": 0,
            "latency_p50_ms": None,
            "latency_p95_ms": None,
            "avg_ttft_ms": None,
            "last_ttft_ms": None,
            "avg_predicted_per_second": None,
            "last_predicted_per_second": None,
            "last_prompt_per_second": None,
        }

    lines = read_jsonl_tail_lines(audit_log_path, max_lines=max_lines)
    latencies: list[float] = []
    ttfts: list[float] = []
    pred_speeds: list[float] = []
    last_prompt_tps: float | None = None
    total = 0
    count_401 = 0
    count_429 = 0

    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        total += 1
        status_code = row.get("status")
        if status_code == 401:
            count_401 += 1
        elif status_code == 429:
            count_429 += 1

        if (
            isinstance(row.get("latency_ms"), int | float)
            and status_code == 200
            and row.get("endpoint") in _INFERENCE_ENDPOINTS
        ):
            latencies.append(float(row["latency_ms"]))
        if isinstance(row.get("ttft_ms"), int | float):
            ttfts.append(float(row["ttft_ms"]))
        if isinstance(row.get("predicted_per_second"), int | float):
            pred_speeds.append(float(row["predicted_per_second"]))
        if isinstance(row.get("prompt_per_second"), int | float):
            last_prompt_tps = float(row["prompt_per_second"])

    return {
        "total_requests": total,
        "status_401_count": count_401,
        "status_429_count": count_429,
        "latency_p50_ms": _percentile(latencies, 50.0),
        "latency_p95_ms": _percentile(latencies, 95.0),
        "avg_ttft_ms": round(sum(ttfts) / len(ttfts), 2) if ttfts else None,
        "last_ttft_ms": round(ttfts[-1], 2) if ttfts else None,
        "avg_predicted_per_second": round(sum(pred_speeds) / len(pred_speeds), 2)
        if pred_speeds
        else None,
        "last_predicted_per_second": round(pred_speeds[-1], 2) if pred_speeds else None,
        "last_prompt_per_second": round(last_prompt_tps, 2)
        if last_prompt_tps is not None
        else None,
    }


def collect_gateway_telemetry(
    *,
    settings: AppSettings,
    pid_dir: Path,
    audit_log_path: Path,
    in_flight: int,
    queued: int,
) -> dict[str, Any]:
    """Assemble `/v1/telemetry` payload using real llama-server PID RSS and audit metrics."""
    chat_proc = read_process_rss_by_pid_file(pid_dir / "llama_chat.pid")
    chat_proc["ctx_size"] = settings.llama_ctx_size
    chat_proc["parallel_slots"] = settings.llama_parallel_slots
    chat_proc["ctx_size_per_slot"] = settings.llama_ctx_size // settings.llama_parallel_slots

    embed_proc = read_process_rss_by_pid_file(pid_dir / "llama_embed.pid")

    return {
        "processes": {
            "llama_chat": chat_proc,
            "llama_embed": embed_proc,
        },
        "note_memory": (
            "RSS reflects host process memory for llama-server PIDs; "
            "Vulkan shared iGPU allocations are managed separately by the driver."
        ),
        "queue": {
            "max_concurrent": settings.llama_parallel_slots,
            "max_queue": settings.gateway_max_queue,
            "in_flight": in_flight,
            "queued": queued,
        },
        "metrics": summarize_audit_metrics(audit_log_path),
    }
