"""Спільний інтерфейс провайдерів ШІ."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int


class ProviderError(Exception):
    """Помилка провайдера. retryable=True — варто повторити (429, 5xx, таймаут)."""

    def __init__(self, message: str, *, retryable: bool, retry_after: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class Provider:
    name = "base"

    async def complete(self, system: str, user: str) -> Completion:  # pragma: no cover
        raise NotImplementedError

    async def aclose(self) -> None:
        return None


def classify_http(status: int, body: str, retry_after: str | None) -> ProviderError:
    """Однаково трактуємо HTTP-помилки всіх провайдерів."""
    delay = None
    if retry_after:
        try:
            delay = float(retry_after)
        except ValueError:
            delay = None
    retryable = status == 429 or status >= 500
    hint = ""
    if status in (401, 403):
        hint = " — перевірте ключ API"
    elif status == 404:
        hint = " — перевірте назву моделі і base_url"
    return ProviderError(
        f"HTTP {status}{hint}: {body[:300]}", retryable=retryable, retry_after=delay
    )
