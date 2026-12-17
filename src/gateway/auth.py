"""Bearer API key authentication dependency for Gateway (:8000)."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi import Header, HTTPException, Request, status

from src.common.auth import ApiKeysRegistry, load_api_keys_registry, verify_api_key
from src.gateway.audit import record_gateway_audit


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
    """Validate Bearer API key against hashed registry; audit & raise 401 on failure."""
    start = time.perf_counter()
    registry_path: Path = request.app.state.api_keys_path
    cached_registry: ApiKeysRegistry | None = getattr(request.app.state, "api_keys_override", None)
    registry = (
        cached_registry if cached_registry is not None else load_api_keys_registry(registry_path)
    )

    token = _extract_bearer_token(authorization, x_api_key)
    app_name = verify_api_key(token, registry)
    if app_name is None:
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
