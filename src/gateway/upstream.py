"""Hardcoded loopback-only upstream target validation for Gateway (:8000)."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from src.common.config import AppSettings

ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def assert_loopback_url(url: str) -> str:
    """Reject any upstream URL that does not target loopback (127.0.0.1 / localhost / ::1)."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported upstream scheme {parsed.scheme!r} in {url!r}.")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_LOOPBACK_HOSTS:
        raise ValueError(
            f"Refusing non-loopback upstream host {host!r} in {url!r}. "
            "Private AI Gateway only connects to local loopback inference servers."
        )
    return url.rstrip("/")


@dataclass(frozen=True)
class UpstreamTargets:
    """Validated loopback base URLs for chat (:8081) and embedding (:8082) llama-servers."""

    chat_base_url: str
    embed_base_url: str
    internal_api_key: str

    @classmethod
    def from_settings(cls, settings: AppSettings) -> UpstreamTargets:
        chat_url = assert_loopback_url(
            f"http://{settings.llama_chat_host}:{settings.llama_chat_port}"
        )
        embed_url = assert_loopback_url(
            f"http://{settings.llama_embed_host}:{settings.llama_embed_port}"
        )
        return cls(
            chat_base_url=chat_url,
            embed_base_url=embed_url,
            internal_api_key=settings.llama_internal_api_key,
        )


def build_upstream_client(timeout_sec: float = 120.0) -> httpx.AsyncClient:
    """Create an `httpx.AsyncClient` with `trust_env=False` to bypass external proxies."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_sec, connect=5.0),
        trust_env=False,
        follow_redirects=False,
    )
