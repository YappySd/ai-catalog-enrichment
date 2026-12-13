import asyncio
import json

import httpx
import pytest

from catalog_ai.providers.base import ProviderError
from catalog_ai.providers.gemini import Gemini
from catalog_ai.providers.openai_compat import OpenAICompatible


def test_openai_request_and_usage():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"items": []}'}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30},
            },
        )

    p = OpenAICompatible(
        api_key="sk-test",
        model="gpt-4o-mini",
        base_url="https://example.test/v1",
        transport=httpx.MockTransport(handler),
    )
    done = asyncio.run(p.complete("sys", "user"))
    assert seen["url"] == "https://example.test/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-test"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["messages"][0] == {"role": "system", "content": "sys"}
    assert (done.text, done.input_tokens, done.output_tokens) == ('{"items": []}', 120, 30)


def test_gemini_request_and_usage():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-goog-api-key"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"items": []}'}]}}],
                "usageMetadata": {"promptTokenCount": 80, "candidatesTokenCount": 20},
            },
        )

    p = Gemini(api_key="g-test", model="gemini-2.0-flash", transport=httpx.MockTransport(handler))
    done = asyncio.run(p.complete("sys", "user"))
    assert seen["url"].endswith("/models/gemini-2.0-flash:generateContent")
    assert seen["key"] == "g-test"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "sys"
    assert (done.input_tokens, done.output_tokens) == (80, 20)


@pytest.mark.parametrize("status,retryable", [(429, True), (503, True), (401, False), (400, False)])
def test_http_errors_classified(status, retryable):
    def handler(request):
        return httpx.Response(status, text="error", headers={"retry-after": "3"})

    p = OpenAICompatible(api_key="k", model="m", transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError) as info:
        asyncio.run(p.complete("s", "u"))
    assert info.value.retryable is retryable
    if status == 429:
        assert info.value.retry_after == 3.0
    if status == 401:
        assert "ключ" in str(info.value)


def test_timeout_is_retryable():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    p = OpenAICompatible(api_key="k", model="m", transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError) as info:
        asyncio.run(p.complete("s", "u"))
    assert info.value.retryable
