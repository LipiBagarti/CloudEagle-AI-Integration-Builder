"""LLM provider abstraction supporting OpenAI, Anthropic, Gemini, and Deterministic Demo fallback."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

import httpx

from app.core.config import Settings, get_settings


class LLMProvider(ABC):
    """Abstract base class for configurable AI model providers."""

    provider_id: str
    display_label: str
    is_live_ai: bool

    @abstractmethod
    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        """Send prompts to the model and return raw JSON text."""


class DeterministicDemoProvider(LLMProvider):
    """Offline deterministic generator used when no live LLM API key is configured."""

    def __init__(self, reason: str = "No Live AI API Connected") -> None:
        self.provider_id = "deterministic_demo"
        self.display_label = f"Demo Mode — No Live AI API Connected · Deterministic Demo Generator ({reason})"
        self.is_live_ai = False

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        raise RuntimeError(
            "DeterministicDemoProvider does not perform remote LLM completions."
        )


class OpenAIProvider(LLMProvider):
    """OpenAI Chat Completions provider using JSON response format."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "",
        timeout_seconds: float = 15.0,
    ) -> None:
        self.provider_id = "openai"
        self.model = model
        self.display_label = f"OpenAI ({model})"
        self.is_live_ai = True
        self._api_key = api_key
        self._base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self._timeout = timeout_seconds

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(
                f"{self._base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]


class AnthropicProvider(LLMProvider):
    """Anthropic Messages API provider."""

    def __init__(
        self,
        api_key: str,
        model: str = "claude-3-5-sonnet-latest",
        base_url: str = "",
        timeout_seconds: float = 15.0,
    ) -> None:
        self.provider_id = "anthropic"
        self.model = model
        self.display_label = f"Anthropic ({model})"
        self.is_live_ai = True
        self._api_key = api_key
        self._base_url = (base_url or "https://api.anthropic.com/v1").rstrip("/")
        self._timeout = timeout_seconds

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(
                f"{self._base_url}/messages",
                headers={
                    "x-api-key": self._api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": self.model,
                    "max_tokens": 4096,
                    "temperature": 0.1,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data["content"][0]["text"]


class GeminiProvider(LLMProvider):
    """Google Gemini generateContent API provider."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        base_url: str = "",
        timeout_seconds: float = 15.0,
    ) -> None:
        self.provider_id = "gemini"
        self.model = model
        self.display_label = f"Google Gemini ({model})"
        self.is_live_ai = True
        self._api_key = api_key
        self._base_url = (base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        self._timeout = timeout_seconds

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(
                f"{self._base_url}/models/{self.model}:generateContent",
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": self._api_key,
                },
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"parts": [{"text": user_prompt}]}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "temperature": 0.1,
                    },
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"]


def resolve_llm_provider(
    settings: Optional[Settings] = None,
    preferred_model: Optional[str] = None,
) -> LLMProvider:
    """Select an LLM provider from configuration, or return DeterministicDemoProvider if unconfigured."""
    cfg = settings or get_settings()
    pref = (cfg.ai_provider or "auto").lower()

    if pref in ("heuristic", "demo", "deterministic"):
        return DeterministicDemoProvider(reason="Configured Demo Mode")

    if pref == "openai":
        if cfg._openai_api_key:
            model = preferred_model if preferred_model and preferred_model.startswith("gpt-") else "gpt-4o-mini"
            return OpenAIProvider(
                api_key=cfg._openai_api_key,
                model=model,
                base_url=cfg.llm_base_url,
                timeout_seconds=cfg.llm_timeout_seconds,
            )
        return DeterministicDemoProvider(reason="No OPENAI_API_KEY configured")

    if pref == "anthropic":
        if cfg._anthropic_api_key:
            return AnthropicProvider(
                api_key=cfg._anthropic_api_key,
                base_url=cfg.llm_base_url,
                timeout_seconds=cfg.llm_timeout_seconds,
            )
        return DeterministicDemoProvider(reason="No ANTHROPIC_API_KEY configured")

    if pref == "gemini":
        if cfg._gemini_api_key:
            return GeminiProvider(
                api_key=cfg._gemini_api_key,
                base_url=cfg.llm_base_url,
                timeout_seconds=cfg.llm_timeout_seconds,
            )
        return DeterministicDemoProvider(reason="No GEMINI_API_KEY configured")

    # Auto selection based on preferred model first, then available keys
    model_hint = (preferred_model or cfg.ai_default_model or "").lower()
    if "gpt" in model_hint and cfg._openai_api_key:
        return OpenAIProvider(
            api_key=cfg._openai_api_key,
            model=preferred_model or "gpt-4o",
            base_url=cfg.llm_base_url,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    if "claude" in model_hint and cfg._anthropic_api_key:
        return AnthropicProvider(
            api_key=cfg._anthropic_api_key,
            base_url=cfg.llm_base_url,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    if "gemini" in model_hint and cfg._gemini_api_key:
        return GeminiProvider(
            api_key=cfg._gemini_api_key,
            base_url=cfg.llm_base_url,
            timeout_seconds=cfg.llm_timeout_seconds,
        )

    if cfg._anthropic_api_key:
        return AnthropicProvider(
            api_key=cfg._anthropic_api_key,
            base_url=cfg.llm_base_url,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    if cfg._openai_api_key:
        return OpenAIProvider(
            api_key=cfg._openai_api_key,
            base_url=cfg.llm_base_url,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    if cfg._gemini_api_key:
        return GeminiProvider(
            api_key=cfg._gemini_api_key,
            base_url=cfg.llm_base_url,
            timeout_seconds=cfg.llm_timeout_seconds,
        )

    return DeterministicDemoProvider(reason="No API Key Available")
