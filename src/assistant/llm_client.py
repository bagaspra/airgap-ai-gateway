"""Gateway HTTP chat client requesting grammar-constrained JSON output (F08).

Architectural invariant (ARCH-002):
- Connects ONLY to Gateway `:8000` (`/v1/chat/completions`) over HTTP with
  `app_dokumen`'s Bearer API key and `trust_env=False`.
- Never imports `src.gateway` or connects directly to `llama-server` ports.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

ANSWER_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tahu": {"type": "boolean"},
        "jawaban": {"type": "string"},
        "sumber": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["tahu", "jawaban", "sumber"],
    "additionalProperties": False,
}

STRUCTURED_RESPONSE_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "grounded_document_answer",
        "strict": True,
        "schema": ANSWER_JSON_SCHEMA,
    },
}


@dataclass(frozen=True)
class ChatCompletionResult:
    """Raw structured response returned by `/v1/chat/completions`."""

    raw_content: str
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: float


class ChatClient(Protocol):
    """Protocol for structured JSON chat completion providers."""

    def complete_structured(self, messages: list[dict[str, str]]) -> ChatCompletionResult:
        """Execute a structured chat completion request with `STRUCTURED_RESPONSE_FORMAT`."""


class GatewayChatClient:
    """HTTP client calling Gateway `:8000/v1/chat/completions` with `response_format` JSON schema."""

    def __init__(
        self,
        gateway_base_url: str,
        api_key: str,
        *,
        model: str = "Qwen3-4B-Instruct-2507",
        temperature: float = 0.0,
        max_tokens: int = 512,
        timeout_sec: float = 120.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("GatewayChatClient requires a non-empty app_dokumen API key.")
        self.base_url = gateway_base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout_sec = timeout_sec
        self._external_client = http_client
        self.call_count = 0

    def build_request_payload(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        """Build the exact JSON body sent to Gateway `/v1/chat/completions`."""
        return {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
            "response_format": STRUCTURED_RESPONSE_FORMAT,
        }

    def complete_structured(self, messages: list[dict[str, str]]) -> ChatCompletionResult:
        if not messages:
            raise ValueError("messages must not be empty.")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = self.build_request_payload(messages)
        owns_client = self._external_client is None
        client = self._external_client or httpx.Client(
            timeout=self.timeout_sec,
            trust_env=False,
        )

        start = time.perf_counter()
        try:
            resp = client.post(
                f"{self.base_url}/v1/chat/completions",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            self.call_count += 1
        finally:
            if owns_client:
                client.close()

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        choices = data.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise RuntimeError("Gateway chat response contained no choices.")
        message = choices[0].get("message") or {}
        raw_content = str(message.get("content") or "")

        usage = data.get("usage") or {}
        prompt_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
        completion_tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None

        return ChatCompletionResult(
            raw_content=raw_content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=round(elapsed_ms, 2),
        )
