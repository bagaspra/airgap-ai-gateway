"""FastAPI Private AI Server Gateway (:8000).

Provides OpenAI-compatible `/v1/chat/completions` (JSON + SSE pass-through),
`/v1/embeddings`, `/v1/models`, `/v1/telemetry`, and `/metrics` backed exclusively
by loopback `llama-server` instances (`:8081` chat, `:8082` embeddings), with
SHA-256 Bearer authentication, bounded queue (`429`), per-key token-bucket rate
limiting (`429`), and prompt-free JSONL audit logging.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from src.common.auth import ApiKeysRegistry
from src.common.config import AppSettings, get_project_root, load_app_settings
from src.gateway.audit import record_gateway_audit
from src.gateway.auth import authenticate_request
from src.gateway.limiter import (
    BoundedQueueGate,
    QueueFullError,
    RateLimitExceededError,
    TokenBucketLimiter,
)
from src.gateway.telemetry import collect_gateway_telemetry
from src.gateway.upstream import UpstreamTargets, build_upstream_client


def _extract_usage(
    payload: dict[str, Any],
) -> tuple[int | None, int | None, float | None, float | None]:
    usage = payload.get("usage") or {}
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    timings = payload.get("timings") or {}
    predicted_per_second = timings.get("predicted_per_second")
    prompt_per_second = timings.get("prompt_per_second")
    return prompt_tokens, completion_tokens, predicted_per_second, prompt_per_second


def create_app(
    *,
    settings: AppSettings | None = None,
    api_keys_path: Path | None = None,
    audit_log_path: Path | None = None,
    pid_dir: Path | None = None,
    api_keys_override: ApiKeysRegistry | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> FastAPI:
    """Construct the Gateway FastAPI application with injectable test dependencies."""
    cfg = settings or load_app_settings()
    root = get_project_root()
    targets = UpstreamTargets.from_settings(cfg)
    resolved_keys_path = api_keys_path or (root / "config" / "api_keys.yaml")
    resolved_audit_path = audit_log_path or (root / "logs" / "gateway_audit.jsonl")
    resolved_pid_dir = pid_dir or (root / "var" / "run")

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        owns_client = http_client is None
        client = http_client or build_upstream_client(cfg.gateway_upstream_timeout_sec)
        app_instance.state.http_client = client
        try:
            yield
        finally:
            if owns_client:
                await client.aclose()

    app = FastAPI(
        title="Tata Private AI Server Gateway",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.targets = targets
    app.state.api_keys_path = resolved_keys_path
    app.state.audit_log_path = resolved_audit_path
    app.state.pid_dir = resolved_pid_dir
    app.state.api_keys_override = api_keys_override
    app.state.queue_gate = BoundedQueueGate(
        max_concurrent=cfg.llama_parallel_slots,
        max_queue=cfg.gateway_max_queue,
    )
    app.state.rate_limiter = TokenBucketLimiter(requests_per_minute=cfg.gateway_rate_limit_rpm)

    @app.middleware("http")
    async def audit_unauthorized_requests(request: Request, call_next: Any) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        if response.status_code == 401 and request.url.path != "/health":
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            record_gateway_audit(
                app.state.audit_log_path,
                app_name="anonymous",
                endpoint=request.url.path,
                method=request.method,
                status_code=401,
                latency_ms=elapsed_ms,
                error="unauthorized",
            )
        return response

    def _enforce_rate_limit(app_name: str, endpoint: str, method: str, start: float) -> Response | None:
        limiter: TokenBucketLimiter = app.state.rate_limiter
        try:
            limiter.consume(app_name)
            return None
        except RateLimitExceededError as exc:
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint=endpoint,
                method=method,
                status_code=429,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error="rate_limit_exceeded",
            )
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(exc.retry_after_sec)},
                content={"error": {"message": "Rate limit exceeded for application key."}},
            )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "private-ai-gateway"}

    @app.get("/v1/models")
    async def list_models(app_name: str = Depends(authenticate_request)) -> dict[str, Any]:
        start = time.perf_counter()
        payload = {
            "object": "list",
            "data": [
                {
                    "id": "Qwen3-4B-Instruct-2507",
                    "object": "model",
                    "owned_by": "local-llama-cpp",
                    "license": "Apache-2.0",
                },
                {
                    "id": "bge-m3",
                    "object": "model",
                    "owned_by": "local-llama-cpp",
                    "license": "MIT",
                },
            ],
        }
        record_gateway_audit(
            app.state.audit_log_path,
            app_name=app_name,
            endpoint="/v1/models",
            method="GET",
            status_code=200,
            latency_ms=(time.perf_counter() - start) * 1000.0,
        )
        return payload

    @app.get("/v1/telemetry")
    async def get_telemetry(app_name: str = Depends(authenticate_request)) -> dict[str, Any]:
        start = time.perf_counter()
        gate: BoundedQueueGate = app.state.queue_gate
        payload = collect_gateway_telemetry(
            settings=cfg,
            pid_dir=app.state.pid_dir,
            audit_log_path=app.state.audit_log_path,
            in_flight=gate.in_flight,
            queued=gate.queued,
        )
        record_gateway_audit(
            app.state.audit_log_path,
            app_name=app_name,
            endpoint="/v1/telemetry",
            method="GET",
            status_code=200,
            latency_ms=(time.perf_counter() - start) * 1000.0,
        )
        return payload

    @app.get("/metrics")
    async def get_metrics(
        request: Request,
        app_name: str = Depends(authenticate_request),
    ) -> Response:
        start = time.perf_counter()
        client: httpx.AsyncClient = request.app.state.http_client
        headers = {"Authorization": f"Bearer {targets.internal_api_key}"}
        try:
            upstream_resp = await client.get(f"{targets.chat_base_url}/metrics", headers=headers)
        except httpx.HTTPError as exc:
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint="/metrics",
                method="GET",
                status_code=502,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error=type(exc).__name__,
            )
            return JSONResponse(
                status_code=502,
                content={"error": {"message": f"Metrics upstream error: {exc}"}},
            )
        record_gateway_audit(
            app.state.audit_log_path,
            app_name=app_name,
            endpoint="/metrics",
            method="GET",
            status_code=upstream_resp.status_code,
            latency_ms=(time.perf_counter() - start) * 1000.0,
        )
        return Response(
            content=upstream_resp.content,
            status_code=upstream_resp.status_code,
            media_type=upstream_resp.headers.get("content-type", "text/plain"),
        )

    @app.post("/v1/embeddings")
    async def create_embeddings(
        request: Request,
        app_name: str = Depends(authenticate_request),
    ) -> Response:
        start = time.perf_counter()
        if rate_resp := _enforce_rate_limit(app_name, "/v1/embeddings", "POST", start):
            return rate_resp

        body = await request.json()
        client: httpx.AsyncClient = request.app.state.http_client
        headers = {
            "Authorization": f"Bearer {targets.internal_api_key}",
            "Content-Type": "application/json",
        }
        try:
            upstream_resp = await client.post(
                f"{targets.embed_base_url}/v1/embeddings",
                json=body,
                headers=headers,
            )
        except httpx.HTTPError as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint="/v1/embeddings",
                method="POST",
                status_code=502,
                latency_ms=elapsed_ms,
                error=type(exc).__name__,
            )
            return JSONResponse(
                status_code=502,
                content={"error": {"message": f"Embedding upstream error: {exc}"}},
            )

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        prompt_tokens = None
        if upstream_resp.status_code == 200:
            try:
                prompt_tokens, _, _, _ = _extract_usage(upstream_resp.json())
            except ValueError:
                pass
        record_gateway_audit(
            app.state.audit_log_path,
            app_name=app_name,
            endpoint="/v1/embeddings",
            method="POST",
            status_code=upstream_resp.status_code,
            latency_ms=elapsed_ms,
            prompt_tokens=prompt_tokens,
        )
        return Response(
            content=upstream_resp.content,
            status_code=upstream_resp.status_code,
            media_type="application/json",
        )

    @app.post("/v1/chat/completions")
    async def create_chat_completions(
        request: Request,
        app_name: str = Depends(authenticate_request),
    ) -> Response:
        start = time.perf_counter()
        if rate_resp := _enforce_rate_limit(app_name, "/v1/chat/completions", "POST", start):
            return rate_resp

        body = await request.json()
        if "max_tokens" not in body or body["max_tokens"] is None:
            body["max_tokens"] = cfg.gateway_default_max_tokens
        is_stream = bool(body.get("stream", False))

        client: httpx.AsyncClient = request.app.state.http_client
        headers = {
            "Authorization": f"Bearer {targets.internal_api_key}",
            "Content-Type": "application/json",
        }
        upstream_url = f"{targets.chat_base_url}/v1/chat/completions"
        gate: BoundedQueueGate = app.state.queue_gate

        if not is_stream:
            try:
                async with gate.acquire():
                    upstream_resp = await client.post(upstream_url, json=body, headers=headers)
            except QueueFullError:
                record_gateway_audit(
                    app.state.audit_log_path,
                    app_name=app_name,
                    endpoint="/v1/chat/completions",
                    method="POST",
                    status_code=429,
                    latency_ms=(time.perf_counter() - start) * 1000.0,
                    error="queue_full",
                )
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": "1"},
                    content={"error": {"message": "Gateway inference queue is full."}},
                )
            except httpx.HTTPError as exc:
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                record_gateway_audit(
                    app.state.audit_log_path,
                    app_name=app_name,
                    endpoint="/v1/chat/completions",
                    method="POST",
                    status_code=502,
                    latency_ms=elapsed_ms,
                    error=type(exc).__name__,
                )
                return JSONResponse(
                    status_code=502,
                    content={"error": {"message": f"Chat upstream error: {exc}"}},
                )

            elapsed_ms = (time.perf_counter() - start) * 1000.0
            prompt_tokens = completion_tokens = None
            pred_tps = prompt_tps = None
            if upstream_resp.status_code == 200:
                try:
                    prompt_tokens, completion_tokens, pred_tps, prompt_tps = _extract_usage(
                        upstream_resp.json()
                    )
                except ValueError:
                    pass

            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint="/v1/chat/completions",
                method="POST",
                status_code=upstream_resp.status_code,
                latency_ms=elapsed_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                predicted_per_second=pred_tps,
                prompt_per_second=prompt_tps,
            )
            return Response(
                content=upstream_resp.content,
                status_code=upstream_resp.status_code,
                media_type="application/json",
            )

        # Streaming SSE pass-through holding the bounded queue slot until stream finishes
        gate_ctx = gate.acquire()
        try:
            await gate_ctx.__aenter__()
        except QueueFullError:
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint="/v1/chat/completions",
                method="POST",
                status_code=429,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error="queue_full",
            )
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": "1"},
                content={"error": {"message": "Gateway inference queue is full."}},
            )

        stream_ctx = client.stream("POST", upstream_url, json=body, headers=headers)
        try:
            upstream_resp = await stream_ctx.__aenter__()
        except httpx.HTTPError as exc:
            await gate_ctx.__aexit__(None, None, None)
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint="/v1/chat/completions",
                method="POST",
                status_code=502,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error=type(exc).__name__,
            )
            return JSONResponse(
                status_code=502,
                content={"error": {"message": f"Chat stream upstream error: {exc}"}},
            )

        if upstream_resp.status_code != 200:
            err_body = await upstream_resp.aread()
            status_code = upstream_resp.status_code
            await stream_ctx.__aexit__(None, None, None)
            await gate_ctx.__aexit__(None, None, None)
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint="/v1/chat/completions",
                method="POST",
                status_code=status_code,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error="upstream_error",
            )
            return Response(
                content=err_body,
                status_code=status_code,
                media_type="application/json",
            )

        async def _sse_generator() -> AsyncIterator[bytes]:
            prompt_tokens: int | None = None
            completion_tokens: int | None = None
            pred_tps: float | None = None
            prompt_tps: float | None = None
            ttft_ms: float | None = None
            try:
                async for chunk in upstream_resp.aiter_bytes():
                    if chunk:
                        for raw_line in chunk.decode("utf-8", errors="ignore").splitlines():
                            if raw_line.startswith("data: ") and raw_line != "data: [DONE]":
                                try:
                                    parsed = json.loads(raw_line[6:])
                                    choices = parsed.get("choices") or []
                                    if ttft_ms is None and choices:
                                        delta = choices[0].get("delta") or {}
                                        if delta.get("content") or delta.get("reasoning_content"):
                                            ttft_ms = (time.perf_counter() - start) * 1000.0
                                    p_tok, c_tok, tps, ptps = _extract_usage(parsed)
                                    if p_tok is not None:
                                        prompt_tokens = p_tok
                                    if c_tok is not None:
                                        completion_tokens = c_tok
                                    if tps is not None:
                                        pred_tps = tps
                                    if ptps is not None:
                                        prompt_tps = ptps
                                except ValueError:
                                    pass
                        if ttft_ms is None and b"data: " in chunk and b"[DONE]" not in chunk:
                            ttft_ms = (time.perf_counter() - start) * 1000.0
                        yield chunk
            finally:
                await stream_ctx.__aexit__(None, None, None)
                await gate_ctx.__aexit__(None, None, None)
                record_gateway_audit(
                    app.state.audit_log_path,
                    app_name=app_name,
                    endpoint="/v1/chat/completions",
                    method="POST",
                    status_code=200,
                    latency_ms=(time.perf_counter() - start) * 1000.0,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    ttft_ms=ttft_ms,
                    predicted_per_second=pred_tps,
                    prompt_per_second=prompt_tps,
                )

        return StreamingResponse(_sse_generator(), media_type="text/event-stream")

    return app


app = create_app()
