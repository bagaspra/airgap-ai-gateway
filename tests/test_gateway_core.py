"""Layer 2 unit tests for F03: Gateway Core auth, loopback allowlist, SSE pass-through, 400/502 hygiene, and privacy audit."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from src.common.auth import ApiKeysRegistry, generate_api_key, hash_api_key
from src.common.config import AppSettings
from src.gateway.app import create_app
from src.gateway.upstream import assert_loopback_url


class _FragmentedByteStream(httpx.AsyncByteStream):
    """Simulates TCP packet fragmentation across arbitrary UTF-8 and JSON boundaries."""

    def __init__(self, fragments: list[bytes]) -> None:
        self._fragments = fragments

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for frag in self._fragments:
            yield frag


def _make_fake_upstream_client() -> httpx.AsyncClient:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer internal-test-key"
        if request.url.path == "/v1/embeddings":
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "data": [{"object": "embedding", "index": 0, "embedding": [0.1, 0.2, 0.3]}],
                    "usage": {"prompt_tokens": 4, "total_tokens": 4},
                },
            )
        if request.url.path == "/v1/chat/completions":
            body = json.loads(request.content.decode("utf-8"))
            if body.get("stream"):
                # Split both multi-byte UTF-8 and the final usage/timings JSON across TCP chunks!
                fragments = [
                    b'data: {"id":"1","choices":[{"delta":{"con',
                    b'tent":"Halo"}}]}\n\ndata: {"id":"1","choices":[{"delta":{"content":" kantor"}}],',
                    b'"usage":{"prompt_tokens":5,"completion_tokens":2},"timings":{"predicted_per_second":33.4}}\n\ndata: [DONE]\n\n',
                ]
                return httpx.Response(
                    200,
                    stream=_FragmentedByteStream(fragments),
                    headers={"Content-Type": "text/event-stream"},
                )
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-test",
                    "choices": [{"message": {"role": "assistant", "content": "Siap!"}}],
                    "usage": {"prompt_tokens": 6, "completion_tokens": 2},
                    "timings": {"predicted_per_second": 42.5},
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_loopback_allowlist_blocks_external_urls() -> None:
    assert assert_loopback_url("http://127.0.0.1:8081") == "http://127.0.0.1:8081"
    assert assert_loopback_url("http://localhost:8082/") == "http://localhost:8082"

    for external in ("https://api.openai.com/v1", "http://192.168.1.50:8081", "ftp://127.0.0.1"):
        with pytest.raises(ValueError):
            assert_loopback_url(external)


def test_gateway_auth_and_public_surface_only_health_is_unauthenticated(tmp_path: Path) -> None:
    valid_key = generate_api_key(32)
    bad_attempt = "secret-wrong-attempt-xyz"
    registry = ApiKeysRegistry(version=1, keys={hash_api_key(valid_key): "app_dokumen"})
    audit_path = tmp_path / "gateway_audit.jsonl"
    settings = AppSettings(_env_file=None, llama_internal_api_key="internal-test-key")

    app = create_app(
        settings=settings,
        api_keys_override=registry,
        audit_log_path=audit_path,
        http_client=_make_fake_upstream_client(),
    )

    with TestClient(app) as client:
        # 1. Public /health succeeds without auth
        r_health = client.get("/health")
        assert r_health.status_code == 200

        # 2. CDN-backed /docs & /redoc are disabled (404), and /openapi.json requires Bearer auth (401)
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        r_openapi_unauth = client.get("/openapi.json")
        assert r_openapi_unauth.status_code == 401
        assert r_openapi_unauth.headers.get("WWW-Authenticate") == "Bearer"

        r_openapi_auth = client.get(
            "/openapi.json", headers={"Authorization": f"Bearer {valid_key}"}
        )
        assert r_openapi_auth.status_code == 200
        assert "paths" in r_openapi_auth.json()

        # 3. Missing key -> 401 + WWW-Authenticate
        r_missing = client.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "Rahasia"}]},
        )
        assert r_missing.status_code == 401
        assert r_missing.headers.get("WWW-Authenticate") == "Bearer"

        # 4. Invalid key -> 401, attempted key must NOT appear in audit log
        r_bad = client.get("/v1/models", headers={"Authorization": f"Bearer {bad_attempt}"})
        assert r_bad.status_code == 401

    audit_text = audit_path.read_text(encoding="utf-8")
    assert bad_attempt not in audit_text
    assert "Rahasia" not in audit_text
    lines = [json.loads(line) for line in audit_text.strip().splitlines()]
    unauth_lines = [row for row in lines if row["status"] == 401]
    assert len(unauth_lines) == 3
    assert all(entry["app"] == "anonymous" for entry in unauth_lines)


def test_gateway_proxies_chat_fragmented_sse_and_embeddings_without_logging_prompts(
    tmp_path: Path,
) -> None:
    valid_key = generate_api_key(32)
    registry = ApiKeysRegistry(version=1, keys={hash_api_key(valid_key): "app_hr"})
    audit_path = tmp_path / "gateway_audit.jsonl"
    settings = AppSettings(_env_file=None, llama_internal_api_key="internal-test-key")

    app = create_app(
        settings=settings,
        api_keys_override=registry,
        audit_log_path=audit_path,
        http_client=_make_fake_upstream_client(),
    )
    headers = {"Authorization": f"Bearer {valid_key}"}

    with TestClient(app) as client:
        r_models = client.get("/v1/models", headers=headers)
        assert r_models.status_code == 200
        model_ids = {m["id"] for m in r_models.json()["data"]}
        assert {"Qwen3-4B-Instruct-2507", "bge-m3"} <= model_ids

        # Non-streaming chat completion
        r_chat = client.post(
            "/v1/chat/completions",
            headers=headers,
            json={"messages": [{"role": "user", "content": "Dokumen rahasia PT Tata"}]},
        )
        assert r_chat.status_code == 200
        assert r_chat.json()["choices"][0]["message"]["content"] == "Siap!"

        # Streaming SSE pass-through with fragmented TCP chunks
        with client.stream(
            "POST",
            "/v1/chat/completions",
            headers=headers,
            json={"messages": [{"role": "user", "content": "Stream rahasia"}], "stream": True},
        ) as r_stream:
            assert r_stream.status_code == 200
            stream_body = b"".join(r_stream.iter_bytes()).decode("utf-8")
        assert '"content":"Halo"' in stream_body
        assert "data: [DONE]" in stream_body

        # Embeddings
        r_emb = client.post(
            "/v1/embeddings",
            headers=headers,
            json={"input": "Kalimat sensitif klien"},
        )
        assert r_emb.status_code == 200
        assert r_emb.json()["data"][0]["embedding"] == [0.1, 0.2, 0.3]

    audit_text = audit_path.read_text(encoding="utf-8")
    for secret_phrase in (
        "Dokumen rahasia PT Tata",
        "Stream rahasia",
        "Kalimat sensitif klien",
        "Siap!",
        valid_key,
    ):
        assert secret_phrase not in audit_text

    records = [json.loads(line) for line in audit_text.strip().splitlines()]
    assert [r["endpoint"] for r in records] == [
        "/v1/models",
        "/v1/chat/completions",
        "/v1/chat/completions",
        "/v1/embeddings",
    ]
    assert all(r["app"] == "app_hr" and r["status"] == 200 for r in records)
    assert records[1]["predicted_per_second"] == 42.5
    # Verify fragmented SSE stream STILL extracted usage, timings, and TTFT!
    assert records[2]["ttft_ms"] is not None
    assert records[2]["prompt_tokens"] == 5
    assert records[2]["completion_tokens"] == 2
    assert records[2]["predicted_per_second"] == 33.4


def test_gateway_handles_malformed_json_400_and_sanitizes_502_errors(tmp_path: Path) -> None:
    valid_key = generate_api_key(32)
    registry = ApiKeysRegistry(version=1, keys={hash_api_key(valid_key): "app_dokumen"})
    audit_path = tmp_path / "gateway_audit.jsonl"
    settings = AppSettings(_env_file=None, llama_internal_api_key="internal-test-key")

    async def failing_upstream(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused to http://127.0.0.1:8081/v1/chat/completions")

    app = create_app(
        settings=settings,
        api_keys_override=registry,
        audit_log_path=audit_path,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(failing_upstream)),
    )
    headers = {"Authorization": f"Bearer {valid_key}", "Content-Type": "application/json"}

    with TestClient(app) as client:
        # 1. Invalid JSON string -> 400 (not 500!) + audited
        r_bad_json = client.post("/v1/chat/completions", headers=headers, content=b"{bukan-json")
        assert r_bad_json.status_code == 400

        # 2. JSON array instead of JSON object -> 400 (not TypeError 500!) + audited
        r_array = client.post("/v1/embeddings", headers=headers, content=b"[1, 2, 3]")
        assert r_array.status_code == 400

        # 3. Invalid max_tokens -> 400 + audited
        r_bad_max = client.post(
            "/v1/chat/completions",
            headers=headers,
            json={"messages": [], "max_tokens": -5},
        )
        assert r_bad_max.status_code == 400

        # 4. Upstream connection failure -> 502 without leaking internal 8081 port in response body
        r_502 = client.post("/v1/chat/completions", headers=headers, json={"messages": []})
        assert r_502.status_code == 502
        assert "8081" not in r_502.text

    records = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
    assert [r["status"] for r in records] == [400, 400, 400, 502]
