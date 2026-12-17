"""Layer 2 tests for F04: bounded queue 429, token-bucket rate limit, SSE TTFT, and PID RSS."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from src.common.auth import ApiKeysRegistry, generate_api_key, hash_api_key
from src.common.config import AppSettings
from src.gateway.app import create_app
from src.gateway.limiter import RateLimitExceededError, TokenBucketLimiter


def test_token_bucket_refill_and_429() -> None:
    limiter = TokenBucketLimiter(requests_per_minute=2)
    limiter.consume("app_a", now=0.0)
    limiter.consume("app_a", now=0.0)
    with pytest.raises(RateLimitExceededError) as exc_info:
        limiter.consume("app_a", now=0.0)
    assert exc_info.value.retry_after_sec >= 1

    # After 30 seconds at 2 rpm (= 1 token/30s), 1 token has refilled
    limiter.consume("app_a", now=30.0)


@pytest.mark.asyncio
async def test_bounded_queue_returns_429_on_overflow(tmp_path: Path) -> None:
    key = generate_api_key(32)
    registry = ApiKeysRegistry(version=1, keys={hash_api_key(key): "app_load"})
    settings = AppSettings(
        _env_file=None,
        llama_parallel_slots=1,
        gateway_max_queue=1,
        gateway_rate_limit_rpm=100,
    )
    release_first = asyncio.Event()
    entered_first = asyncio.Event()

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        if not entered_first.is_set():
            entered_first.set()
            await release_first.wait()
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1},
            },
        )

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(slow_handler))
    app = create_app(
        settings=settings,
        api_keys_override=registry,
        audit_log_path=tmp_path / "gateway_audit.jsonl",
        pid_dir=tmp_path / "run",
        http_client=async_client,
    )

    transport = httpx.ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {key}"}
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            t1 = asyncio.create_task(
                client.post("/v1/chat/completions", headers=headers, json={"messages": []})
            )
            await entered_first.wait()
            # Slot (1) is busy; t2 takes the single queue spot (max_queue=1)
            t2 = asyncio.create_task(
                client.post("/v1/chat/completions", headers=headers, json={"messages": []})
            )
            await asyncio.sleep(0.05)

            # 3rd concurrent request overflows slot + queue -> immediate 429 + Retry-After
            r3 = await client.post("/v1/chat/completions", headers=headers, json={"messages": []})
            assert r3.status_code == 429
            assert int(r3.headers["Retry-After"]) >= 1

            release_first.set()
            r1, r2 = await asyncio.gather(t1, t2)
            assert r1.status_code == 200
            assert r2.status_code == 200


def test_rate_limit_endpoint_returns_429_and_telemetry_reads_target_pid_rss(tmp_path: Path) -> None:
    key = generate_api_key(32)
    registry = ApiKeysRegistry(version=1, keys={hash_api_key(key): "app_dokumen"})
    settings = AppSettings(
        _env_file=None,
        llama_ctx_size=8192,
        gateway_rate_limit_rpm=3,
    )
    audit_path = tmp_path / "gateway_audit.jsonl"
    pid_dir = tmp_path / "run"
    pid_dir.mkdir(parents=True, exist_ok=True)

    # Spawn a separate child process so we prove RSS is read from the PID file target, not Gateway PID
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        (pid_dir / "llama_chat.pid").write_text(f"{child.pid}\n", encoding="utf-8")

        async def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/metrics":
                return httpx.Response(200, text="llamacpp:requests_processing 0\n")
            if request.url.path == "/v1/chat/completions":
                sse = (
                    b'data: {"id":"1","choices":[{"delta":{"role":"assistant"}}]}\n\n'
                    b'data: {"id":"1","choices":[{"delta":{"content":"Satu"}}]}\n\n'
                    b'data: {"id":"1","choices":[{"delta":{"content":" dua"}}],"usage":{"prompt_tokens":3,"completion_tokens":2},"timings":{"predicted_per_second":55.5,"prompt_per_second":120.0}}\n\n'
                    b"data: [DONE]\n\n"
                )
                return httpx.Response(200, content=sse, headers={"Content-Type": "text/event-stream"})
            return httpx.Response(404)

        app = create_app(
            settings=settings,
            api_keys_override=registry,
            audit_log_path=audit_path,
            pid_dir=pid_dir,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        )
        headers = {"Authorization": f"Bearer {key}"}

        with TestClient(app) as client:
            # 1. Stream SSE -> measures TTFT and records llama-server timings
            with client.stream(
                "POST",
                "/v1/chat/completions",
                headers=headers,
                json={"messages": [{"role": "user", "content": "Tes"}], "stream": True},
            ) as r_sse:
                assert r_sse.status_code == 200
                _ = b"".join(r_sse.iter_bytes())

            # 2. Telemetry endpoint (does not consume rate bucket, does not dilute inference p50)
            r_tel = client.get("/v1/telemetry", headers=headers)
            assert r_tel.status_code == 200
            tel = r_tel.json()
            assert tel["processes"]["llama_chat"]["pid"] == child.pid
            assert tel["processes"]["llama_chat"]["pid"] != os.getpid()
            assert tel["processes"]["llama_chat"]["rss_mb"] > 0.0
            assert tel["processes"]["llama_chat"]["ctx_size"] == 8192
            assert tel["processes"]["llama_chat"]["ctx_size_per_slot"] == 4096
            assert tel["queue"]["in_flight"] == 0
            assert tel["queue"]["queued"] == 0
            assert tel["metrics"]["last_ttft_ms"] is not None
            assert tel["metrics"]["last_predicted_per_second"] == 55.5
            assert tel["metrics"]["last_prompt_per_second"] == 120.0

            p50_before_polling = tel["metrics"]["latency_p50_ms"]
            for _ in range(5):
                assert client.get("/v1/models", headers=headers).status_code == 200
                assert client.get("/v1/telemetry", headers=headers).status_code == 200
            tel_after = client.get("/v1/telemetry", headers=headers).json()
            assert tel_after["metrics"]["latency_p50_ms"] == p50_before_polling

            # 3. /metrics passthrough
            r_met = client.get("/metrics", headers=headers)
            assert r_met.status_code == 200
            assert "llamacpp:requests_processing" in r_met.text

            # 4. Exhaust remaining rate bucket (rpm=3; 1 used on chat) -> 4th call gets 429
            assert client.post("/v1/chat/completions", headers=headers, json={"messages": [], "stream": True}).status_code == 200
            assert client.post("/v1/chat/completions", headers=headers, json={"messages": [], "stream": True}).status_code == 200
            r_rl = client.post("/v1/chat/completions", headers=headers, json={"messages": [], "stream": True})
            assert r_rl.status_code == 429
            assert int(r_rl.headers["Retry-After"]) >= 1
    finally:
        child.terminate()
        child.wait(timeout=5)
        # Ensure jsonl was written validly
        lines = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
        assert any(row["status"] == 429 for row in lines)
