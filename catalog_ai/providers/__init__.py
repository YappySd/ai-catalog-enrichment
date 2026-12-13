"""Вибір провайдера за конфігом."""

from __future__ import annotations

from ..config import Config
from .base import Completion, Provider, ProviderError
from .gemini import Gemini
from .mock import MockProvider
from .openai_compat import OpenAICompatible

__all__ = ["Completion", "Provider", "ProviderError", "make_provider"]


def make_provider(cfg: Config) -> Provider:
    ai = cfg.ai
    name = ai.provider.lower()
    if name == "mock":
        return MockProvider(error_rate=cfg.mock.error_rate)
    key = cfg.api_key()
    if name == "openai":
        if not key:
            raise SystemExit(f"Немає ключа: задайте {ai.api_key_env} у .env або оточенні")
        return OpenAICompatible(
            api_key=key,
            model=ai.model,
            temperature=ai.temperature,
            timeout=ai.timeout_seconds,
            base_url=ai.base_url or "https://api.openai.com/v1",
        )
    if name == "openai_compatible":
        if not ai.base_url:
            raise SystemExit("Для openai_compatible вкажіть [ai] base_url")
        # Локальні сервери (Ollama, LM Studio) працюють без ключа
        return OpenAICompatible(
            api_key=key,
            model=ai.model,
            temperature=ai.temperature,
            timeout=ai.timeout_seconds,
            base_url=ai.base_url,
        )
    if name == "gemini":
        if not key:
            raise SystemExit(f"Немає ключа: задайте {ai.api_key_env} у .env або оточенні")
        return Gemini(
            api_key=key, model=ai.model, temperature=ai.temperature, timeout=ai.timeout_seconds
        )
    raise SystemExit(f"Невідомий провайдер: {ai.provider}")
