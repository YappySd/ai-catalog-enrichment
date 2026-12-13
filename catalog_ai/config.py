"""Завантаження config.toml у типізовані налаштування."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

from pydantic import BaseModel, Field


class InputConfig(BaseModel):
    sheet: int | str = 0
    id_column: str = "Артикул"
    title_column: str = "Назва"
    text_columns: list[str] = Field(default_factory=lambda: ["Назва"])


class OutputConfig(BaseModel):
    category_column: str = "Категорія"
    category_id_column: str = "ID категорії"
    description_column: str = "Опис"
    attributes_column: str = "Характеристики"
    tags_column: str = "Теги"
    seo_title_column: str = "SEO title"
    meta_description_column: str = "Meta description"
    status_column: str = "Статус"
    notes_column: str = "Зауваження"


class CategoriesConfig(BaseModel):
    file: Path = Path("data/categories.txt")
    candidates_per_item: int = 12


class AIConfig(BaseModel):
    provider: str = "mock"
    model: str = "gpt-4o-mini"
    api_key_env: str = "OPENAI_API_KEY"
    base_url: str = ""
    language: str = "uk"
    temperature: float = 0.4
    batch_size: int = Field(10, ge=1, le=50)
    concurrency: int = Field(4, ge=1, le=32)
    max_retries: int = Field(4, ge=0)
    timeout_seconds: float = 90
    fix_attempts: int = Field(1, ge=0)


class PricingConfig(BaseModel):
    input_per_million: float = 0.15
    output_per_million: float = 0.60
    budget_usd: float = 0.0


class RulesConfig(BaseModel):
    description_min_chars: int = 350
    description_max_chars: int = 1500
    tags_min: int = 3
    tags_max: int = 10
    seo_title_max: int = 70
    meta_description_max: int = 160
    max_attributes: int = 15
    min_confidence: float = 0.6
    forbid_prices: bool = True
    stop_words: list[str] = Field(default_factory=list)


class CacheConfig(BaseModel):
    path: Path = Path(".cache/catalog_ai.sqlite")


class MockConfig(BaseModel):
    error_rate: float = 0.0


class Config(BaseModel):
    input: InputConfig = Field(default_factory=InputConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    categories: CategoriesConfig = Field(default_factory=CategoriesConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    pricing: PricingConfig = Field(default_factory=PricingConfig)
    rules: RulesConfig = Field(default_factory=RulesConfig)
    cache: CacheConfig = Field(default_factory=CacheConfig)
    mock: MockConfig = Field(default_factory=MockConfig)

    def api_key(self) -> str:
        return os.environ.get(self.ai.api_key_env, "").strip()


def load_dotenv(path: Path) -> None:
    """Мінімальний розбір .env: KEY=VALUE, без перезапису вже заданих змінних."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)


def load_config(path: str | Path) -> Config:
    path = Path(path).resolve()
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    cfg = Config.model_validate(data)
    base = path.parent
    # Відносні шляхи рахуємо від папки з конфігом, а не від поточної
    if not cfg.categories.file.is_absolute():
        cfg.categories.file = base / cfg.categories.file
    if not cfg.cache.path.is_absolute():
        cfg.cache.path = base / cfg.cache.path
    load_dotenv(base / ".env")
    return cfg
