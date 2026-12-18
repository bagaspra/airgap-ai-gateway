"""FastAPI Private AI Server Gateway (:8000).

Provides OpenAI-compatible `/v1/chat/completions` (JSON + SSE pass-through),
`/v1/embeddings`, `/v1/models`, `/v1/telemetry`, and `/metrics` backed exclusively
by loopback `llama-server` instances (`:8081` chat, `:8082` embeddings), with
SHA-256 Bearer authentication, bounded queue (`429`), per-key token-bucket rate
limiting (`429`), and prompt-free JSONL audit logging.

Security surface invariant: `GET /health` is the ONLY unauthenticated public route.
Default CDN-backed Swagger/Redoc endpoints are disabled (`0% external CDN`).
"""

from __future__ import annotations

import codecs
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

_ALLOWED_CHAT_FIELDS = frozenset(
    {
        "model",
        "messages",
        "temperature",
        "top_p",
        "max_tokens",
        "stream",
        "stop",
        "presence_penalty",
        "frequency_penalty",
        "seed",
        "response_format",
        "n",
    }
)
_ALLOWED_EMBED_FIELDS = frozenset({"model", "input", "encoding_format"})


def _extract_usage(
    payload: dict[str, Any],
) -> tuple[int | None, int | None, float | None, float | None]:
    usage = payload.get("usage") or {}
    prompt_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
    completion_tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None
    timings = payload.get("timings") or {}
    predicted_per_second = timings.get("predicted_per_second") if isinstance(timings, dict) else None
    prompt_per_second = timings.get("prompt_per_second") if isinstance(timings, dict) else None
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
    if api_keys_path is not None:
        resolved_keys_path = api_keys_path
    elif cfg.gateway_api_keys_path.strip():
        resolved_keys_path = Path(cfg.gateway_api_keys_path.strip())
    else:
        resolved_keys_path = root / "config" / "api_keys.yaml"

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
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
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
    app.state.embed_gate = BoundedQueueGate(
        max_concurrent=max(2, cfg.llama_parallel_slots),
        max_queue=cfg.gateway_max_queue,
    )
    app.state.rate_limiter = TokenBucketLimiter(requests_per_minute=cfg.gateway_rate_limit_rpm)
    app.state.read_rate_limiter = TokenBucketLimiter(
        requests_per_minute=max(60, cfg.gateway_rate_limit_rpm * 4)
    )
    app.state.auth_fail_limiter = TokenBucketLimiter(
        requests_per_minute=cfg.gateway_auth_fail_rpm
    )
    allowed_telemetry_apps = {
        item.strip() for item in cfg.gateway_telemetry_apps.split(",") if item.strip()
    }

    def _enforce_scope(
        app_name: str, endpoint: str, method: str, start: float
    ) -> Response | None:
        if app_name in allowed_telemetry_apps:
            return None
        record_gateway_audit(
            app.state.audit_log_path,
            app_name=app_name,
            endpoint=endpoint,
            method=method,
            status_code=403,
            latency_ms=(time.perf_counter() - start) * 1000.0,
            error="forbidden_scope",
        )
        return JSONResponse(
            status_code=403,
            content={"error": {"message": "API key does not have telemetry/admin scope."}},
        )

    def _enforce_rate_limit(
        app_name: str,
        endpoint: str,
        method: str,
        start: float,
        *,
        limiter: TokenBucketLimiter | None = None,
    ) -> Response | None:
        active_limiter: TokenBucketLimiter = limiter or app.state.rate_limiter
        try:
            active_limiter.consume(app_name)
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
                content={
                    "error": {
                        "code": "rate_limit_exceeded",
                        "message": "Rate limit exceeded for application key.",
                    }
                },
            )

    async def _read_json_object(
        request: Request,
        *,
        app_name: str,
        endpoint: str,
        start: float,
    ) -> tuple[dict[str, Any] | None, JSONResponse | None]:
        try:
            parsed = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint=endpoint,
                method=request.method,
                status_code=400,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error="invalid_json",
            )
            return None, JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "message": "Request body must be valid JSON.",
                        "type": "invalid_request_error",
                    }
                },
            )
        if not isinstance(parsed, dict):
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint=endpoint,
                method=request.method,
                status_code=400,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error="json_not_object",
            )
            return None, JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "message": "Request body must be a JSON object.",
                        "type": "invalid_request_error",
                    }
                },
            )
        return parsed, None

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "private-ai-gateway"}

    @app.get("/openapi.json", include_in_schema=False)
    async def get_openapi_schema(app_name: str = Depends(authenticate_request)) -> Response:
        start = time.perf_counter()
        if scope_resp := _enforce_scope(app_name, "/openapi.json", "GET", start):
            return scope_resp
        if rate_resp := _enforce_rate_limit(
            app_name, "/openapi.json", "GET", start, limiter=app.state.read_rate_limiter
        ):
            return rate_resp
        schema = app.openapi()
        record_gateway_audit(
            app.state.audit_log_path,
            app_name=app_name,
            endpoint="/openapi.json",
            method="GET",
            status_code=200,
            latency_ms=(time.perf_counter() - start) * 1000.0,
        )
        return JSONResponse(content=schema)

    @app.get("/v1/models")
    async def list_models(app_name: str = Depends(authenticate_request)) -> Response:
        start = time.perf_counter()
        if rate_resp := _enforce_rate_limit(
            app_name, "/v1/models", "GET", start, limiter=app.state.read_rate_limiter
        ):
            return rate_resp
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
        return JSONResponse(content=payload)

    @app.get("/v1/telemetry")
    async def get_telemetry(app_name: str = Depends(authenticate_request)) -> Response:
        start = time.perf_counter()
        if scope_resp := _enforce_scope(app_name, "/v1/telemetry", "GET", start):
            return scope_resp
        if rate_resp := _enforce_rate_limit(
            app_name, "/v1/telemetry", "GET", start, limiter=app.state.read_rate_limiter
        ):
            return rate_resp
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
        return JSONResponse(content=payload)

    @app.get("/metrics")
    async def get_metrics(
        request: Request,
        app_name: str = Depends(authenticate_request),
    ) -> Response:
        start = time.perf_counter()
        if scope_resp := _enforce_scope(app_name, "/metrics", "GET", start):
            return scope_resp
        if rate_resp := _enforce_rate_limit(
            app_name, "/metrics", "GET", start, limiter=app.state.read_rate_limiter
        ):
            return rate_resp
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
                content={"error": {"message": "Upstream local metrics endpoint unavailable."}},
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

        body, err_resp = await _read_json_object(
            request, app_name=app_name, endpoint="/v1/embeddings", start=start
        )
        if err_resp is not None or body is None:
            return err_resp  # type: ignore[return-value]

        safe_embed_body = {k: v for k, v in body.items() if k in _ALLOWED_EMBED_FIELDS}
        client: httpx.AsyncClient = request.app.state.http_client
        headers = {
            "Authorization": f"Bearer {targets.internal_api_key}",
            "Content-Type": "application/json",
        }
        embed_gate: BoundedQueueGate = app.state.embed_gate
        try:
            async with embed_gate.acquire():
                upstream_resp = await client.post(
                    f"{targets.embed_base_url}/v1/embeddings",
                    json=safe_embed_body,
                    headers=headers,
                )
        except QueueFullError:
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint="/v1/embeddings",
                method="POST",
                status_code=429,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error="embed_queue_full",
            )
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": "1"},
                content={
                    "error": {
                        "code": "embed_queue_full",
                        "message": "Gateway embedding queue is full.",
                    }
                },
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
                content={"error": {"message": "Upstream local embedding service unavailable."}},
            )

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        prompt_tokens = None
        if upstream_resp.status_code == 200:
            try:
                parsed_resp = upstream_resp.json()
                if isinstance(parsed_resp, dict):
                    prompt_tokens, _, _, _ = _extract_usage(parsed_resp)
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

        body, err_resp = await _read_json_object(
            request, app_name=app_name, endpoint="/v1/chat/completions", start=start
        )
        if err_resp is not None or body is None:
            return err_resp  # type: ignore[return-value]

        raw_max_tokens = body.get("max_tokens")
        max_allowed_tokens = cfg.llama_ctx_size
        if raw_max_tokens is None:
            body["max_tokens"] = cfg.gateway_default_max_tokens
        elif (
            isinstance(raw_max_tokens, bool)
            or not isinstance(raw_max_tokens, int)
            or raw_max_tokens < 1
            or raw_max_tokens > max_allowed_tokens
        ):
            record_gateway_audit(
                app.state.audit_log_path,
                app_name=app_name,
                endpoint="/v1/chat/completions",
                method="POST",
                status_code=400,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                error="invalid_max_tokens",
            )
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "message": f"'max_tokens' must be an integer between 1 and {max_allowed_tokens}.",
                        "type": "invalid_request_error",
                    }
                },
            )

        body = {k: v for k, v in body.items() if k in _ALLOWED_CHAT_FIELDS}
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
                    content={
                        "error": {
                            "code": "queue_full",
                            "message": "Gateway inference queue is full.",
                        }
                    },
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
                    content={"error": {"message": "Upstream local chat inference service unavailable."}},
                )

            elapsed_ms = (time.perf_counter() - start) * 1000.0
            prompt_tokens = completion_tokens = None
            pred_tps = prompt_tps = None
            if upstream_resp.status_code == 200:
                try:
                    parsed_resp = upstream_resp.json()
                    if isinstance(parsed_resp, dict):
                        prompt_tokens, completion_tokens, pred_tps, prompt_tps = _extract_usage(
                            parsed_resp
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
                content={
                    "error": {
                        "code": "queue_full",
                        "message": "Gateway inference queue is full.",
                    }
                },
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
                content={"error": {"message": "Upstream local chat inference service unavailable."}},
            )

        if upstream_resp.status_code != 200:
            status_code = upstream_resp.status_code
            err_body = b""
            try:
                err_body = await upstream_resp.aread()
            except httpx.HTTPError:
                err_body = b'{"error":{"message":"Upstream stream error."}}'
            finally:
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
            decoder = codecs.getincrementaldecoder("utf-8")(errors="ignore")
            sse_line_buf = ""

            def _inspect_sse_line(raw_line: str) -> None:
                nonlocal prompt_tokens, completion_tokens, pred_tps, prompt_tps, ttft_ms
                line = raw_line.rstrip("\r")
                if not line.startswith("data: ") or line == "data: [DONE]":
                    return
                try:
                    parsed = json.loads(line[6:])
                except ValueError:
                    return
                if not isinstance(parsed, dict):
                    return
                choices = parsed.get("choices") or []
                if ttft_ms is None and isinstance(choices, list) and choices:
                    first_choice = choices[0] if isinstance(choices[0], dict) else {}
                    delta = first_choice.get("delta") or {}
                    if isinstance(delta, dict) and (
                        delta.get("content") or delta.get("reasoning_content")
                    ):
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

            try:
                async for chunk in upstream_resp.aiter_bytes():
                    if chunk:
                        sse_line_buf += decoder.decode(chunk, final=False)
                        while "\n" in sse_line_buf:
                            complete_line, sse_line_buf = sse_line_buf.split("\n", 1)
                            _inspect_sse_line(complete_line)
                        yield chunk
                sse_line_buf += decoder.decode(b"", final=True)
                if sse_line_buf.strip():
                    _inspect_sse_line(sse_line_buf)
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
