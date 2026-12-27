"""Configurable LLM provider abstraction over httpx with timeouts, retries, and safe fallback.

No paid API credentials are required for automated tests. When `LLM_PROVIDER=none`,
the assistant operates in explicit deterministic fallback mode (`is_llm_generated=False`)
and NEVER claims an LLM generated the response.
"""

import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class LLMProviderError(RuntimeError):
    """Raised when a configured LLM provider fails or is misconfigured."""


@dataclass(slots=True)
class LLMMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass(slots=True)
class LLMResponse:
    content: str
    provider: str
    model: str
    is_llm_generated: bool
    tokens_used: int | None = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class LLMProvider(ABC):
    """Abstract interface for pluggable LLM providers."""

    provider_name: str
    model_name: str

    @property
    def is_available(self) -> bool:
        return True

    @abstractmethod
    def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.1,
        max_tokens: int = 800,
    ) -> LLMResponse:
        """Generate a completion from structured messages."""


class NoneFallbackProvider(LLMProvider):
    """Explicit no-LLM provider used when no external provider is configured."""

    provider_name = "none"
    model_name = "deterministic-fallback"

    @property
    def is_available(self) -> bool:
        return False

    def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.1,
        max_tokens: int = 800,
    ) -> LLMResponse:
        raise LLMProviderError(
            "No LLM provider is configured (LLM_PROVIDER=none). Using deterministic fallback."
        )


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI / OpenAI-compatible Chat Completions provider via httpx."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: int = 30,
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise LLMProviderError("LLM_API_KEY is required when LLM_PROVIDER=openai.")
        self.provider_name = "openai"
        self.model_name = model
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.1,
        max_tokens: int = 800,
    ) -> LLMResponse:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model_name,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        data = _post_with_retries(
            url, headers=headers, json_payload=payload, timeout=self.timeout_seconds, retries=self.max_retries
        )
        try:
            content = str(data["choices"][0]["message"]["content"]).strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(f"Malformed OpenAI response payload: {exc}") from exc
        usage = data.get("usage") or {}
        tokens = usage.get("total_tokens")
        logger.info(
            "LLM completion succeeded",
            extra={"provider": self.provider_name, "model": self.model_name, "tokens_used": tokens},
        )
        return LLMResponse(
            content=content,
            provider=self.provider_name,
            model=self.model_name,
            is_llm_generated=True,
            tokens_used=int(tokens) if isinstance(tokens, int) else None,
            raw_metadata={"finish_reason": data["choices"][0].get("finish_reason")},
        )


class GeminiProvider(LLMProvider):
    """Google Gemini REST API provider via httpx."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-2.0-flash",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds: int = 30,
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise LLMProviderError("LLM_API_KEY is required when LLM_PROVIDER=gemini.")
        self.provider_name = "gemini"
        self.model_name = model
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.1,
        max_tokens: int = 800,
    ) -> LLMResponse:
        system_parts = [m.content for m in messages if m.role == "system"]
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in messages
            if m.role != "system"
        ]
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        url = f"{self.base_url}/models/{self.model_name}:generateContent"
        headers = {"Content-Type": "application/json", "x-goog-api-key": self._api_key}
        data = _post_with_retries(
            url, headers=headers, json_payload=payload, timeout=self.timeout_seconds, retries=self.max_retries
        )
        try:
            parts = data["candidates"][0]["content"]["parts"]
            content = "".join(p.get("text", "") for p in parts).strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(f"Malformed Gemini response payload: {exc}") from exc
        usage = data.get("usageMetadata") or {}
        tokens = usage.get("totalTokenCount")
        logger.info(
            "LLM completion succeeded",
            extra={"provider": self.provider_name, "model": self.model_name, "tokens_used": tokens},
        )
        return LLMResponse(
            content=content,
            provider=self.provider_name,
            model=self.model_name,
            is_llm_generated=True,
            tokens_used=int(tokens) if isinstance(tokens, int) else None,
        )


class OllamaProvider(LLMProvider):
    """Local Ollama Chat API provider via httpx (no API key required)."""

    def __init__(
        self,
        *,
        model: str = "llama3.2",
        base_url: str = "http://localhost:11434",
        timeout_seconds: int = 30,
        max_retries: int = 1,
    ) -> None:
        self.provider_name = "ollama"
        self.model_name = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.1,
        max_tokens: int = 800,
    ) -> LLMResponse:
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model_name,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        data = _post_with_retries(
            url, headers={"Content-Type": "application/json"}, json_payload=payload, timeout=self.timeout_seconds, retries=self.max_retries
        )
        try:
            content = str(data["message"]["content"]).strip()
        except (KeyError, TypeError) as exc:
            raise LLMProviderError(f"Malformed Ollama response payload: {exc}") from exc
        return LLMResponse(
            content=content,
            provider=self.provider_name,
            model=self.model_name,
            is_llm_generated=True,
            tokens_used=data.get("eval_count"),
        )


def _post_with_retries(
    url: str,
    *,
    headers: dict[str, str],
    json_payload: dict[str, Any],
    timeout: int,
    retries: int,
) -> dict[str, Any]:
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with httpx.Client(timeout=timeout) as client:
                res = client.post(url, headers=headers, json=json_payload)
            if res.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(0.5 * (2**attempt))
                continue
            if res.status_code >= 400:
                # Never log authorization headers or API keys
                raise LLMProviderError(f"LLM provider HTTP {res.status_code}: {res.text[:240]}")
            return res.json()
        except (httpx.TimeoutException, httpx.TransportError, json.JSONDecodeError) as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(0.5 * (2**attempt))
                continue
            raise LLMProviderError(f"LLM request failed: {exc.__class__.__name__}") from exc
    raise LLMProviderError(f"LLM request exhausted retries: {last_exc}")


def build_llm_provider(settings: Settings | None = None) -> LLMProvider:
    """Instantiate configured LLM provider safely without exposing secrets."""
    cfg = settings or get_settings()
    name = (cfg.llm_provider or "none").strip().lower()
    if name in ("", "none", "disabled"):
        return NoneFallbackProvider()
    if name == "openai":
        return OpenAICompatibleProvider(
            api_key=cfg.llm_api_key,
            model=cfg.llm_model or "gpt-4o-mini",
            base_url=cfg.llm_base_url or "https://api.openai.com/v1",
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )
    if name == "gemini":
        return GeminiProvider(
            api_key=cfg.llm_api_key,
            model=cfg.llm_model or "gemini-2.0-flash",
            base_url=cfg.llm_base_url or "https://generativelanguage.googleapis.com/v1beta",
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )
    if name == "ollama":
        return OllamaProvider(
            model=cfg.llm_model or "llama3.2",
            base_url=cfg.llm_base_url or "http://localhost:11434",
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )
    raise LLMProviderError(f"Unsupported LLM_PROVIDER: {name!r}. Expected none, openai, gemini, or ollama.")

