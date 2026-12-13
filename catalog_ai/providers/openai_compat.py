"""OpenAI Chat Completions і всі сумісні з ним API (OpenRouter, DeepSeek, Ollama, LM Studio)."""

from __future__ import annotations

import httpx

from .base import Completion, Provider, ProviderError, classify_http


class OpenAICompatible(Provider):
    name = "openai"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        temperature: float = 0.4,
        timeout: float = 90,
        json_mode: bool = True,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self.model = model
        self.temperature = temperature
        self.json_mode = json_mode
        self.client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport
        )

    async def complete(self, system: str, user: str) -> Completion:
        body = {
            "model": self.model,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            resp = await self.client.post("/chat/completions", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"таймаут: {exc}", retryable=True) from exc
        except httpx.TransportError as exc:
            raise ProviderError(f"мережа: {exc}", retryable=True) from exc
        if resp.status_code != 200:
            raise classify_http(resp.status_code, resp.text, resp.headers.get("retry-after"))
        data = resp.json()
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(
                f"неочікувана відповідь: {str(data)[:300]}", retryable=True
            ) from exc
        usage = data.get("usage") or {}
        return Completion(
            text=text,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
        )

    async def aclose(self) -> None:
        await self.client.aclose()
