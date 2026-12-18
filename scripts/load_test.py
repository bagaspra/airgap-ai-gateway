"""Realistic Multi-Key Office Arrival & Burst Saturation Benchmark (F17).

Runs two complementary workloads against the live offline Gateway (`:8000`) and
Assistant (`:8001`):
1. `office_arrival_poisson`: Simulates a 30-person office using 5 separate registered
   application keys (`app_dokumen`, `app_hr`, `app_keuangan`, `app_audit`, `app_ops`)
   under seeded Poisson inter-arrival pacing, measuring queue wait / latency p50 & p95.
2. `burst_saturation_invariants`: Fires concurrent burst traffic across multiple keys
   to saturate the `-np 2` slots + bounded queue and verifies structural invariants:
   - zero HTTP 5xx responses
   - every HTTP 429 carries `Retry-After` and distinct `error.code`
     (`rate_limit_exceeded`, `queue_full`, or `embed_queue_full`)
   - clean queue drain (`in_flight == 0` and `queued == 0`) after burst finishes
   - deterministic `Decimal` indicator results remain exact (`I1=96.47`, `I2=128.89`).
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import manage  # noqa: E402
from scripts.benchmark import collect_provenance  # noqa: E402
from src.common.auth import register_or_rotate_key  # noqa: E402
from src.common.config import load_app_settings, load_assets_config  # noqa: E402

OFFICE_APP_NAMES = (
    "app_dokumen",
    "app_hr",
    "app_keuangan",
    "app_audit",
    "app_ops",
)


def generate_poisson_interarrivals(
    *,
    rate_per_sec: float,
    count: int,
    seed: int = 42,
) -> list[float]:
    """Generate deterministic Poisson inter-arrival delays in seconds."""
    if rate_per_sec <= 0:
        raise ValueError("rate_per_sec must be positive")
    if count < 0:
        raise ValueError("count must be non-negative")
    rng = random.Random(seed)
    return [round(rng.expovariate(rate_per_sec), 4) for _ in range(count)]


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


async def _single_chat_probe(
    client: httpx.AsyncClient,
    gateway_url: str,
    api_key: str,
    prompt_text: str,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    resp = await client.post(
        f"{gateway_url}/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": "qwen3-4b-instruct-2507",
            "messages": [{"role": "user", "content": prompt_text}],
            "max_tokens": 24,
            "temperature": 0.0,
        },
    )
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    error_code = None
    if resp.status_code == 429:
        try:
            body = resp.json()
            error_code = (body.get("error") or {}).get("code")
        except ValueError:
            error_code = None
    return {
        "status_code": resp.status_code,
        "latency_ms": latency_ms,
        "retry_after": resp.headers.get("Retry-After"),
        "error_code": error_code,
    }


async def run_office_arrival_workload(
    *,
    gateway_url: str,
    app_keys: dict[str, str],
    total_requests: int = 12,
    arrival_rate_per_sec: float = 1.5,
    seed: int = 42,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Run seeded Poisson multi-key workload simulating a 30-person office arrival stream."""
    delays = generate_poisson_interarrivals(
        rate_per_sec=arrival_rate_per_sec,
        count=total_requests,
        seed=seed,
    )
    key_list = list(app_keys.values())
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=120.0, trust_env=False)

    tasks: list[asyncio.Task[dict[str, Any]]] = []
    t_start = time.perf_counter()
    try:
        for idx, delay in enumerate(delays):
            if idx > 0 and delay > 0:
                await asyncio.sleep(delay)
            key = key_list[idx % len(key_list)]
            tasks.append(
                asyncio.create_task(
                    _single_chat_probe(
                        http,
                        gateway_url,
                        key,
                        f"Jawab singkat: apa kepanjangan RTH pada pedoman? (req {idx + 1})",
                    )
                )
            )
        outcomes = await asyncio.gather(*tasks)
    finally:
        if owns_client:
            await http.aclose()

    wall_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    return _summarize_outcomes(
        name="office_arrival_poisson",
        outcomes=outcomes,
        wall_ms=wall_ms,
        extra={
            "seed": seed,
            "arrival_rate_per_sec": arrival_rate_per_sec,
            "distinct_keys": len(app_keys),
            "modeled_office_size": 30,
        },
    )


async def run_burst_saturation_workload(
    *,
    gateway_url: str,
    app_keys: dict[str, str],
    burst_size: int = 16,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Fire concurrent multi-key burst requests to test 429 invariants & queue drain."""
    key_list = list(app_keys.values())
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=120.0, trust_env=False)
    t_start = time.perf_counter()
    try:
        tasks = [
            asyncio.create_task(
                _single_chat_probe(
                    http,
                    gateway_url,
                    key_list[i % len(key_list)],
                    f"Sebutkan target minimal I1 air minum perpipaan dalam satu kalimat. (burst {i + 1})",
                )
            )
            for i in range(burst_size)
        ]
        outcomes = await asyncio.gather(*tasks)
    finally:
        if owns_client:
            await http.aclose()

    wall_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    return _summarize_outcomes(
        name="burst_saturation_invariants",
        outcomes=outcomes,
        wall_ms=wall_ms,
        extra={"burst_size": burst_size, "distinct_keys": len(app_keys)},
    )


def _summarize_outcomes(
    *,
    name: str,
    outcomes: list[dict[str, Any]],
    wall_ms: float,
    extra: dict[str, Any],
) -> dict[str, Any]:
    latencies_200 = [float(o["latency_ms"]) for o in outcomes if o["status_code"] == 200]
    all_latencies = [float(o["latency_ms"]) for o in outcomes]
    status_counts: dict[str, int] = {}
    code_counts: dict[str, int] = {}
    missing_retry_after = 0
    missing_error_code = 0

    for o in outcomes:
        sc = str(o["status_code"])
        status_counts[sc] = status_counts.get(sc, 0) + 1
        if o["status_code"] == 429:
            if not o["retry_after"] or int(str(o["retry_after"])) < 1:
                missing_retry_after += 1
            if not o["error_code"]:
                missing_error_code += 1
            else:
                ec = str(o["error_code"])
                code_counts[ec] = code_counts.get(ec, 0) + 1

    count_5xx = sum(1 for o in outcomes if int(o["status_code"]) >= 500)
    return {
        "workload": name,
        **extra,
        "total_requests": len(outcomes),
        "wall_time_ms": wall_ms,
        "status_counts": status_counts,
        "http_5xx_count": count_5xx,
        "rate_429_reason_counts": code_counts,
        "missing_retry_after_on_429": missing_retry_after,
        "missing_error_code_on_429": missing_error_code,
        "latency_200_p50_ms": _percentile(latencies_200, 50),
        "latency_200_p95_ms": _percentile(latencies_200, 95),
        "latency_all_p95_ms": _percentile(all_latencies, 95),
    }


def run_live_load_benchmark(
    *,
    root: Path = PROJECT_ROOT,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Start live offline stack, run both workloads, verify drain & Decimal accuracy, write JSON."""
    settings = load_app_settings()
    assets = load_assets_config()
    provenance = collect_provenance(root, settings, assets)

    with tempfile.TemporaryDirectory(prefix="load_stack_") as tmp:
        keys_file = Path(tmp) / "api_keys.yaml"
        app_keys: dict[str, str] = {}
        for app_name in OFFICE_APP_NAMES:
            raw_key, _, _ = register_or_rotate_key(keys_file, app_name)
            app_keys[app_name] = raw_key

        manage.stop_all_services(root=root, settings=settings)
        try:
            manage.start_services(
                settings,
                assets,
                root=root,
                variant="vulkan",
                inference_only=False,
                health_timeout=90.0,
                env={
                    "GATEWAY_API_KEYS_PATH": str(keys_file),
                    "APP_DOKUMEN_API_KEY": app_keys["app_dokumen"],
                },
            )
            gw_url = f"http://{settings.gateway_host}:{settings.gateway_port}"
            asst_url = f"http://{settings.assistant_host}:{settings.assistant_port}"

            office_res = asyncio.run(
                run_office_arrival_workload(
                    gateway_url=gw_url,
                    app_keys=app_keys,
                    total_requests=10,
                    arrival_rate_per_sec=1.5,
                    seed=42,
                )
            )
            burst_res = asyncio.run(
                run_burst_saturation_workload(
                    gateway_url=gw_url,
                    app_keys=app_keys,
                    burst_size=14,
                )
            )

            with httpx.Client(timeout=15.0, trust_env=False) as client:
                tel_resp = client.get(
                    f"{gw_url}/v1/telemetry",
                    headers={"Authorization": f"Bearer {app_keys['app_dokumen']}"},
                )
                tel_resp.raise_for_status()
                tel = tel_resp.json()

                ind_resp = client.get(f"{asst_url}/api/indicators")
                ind_resp.raise_for_status()
                ind_data = ind_resp.json()
                by_code = {row["kode"]: row for row in ind_data["indikator"]}

            queue_state = tel.get("queue") or {}
            invariants = {
                "zero_http_5xx": (
                    office_res["http_5xx_count"] == 0 and burst_res["http_5xx_count"] == 0
                ),
                "all_429_have_retry_after_and_reason_code": (
                    office_res["missing_retry_after_on_429"] == 0
                    and office_res["missing_error_code_on_429"] == 0
                    and burst_res["missing_retry_after_on_429"] == 0
                    and burst_res["missing_error_code_on_429"] == 0
                ),
                "queue_drained_to_zero": (
                    queue_state.get("in_flight") == 0 and queue_state.get("queued") == 0
                ),
                "decimal_calculator_exact": (
                    by_code["I1"]["capaian"] == 96.47 and by_code["I2"]["capaian"] == 128.89
                ),
            }
        finally:
            manage.stop_all_services(root=root, settings=settings)

    report = {
        "measured_at_utc": datetime.now(UTC).isoformat(),
        "hardware_disclaimer": (
            "Measured on local demo laptop (AMD Radeon 780M iGPU, -np 2 slots). "
            "Figures reflect single-laptop demo capacity, not production server sizing."
        ),
        "provenance": provenance,
        "workloads": {
            "office_arrival_poisson": office_res,
            "burst_saturation_invariants": burst_res,
        },
        "post_burst_queue_state": queue_state,
        "invariants": invariants,
    }

    target = output_path or (root / "reports" / "load_test.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = target.with_suffix(f".json.tmp.{os.getpid()}")
    tmp_out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp_out, target)
    print(f"[load_test] Wrote {target} (invariants={invariants})", flush=True)
    return report


if __name__ == "__main__":
    run_live_load_benchmark()
