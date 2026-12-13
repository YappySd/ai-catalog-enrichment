"""Google Gemini через REST generateContent."""

from __future__ import annotations

import httpx

from .base import Completion, Provider, ProviderError, classify_http

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"


class Gemini(Provider):
    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        temperature: float = 0.4,
        timeout: float = 90,
        base_url: str = GEMINI_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.model = model
        self.temperature = temperature
        self.client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            timeout=timeout,
            transport=transport,
        )

    async def complete(self, system: str, user: str) -> Completion:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "responseMimeType": "application/json",
            },
        }
        try:
            resp = await self.client.post(f"/models/{self.model}:generateContent", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"таймаут: {exc}", retryable=True) from exc
        except httpx.TransportError as exc:
            raise ProviderError(f"мережа: {exc}", retryable=True) from exc
        if resp.status_code != 200:
            raise classify_http(resp.status_code, resp.text, resp.headers.get("retry-after"))
        data = resp.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError, TypeError) as exc:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "")
            raise ProviderError(f"порожня відповідь {reason}".strip(), retryable=True) from exc
        usage = data.get("usageMetadata") or {}
        return Completion(
            text=text,
            input_tokens=int(usage.get("promptTokenCount", 0)),
            output_tokens=int(usage.get("candidatesTokenCount", 0)),
        )

    async def aclose(self) -> None:
        await self.client.aclose()
