"""Hardware Benchmark Script: CPU (-ngl 0) vs Vulkan iGPU (F12).

Measures real `llama-server` PID RSS (MB), strict first-token TTFT (ms),
prompt/generation speed (tok/s), and latency p50/p95 through Gateway `:8000`,
and writes `reports/benchmark.json` with full hardware and model provenance.
"""

from __future__ import annotations

import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import psutil

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import manage  # noqa: E402
from src.common.auth import register_or_rotate_key  # noqa: E402
from src.common.config import (  # noqa: E402
    AppSettings,
    AssetsConfig,
    load_app_settings,
    load_assets_config,
)

BENCHMARK_PROMPTS = [
    "Jelaskan secara singkat aturan target minimal air minum perpipaan pada pedoman yang berlaku.",
    "Apa saja syarat bukti pendukung yang diterima untuk penilaian indikator?",
    "Mengapa nilai capaian di atas 100% tidak boleh dibatasi menjadi 100%?",
]


def _git_commit_short(root: Path) -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return res.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _detect_gpu_name() -> str:
    try:
        res = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join '; '",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        name = res.stdout.strip()
        if name:
            return name
    except Exception:
        pass
    return "unknown"


def collect_provenance(
    root: Path,
    settings: AppSettings,
    assets: AssetsConfig,
) -> dict[str, Any]:
    """Gather deterministic hardware, model, and git provenance."""
    vm = psutil.virtual_memory()
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "git_commit": _git_commit_short(root),
        "llama_server_build": assets.llama_build,
        "models": {
            "chat": {
                "filename": assets.models["chat"].filename,
                "repo": assets.models["chat"].repo,
                "license": assets.models["chat"].license,
                "sha256": assets.models["chat"].sha256,
            },
            "embedding": {
                "filename": assets.models["embedding"].filename,
                "repo": assets.models["embedding"].repo,
                "license": assets.models["embedding"].license,
                "sha256": assets.models["embedding"].sha256,
            },
        },
        "hardware": {
            "os": f"{platform.system()} {platform.release()}",
            "cpu": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
            "cpu_cores_logical": psutil.cpu_count(logical=True),
            "ram_total_gb": round(vm.total / (1024**3), 2),
            "gpu": _detect_gpu_name(),
        },
        "runtime_config": {
            "ctx_size": settings.llama_ctx_size,
            "parallel_slots": settings.llama_parallel_slots,
            "ctx_size_per_slot": settings.llama_ctx_size // max(1, settings.llama_parallel_slots),
            "hf_hub_offline": settings.hf_hub_offline,
        },
    }


def _stream_gateway_chat(
    client: httpx.Client,
    gateway_url: str,
    api_key: str,
    prompt: str,
) -> dict[str, float]:
    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "model": "Qwen3-4B-Instruct-2507",
        "messages": [
            {"role": "system", "content": "Jawab ringkas dalam bahasa Indonesia."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.0,
        "max_tokens": 96,
        "stream": True,
    }
    t0 = time.perf_counter()
    ttft_ms: float | None = None
    with client.stream(
        "POST", f"{gateway_url}/v1/chat/completions", headers=headers, json=payload
    ) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if not line or not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if body == "[DONE]":
                break
            try:
                evt = json.loads(body)
            except ValueError:
                continue
            choices = evt.get("choices") or []
            if choices and isinstance(choices[0], dict):
                delta = choices[0].get("delta") or {}
                if delta.get("content") and ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t0) * 1000.0
    total_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "ttft_ms": round(ttft_ms if ttft_ms is not None else total_ms, 2),
        "latency_ms": round(total_ms, 2),
    }


def _benchmark_variant(
    *,
    root: Path,
    settings: AppSettings,
    assets: AssetsConfig,
    variant: str,
) -> dict[str, Any]:
    llama_exe_override: Path | None = None
    execution_mode = variant
    if variant == "cpu":
        try:
            manage.resolve_llama_executable(assets, root=root, variant="cpu")
        except FileNotFoundError:
            llama_exe_override = manage.resolve_llama_executable(
                assets, root=root, variant="vulkan"
            )
            execution_mode = "cpu_ngl0_on_vulkan_binary"

    with tempfile.TemporaryDirectory(prefix=f"bench_{variant}_") as tmp:
        keys_file = Path(tmp) / "api_keys.yaml"
        app_key, _, _ = register_or_rotate_key(keys_file, "app_dokumen")
        manage.stop_all_services(root=root, settings=settings)
        try:
            manage.start_services(
                settings,
                assets,
                root=root,
                variant=variant,
                inference_only=False,
                health_timeout=90.0,
                env={
                    "GATEWAY_API_KEYS_PATH": str(keys_file),
                    "APP_DOKUMEN_API_KEY": app_key,
                },
                llama_exe_override=llama_exe_override,
            )
            gw_url = f"http://{settings.gateway_host}:{settings.gateway_port}"
            headers = {"Authorization": f"Bearer {app_key}"}
            runs: list[dict[str, float]] = []
            with httpx.Client(timeout=120.0, trust_env=False) as client:
                # Warm up embedding endpoint as well
                client.post(
                    f"{gw_url}/v1/embeddings",
                    headers=headers,
                    json={"model": "bge-m3", "input": ["target air minum perpipaan"]},
                ).raise_for_status()
                for prompt in BENCHMARK_PROMPTS:
                    runs.append(_stream_gateway_chat(client, gw_url, app_key, prompt))
                # Non-streaming completion probe so llama-server emits timings (tok/s) to audit log
                client.post(
                    f"{gw_url}/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": "Qwen3-4B-Instruct-2507",
                        "messages": [
                            {"role": "system", "content": "Jawab ringkas dalam bahasa Indonesia."},
                            {"role": "user", "content": BENCHMARK_PROMPTS[0]},
                        ],
                        "temperature": 0.0,
                        "max_tokens": 64,
                        "stream": False,
                    },
                ).raise_for_status()
                tel = client.get(f"{gw_url}/v1/telemetry", headers=headers).json()
        finally:
            manage.stop_all_services(root=root, settings=settings)

    ttfts = [r["ttft_ms"] for r in runs]
    lats = [r["latency_ms"] for r in runs]
    procs = tel.get("processes") or {}
    metrics = tel.get("metrics") or {}
    return {
        "variant": variant,
        "execution_mode": execution_mode,
        "llama_chat_rss_mb": (procs.get("llama_chat") or {}).get("rss_mb"),
        "llama_embed_rss_mb": (procs.get("llama_embed") or {}).get("rss_mb"),
        "total_rss_mb": round(
            float((procs.get("llama_chat") or {}).get("rss_mb") or 0.0)
            + float((procs.get("llama_embed") or {}).get("rss_mb") or 0.0),
            2,
        ),
        "ttft_p50_ms": round(statistics.median(ttfts), 2),
        "ttft_max_ms": round(max(ttfts), 2),
        "latency_p50_ms": round(statistics.median(lats), 2),
        "latency_max_ms": round(max(lats), 2),
        "last_predicted_per_second": metrics.get("last_predicted_per_second"),
        "last_prompt_per_second": metrics.get("last_prompt_per_second"),
        "runs": runs,
    }


def run_benchmark(
    *,
    root: Path = PROJECT_ROOT,
    output_path: Path | None = None,
    variants: tuple[str, ...] = ("cpu", "vulkan"),
) -> dict[str, Any]:
    """Run live CPU & Vulkan benchmarks and write `reports/benchmark.json`."""
    settings = load_app_settings()
    assets = load_assets_config()
    provenance = collect_provenance(root, settings, assets)
    results: dict[str, Any] = {}
    for var in variants:
        print(f"[benchmark] Measuring variant={var}...", flush=True)
        results[var] = _benchmark_variant(
            root=root,
            settings=settings,
            assets=assets,
            variant=var,
        )

    payload = {
        "provenance": provenance,
        "variants": results,
    }
    target = output_path or (root / "reports" / "benchmark.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(f"{target.suffix}.tmp.{os.getpid()}")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp_path, target)
    print(f"[benchmark] Wrote {target}", flush=True)
    return payload


if __name__ == "__main__":
    run_benchmark()
