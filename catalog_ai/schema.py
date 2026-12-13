"""Формат відповіді моделі і результату по товару."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class AIItem(BaseModel):
    """Те, що модель повертає по одному товару."""

    id: str
    category_id: str
    category_name: str = ""
    description: str
    attributes: dict[str, str] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    seo_title: str = ""
    meta_description: str = ""
    confidence: float = 1.0

    @field_validator("id", "category_id", mode="before")
    @classmethod
    def _to_str(cls, v):
        return str(v).strip() if v is not None else ""

    @field_validator("attributes", mode="before")
    @classmethod
    def _attrs(cls, v):
        # Моделі іноді віддають [{"name":..,"value":..}] замість словника
        if isinstance(v, list):
            out = {}
            for el in v:
                if isinstance(el, dict) and "name" in el:
                    out[str(el["name"])] = str(el.get("value", ""))
            return out
        if isinstance(v, dict):
            return {str(k): str(val) for k, val in v.items() if val not in (None, "")}
        return v

    @field_validator("tags", mode="before")
    @classmethod
    def _tags(cls, v):
        if isinstance(v, str):
            return [t for t in (s.strip() for s in v.split(",")) if t]
        return v

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, f / 100 if f > 1 else f))


class AIBatch(BaseModel):
    items: list[AIItem]


STATUS_OK = "готово"
STATUS_REVIEW = "перевірити"
STATUS_ERROR = "помилка"
STATUS_PENDING = "не оброблено"


class ItemResult(BaseModel):
    """Перевірений результат, який лягає в кеш і у вихідний файл."""

    id: str
    status: str
    category_id: str = ""
    category_path: str = ""
    description: str = ""
    attributes: dict[str, str] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    seo_title: str = ""
    meta_description: str = ""
    confidence: float = 0.0
    notes: list[str] = Field(default_factory=list)


# JSON Schema для провайдерів, що вміють «structured output», і для промпту
RESPONSE_SHAPE = {
    "items": [
        {
            "id": "артикул товару з запиту",
            "category_id": "ID кінцевої категорії зі списку",
            "category_name": "назва цієї категорії",
            "description": "опис для картки товару",
            "attributes": {"Назва характеристики": "значення"},
            "tags": ["тег 1", "тег 2"],
            "seo_title": "заголовок для пошуковиків",
            "meta_description": "опис для сніпета в пошуку",
            "confidence": 0.9,
        }
    ]
}
