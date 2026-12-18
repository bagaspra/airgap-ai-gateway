"""Layer 2 unit tests for F17: 429 reason codes, seeded Poisson pacing & invariant checks."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from scripts.load_test import (
    _summarize_outcomes,
    generate_poisson_interarrivals,
    run_burst_saturation_workload,
    run_office_arrival_workload,
)
from src.common.auth import ApiKeysRegistry, generate_api_key, hash_api_key
from src.common.config import AppSettings
from src.gateway.app import create_app


def test_poisson_interarrivals_are_seeded_and_deterministic() -> None:
    a = generate_poisson_interarrivals(rate_per_sec=2.0, count=8, seed=42)
    b = generate_poisson_interarrivals(rate_per_sec=2.0, count=8, seed=42)
    c = generate_poisson_interarrivals(rate_per_sec=2.0, count=8, seed=99)
    assert a == b
    assert a != c
    assert len(a) == 8
    assert all(val >= 0.0 for val in a)


@pytest.mark.asyncio
async def test_gateway_429_reason_codes_distinguish_rate_limit_vs_queue_full(tmp_path: Path) -> None:
    k_chat_1 = generate_api_key(32)
    k_chat_2 = generate_api_key(32)
    k_chat_3 = generate_api_key(32)
    k_embed_1 = generate_api_key(32)
    k_embed_2 = generate_api_key(32)
    k_embed_3 = generate_api_key(32)
    k_embed_4 = generate_api_key(32)
    k_rl = generate_api_key(32)
    registry = ApiKeysRegistry(
        version=1,
        keys={
            hash_api_key(k_chat_1): "app_chat_q1",
            hash_api_key(k_chat_2): "app_chat_q2",
            hash_api_key(k_chat_3): "app_chat_q3",
            hash_api_key(k_embed_1): "app_embed_q1",
            hash_api_key(k_embed_2): "app_embed_q2",
            hash_api_key(k_embed_3): "app_embed_q3",
            hash_api_key(k_embed_4): "app_embed_q4",
            hash_api_key(k_rl): "app_rate_limit",
        },
    )
    settings = AppSettings(
        _env_file=None,
        llama_parallel_slots=1,
        gateway_max_queue=1,
        gateway_rate_limit_rpm=2,
    )

    entered = asyncio.Event()
    release = asyncio.Event()
    hold_upstream = False

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        if hold_upstream:
            entered.set()
            await release.wait()
        if str(request.url).endswith("/v1/embeddings"):
            return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2]}]})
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
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Token-bucket 429 on app_rate_limit -> error.code == "rate_limit_exceeded"
            for _ in range(2):
                ok = await client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {k_rl}"},
                    json={"messages": []},
                )
                assert ok.status_code == 200
            r_rl = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {k_rl}"},
                json={"messages": []},
            )
            assert r_rl.status_code == 429
            assert int(r_rl.headers["Retry-After"]) >= 1
            assert r_rl.json()["error"]["code"] == "rate_limit_exceeded"

            # 2. Chat queue_full 429 -> error.code == "queue_full"
            hold_upstream = True
            t1 = asyncio.create_task(
                client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {k_chat_1}"},
                    json={"messages": []},
                )
            )
            await asyncio.wait_for(entered.wait(), timeout=2.0)
            t2 = asyncio.create_task(
                client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {k_chat_2}"},
                    json={"messages": []},
                )
            )
            await asyncio.sleep(0.05)
            r_qf = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {k_chat_3}"},
                json={"messages": []},
            )
            assert r_qf.status_code == 429
            assert r_qf.json()["error"]["code"] == "queue_full"
            release.set()
            assert (await asyncio.wait_for(t1, timeout=2.0)).status_code == 200
            assert (await asyncio.wait_for(t2, timeout=2.0)).status_code == 200

            # 3. Embed queue_full 429 -> error.code == "embed_queue_full"
            # embed_gate has max_concurrent=max(2, slots)=2 and max_queue=1 -> 4th request gets 429
            entered.clear()
            release.clear()
            t_emb1 = asyncio.create_task(
                client.post(
                    "/v1/embeddings",
                    headers={"Authorization": f"Bearer {k_embed_1}"},
                    json={"input": ["halo"]},
                )
            )
            t_emb2 = asyncio.create_task(
                client.post(
                    "/v1/embeddings",
                    headers={"Authorization": f"Bearer {k_embed_2}"},
                    json={"input": ["halo"]},
                )
            )
            await asyncio.wait_for(entered.wait(), timeout=2.0)
            await asyncio.sleep(0.05)
            t_emb3 = asyncio.create_task(
                client.post(
                    "/v1/embeddings",
                    headers={"Authorization": f"Bearer {k_embed_3}"},
                    json={"input": ["halo"]},
                )
            )
            await asyncio.sleep(0.05)
            r_eqf = await client.post(
                "/v1/embeddings",
                headers={"Authorization": f"Bearer {k_embed_4}"},
                json={"input": ["halo"]},
            )
            assert r_eqf.status_code == 429
            assert r_eqf.json()["error"]["code"] == "embed_queue_full"
            release.set()
            assert (await asyncio.wait_for(t_emb1, timeout=2.0)).status_code == 200
            assert (await asyncio.wait_for(t_emb2, timeout=2.0)).status_code == 200
            assert (await asyncio.wait_for(t_emb3, timeout=2.0)).status_code == 200


@pytest.mark.asyncio
async def test_multi_key_office_and_burst_workloads_with_mock_gateway(tmp_path: Path) -> None:
    keys: dict[str, str] = {}
    reg_map: dict[str, str] = {}
    for name in ("app_dokumen", "app_hr", "app_keuangan", "app_audit", "app_ops"):
        raw = generate_api_key(32)
        keys[name] = raw
        reg_map[hash_api_key(raw)] = name

    settings = AppSettings(
        _env_file=None,
        llama_parallel_slots=2,
        gateway_max_queue=2,
        gateway_rate_limit_rpm=30,
    )

    async def fast_handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.03)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    app = create_app(
        settings=settings,
        api_keys_override=ApiKeysRegistry(version=1, keys=reg_map),
        audit_log_path=tmp_path / "gateway_audit.jsonl",
        pid_dir=tmp_path / "run",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(fast_handler)),
    )

    transport = httpx.ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            office = await run_office_arrival_workload(
                gateway_url="",
                app_keys=keys,
                total_requests=6,
                arrival_rate_per_sec=40.0,
                seed=42,
                client=client,
            )
            burst = await run_burst_saturation_workload(
                gateway_url="",
                app_keys=keys,
                burst_size=10,
                client=client,
            )
    assert office["http_5xx_count"] == 0
    assert burst["http_5xx_count"] == 0
    assert burst["missing_retry_after_on_429"] == 0
    assert burst["missing_error_code_on_429"] == 0
    assert "queue_full" in burst["rate_429_reason_counts"]

    # Summary helper handles zero missing fields cleanly
    s = _summarize_outcomes(
        name="synthetic",
        outcomes=[
            {"status_code": 200, "latency_ms": 10.0, "retry_after": None, "error_code": None},
            {"status_code": 429, "latency_ms": 2.0, "retry_after": "1", "error_code": "queue_full"},
        ],
        wall_ms=12.0,
        extra={},
    )
    assert s["http_5xx_count"] == 0
    assert s["rate_429_reason_counts"] == {"queue_full": 1}
