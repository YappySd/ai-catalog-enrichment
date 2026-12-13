"""Перевірка відповіді моделі по кожному товару."""

from __future__ import annotations

import re

from .categories import CategoryTree
from .config import RulesConfig
from .schema import STATUS_OK, STATUS_REVIEW, AIItem, ItemResult

_PRICE = re.compile(r"\d[\d\s]*(?:[.,]\d+)?\s*(?:грн|₴|uah|\$|usd|€)", re.IGNORECASE)
_HTML = re.compile(r"<[^>]+>")


def clean_tags(tags: list[str], limit: int) -> list[str]:
    """Нижній регістр, без «#», без дублів, порядок зберігається."""
    seen: list[str] = []
    for tag in tags:
        t = re.sub(r"\s+", " ", tag.strip().lstrip("#").lower())
        if t and t not in seen and len(t) <= 40:
            seen.append(t)
    return seen[:limit]


def check_item(
    item: AIItem, tree: CategoryTree, rules: RulesConfig
) -> tuple[ItemResult, list[str]]:
    """Повертає (результат, помилки).

    Помилки — те, що треба віддати моделі на виправлення. Зауваження в результаті —
    те, що не ламає товар, але варто знати (низька впевненість, виправлений ID тощо).
    """
    errors: list[str] = []
    notes: list[str] = []

    category, note = tree.resolve(item.category_id, item.category_name)
    if category is None:
        errors.append(f"категорія: {note}; оберіть ID зі списку кінцевих категорій")
    elif note:
        notes.append(note)

    desc = _HTML.sub("", item.description).strip()
    if len(desc) < rules.description_min_chars:
        errors.append(
            f"опис закороткий: {len(desc)} символів, потрібно від {rules.description_min_chars}"
        )
    if len(desc) > rules.description_max_chars:
        errors.append(
            f"опис задовгий: {len(desc)} символів, максимум {rules.description_max_chars}"
        )
    if rules.forbid_prices and _PRICE.search(desc):
        errors.append("в описі є ціна — приберіть її, ціни змінюються")
    low = desc.lower()
    bad = [w for w in rules.stop_words if w.lower() in low]
    if bad:
        errors.append("в описі заборонені слова: " + ", ".join(bad))

    tags = clean_tags(item.tags, rules.tags_max)
    if len(tags) < rules.tags_min:
        errors.append(f"тегів {len(tags)}, потрібно від {rules.tags_min}")

    if not item.seo_title.strip():
        errors.append("порожній seo_title")
    elif len(item.seo_title) > rules.seo_title_max:
        errors.append(f"seo_title довший за {rules.seo_title_max} символів")
    if len(item.meta_description) > rules.meta_description_max:
        errors.append(f"meta_description довший за {rules.meta_description_max} символів")

    attrs = dict(list(item.attributes.items())[: rules.max_attributes])
    if not attrs:
        notes.append("модель не знайшла характеристик")

    status = STATUS_OK
    if item.confidence < rules.min_confidence:
        status = STATUS_REVIEW
        notes.append(f"низька впевненість у категорії ({item.confidence:.2f})")

    result = ItemResult(
        id=item.id,
        status=status,
        category_id=category.id if category else "",
        category_path=category.full_path if category else "",
        description=desc,
        attributes=attrs,
        tags=tags,
        seo_title=item.seo_title.strip(),
        meta_description=item.meta_description.strip(),
        confidence=item.confidence,
        notes=notes,
    )
    return result, errors
