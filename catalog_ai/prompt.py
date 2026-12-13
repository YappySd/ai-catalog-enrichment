"""Побудова запиту до моделі для пачки товарів."""

from __future__ import annotations

import json

from .categories import Category
from .config import RulesConfig
from .schema import RESPONSE_SHAPE

# Змінили текст промпту — збільште версію, і кеш перерахується
PROMPT_VERSION = "4"

_LANG = {"uk": "українською", "ru": "російською", "en": "англійською", "pl": "польською"}


def system_prompt(rules: RulesConfig, language: str) -> str:
    lang = _LANG.get(language, language)
    stop = ", ".join(f"«{w}»" for w in rules.stop_words) or "немає"
    return f"""Ти — контент-менеджер інтернет-магазину. Наповнюєш картки товарів.
Для кожного товару з запиту:
1. Обери ОДНУ кінцеву категорію зі списку candidates і поверни її id. Не вигадуй своїх категорій.
   confidence — від 0 до 1, наскільки ти впевнений у категорії.
2. Напиши опис {lang}: {rules.description_min_chars}–{rules.description_max_chars} символів,
   2–3 абзаци, простим текстом без HTML. Тільки факти з даних товару: не вигадуй характеристик,
   гарантій і сертифікатів. Без цін. Без слів: {stop}.
3. attributes — характеристики, які прямо є в даних (бренд, колір, об'єм, потужність...),
   до {rules.max_attributes} штук.
4. tags — {rules.tags_min}–{rules.tags_max} коротких пошукових фраз у нижньому регістрі.
5. seo_title — до {rules.seo_title_max} символів,
   meta_description — до {rules.meta_description_max}.

Відповідай тільки JSON такого вигляду:
{json.dumps(RESPONSE_SHAPE, ensure_ascii=False)}
Поверни всі товари з запиту з тими самими id."""


def user_prompt(products: list[dict], candidates: list[Category]) -> str:
    payload = {
        "candidates": [{"id": c.id, "path": c.hint} for c in candidates],
        "products": products,
    }
    return json.dumps(payload, ensure_ascii=False, indent=1)


def fix_prompt(products: list[dict], candidates: list[Category], problems: dict[str, list[str]]):
    """Повторний запит лише для товарів, що не пройшли перевірку, з переліком помилок."""
    payload = json.loads(user_prompt(products, candidates))
    payload["fix"] = {pid: errs for pid, errs in problems.items()}
    payload["instruction"] = (
        "Попередня відповідь по цих товарах не пройшла перевірку. "
        "Виправ помилки з поля fix і поверни товари повністю."
    )
    return json.dumps(payload, ensure_ascii=False, indent=1)


def estimate_tokens(text: str) -> int:
    """Груба оцінка: ~3 символи кирилиці на токен. Для прогнозу вартості, не для білінгу."""
    return max(1, len(text) // 3)
