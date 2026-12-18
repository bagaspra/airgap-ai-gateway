"""Bearer API key authentication dependency for Gateway (:8000).

Caches `api_keys.yaml` by `(path, mtime_ns, size)` and throttles failed `401`
floods per client IP before writing audit logs (BUG-05).
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from fastapi import Header, HTTPException, Request, status

from src.common.auth import ApiKeysRegistry, load_api_keys_registry, verify_api_key
from src.gateway.audit import record_gateway_audit
from src.gateway.limiter import RateLimitExceededError, TokenBucketLimiter

_REGISTRY_CACHE_LOCK = threading.Lock()
_REGISTRY_CACHE: dict[Path, tuple[int, int, ApiKeysRegistry]] = {}


def _load_cached_registry(registry_path: Path) -> ApiKeysRegistry:
    resolved = registry_path.resolve()
    try:
        st = resolved.stat()
        key_meta = (st.st_mtime_ns, st.st_size)
    except OSError:
        return ApiKeysRegistry()

    with _REGISTRY_CACHE_LOCK:
        cached = _REGISTRY_CACHE.get(resolved)
        if cached is not None and cached[0] == key_meta[0] and cached[1] == key_meta[1]:
            return cached[2]

    loaded = load_api_keys_registry(resolved)
    with _REGISTRY_CACHE_LOCK:
        _REGISTRY_CACHE[resolved] = (key_meta[0], key_meta[1], loaded)
    return loaded


def _extract_bearer_token(authorization: str | None, x_api_key: str | None) -> str | None:
    if authorization:
        scheme, _, token = authorization.strip().partition(" ")
        if scheme.lower() == "bearer" and token.strip():
            return token.strip()
    if x_api_key and x_api_key.strip():
        return x_api_key.strip()
    return None


def authenticate_request(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> str:
    """Validate Bearer API key against cached hashed registry; throttle & audit 401 failures."""
    start = time.perf_counter()
    registry_path: Path = request.app.state.api_keys_path
    override_registry: ApiKeysRegistry | None = getattr(request.app.state, "api_keys_override", None)
    registry = (
        override_registry if override_registry is not None else _load_cached_registry(registry_path)
    )

    token = _extract_bearer_token(authorization, x_api_key)
    app_name = verify_api_key(token, registry)
    if app_name is None:
        fail_limiter: TokenBucketLimiter | None = getattr(
            request.app.state, "auth_fail_limiter", None
        )
        client_ip = request.client.host if request.client else "unknown"
        if fail_limiter is not None:
            try:
                fail_limiter.consume(f"auth_fail:{client_ip}")
            except RateLimitExceededError as exc:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many failed authentication attempts.",
                    headers={"Retry-After": str(exc.retry_after_sec)},
                ) from exc

        record_gateway_audit(
            request.app.state.audit_log_path,
            app_name="anonymous",
            endpoint=request.url.path,
            method=request.method,
            status_code=401,
            latency_ms=(time.perf_counter() - start) * 1000.0,
            error="unauthorized",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API key.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    request.state.app_name = app_name
    return app_name
