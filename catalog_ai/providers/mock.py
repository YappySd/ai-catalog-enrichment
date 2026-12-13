"""Заглушка замість ШІ: працює без ключа і інтернету.

Потрібна для демо і тестів: проходить той самий шлях, що й справжня модель (JSON-відповідь,
перевірка, кеш, підрахунок токенів), але текст збирає за шаблонами з даних товару.
Вона навмисно «помиляється» так, як помиляються моделі: в першій відповіді може залишити ціну
з опису постачальника, а при запиті на виправлення прибирає її. Так видно, як працює перевірка.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import re

from ..prompt import estimate_tokens
from ..textutil import stems
from .base import Completion, Provider, ProviderError

_PRICE = re.compile(r"[^.!?]*\d[\d\s]*(?:[.,]\d+)?\s*(?:грн|₴)[^.!?]*[.!?]?", re.IGNORECASE)
_SHOUT = re.compile(r"(хіт продажів|найдешевш\w*|акція|знижка|терміново|топ)[!\s]*", re.I)

_INTRO = {
    "Електроніка": [
        "{title} — пристрій для щоденного користування, який легко поєднати зі смартфоном "
        "чи ноутбуком.",
        "{title} — надійний гаджет для дому, роботи й поїздок.",
    ],
    "Дім і кухня": [
        "{title} — практична річ для кухні й дому, що заощаджує час на щоденних справах.",
        "{title} допоможе зробити домашні справи простішими та приємнішими.",
    ],
    "Спорт і відпочинок": [
        "{title} — спорядження для тренувань удома, у залі та на природі.",
        "{title} підійде і для регулярних тренувань, і для активного відпочинку.",
    ],
    "Краса і здоров'я": [
        "{title} — засіб для щоденного догляду в домашніх умовах.",
        "{title} допоможе підтримувати звичний ритуал догляду без походу в салон.",
    ],
    "Зоотовари": [
        "{title} — для турботи про вашого улюбленця щодня.",
        "{title} зробить догляд за улюбленцем простішим.",
    ],
}
_TIP = {
    "Електроніка": "Використовуйте сумісні кабелі та зарядні пристрої і зберігайте "
    "пристрій у сухому місці.",
    "Дім і кухня": "Перед першим використанням ознайомтеся з інструкцією виробника "
    "та дотримуйтеся рекомендацій щодо догляду.",
    "Спорт і відпочинок": "Починайте з помірного навантаження і поступово збільшуйте "
    "інтенсивність тренувань.",
    "Краса і здоров'я": "Перед першим застосуванням перевірте, як засіб підходить саме вам, "
    "і дотримуйтеся інструкції.",
    "Зоотовари": "Обирайте розмір і склад з урахуванням віку та ваги тварини.",
}
_GENERIC_INTRO = ["{title} — товар з нашого каталогу."]
_GENERIC_TIP = "Перед покупкою звірте характеристики з вашими потребами."
_CLOSE = [
    "Підійде як для себе, так і на подарунок.",
    "Гарний вибір для щоденного використання.",
    "Зручне рішення, яке довго служитиме.",
]
_COLORS = [
    "чорний",
    "білий",
    "сірий",
    "червоний",
    "синій",
    "зелений",
    "рожевий",
    "бежевий",
    "графітовий",
    "срібний",
    "фіолетовий",
    "жовтий",
    "блакитний",
    "помаранчевий",
]
_PATTERNS = [
    ("Об'єм пам'яті", re.compile(r"(\d+)\s*(гб|gb|тб|tb)\b", re.I)),
    ("Потужність", re.compile(r"(\d+)\s*(вт|w)\b", re.I)),
    ("Ємність", re.compile(r"(\d+)\s*(ма[·\s]?год|mah)\b", re.I)),
    ("Об'єм", re.compile(r"(\d+[.,]?\d*)\s*(л|мл)\b", re.I)),
    ("Вага", re.compile(r"(\d+[.,]?\d*)\s*(кг)\b", re.I)),
    ("Довжина", re.compile(r"(\d+[.,]?\d*)\s*(м)\b(?!\w)", re.I)),
]


def _pick(options: list[str], key: str) -> str:
    h = int(hashlib.md5(key.encode()).hexdigest(), 16)
    return options[h % len(options)]


def _field(product: dict, *names: str) -> str:
    for key, value in product.items():
        if any(n in key.lower() for n in names) and value:
            return str(value).strip()
    return ""


def _supplier_attrs(text: str) -> dict[str, str]:
    out = {}
    for part in re.split(r"[;\n]", text):
        if ":" in part:
            k, v = part.split(":", 1)
            k, v = k.strip().capitalize(), v.strip()
            if k and v and len(k) < 40:
                out[k] = v
    return out


_PROMO = re.compile(r"акці|знижк|розпродаж|\d+\s*%", re.I)


def _first_sentences(text: str, limit: int = 260) -> str:
    """Перші речення опису постачальника без реклами, капсу і знаків оклику."""
    text = _SHOUT.sub("", text)
    text = re.sub(r"!+", ".", text).strip()
    out = ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        sent = sent.strip()
        if not sent or _PROMO.search(sent) or len(sent) < 4:
            continue
        if len(out) + len(sent) > limit:
            break
        out += (" " if out else "") + sent[0].upper() + sent[1:]
    return out


def _trim(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:—- ")
    return cut + "…"


class MockProvider(Provider):
    name = "mock"

    def __init__(self, *, error_rate: float = 0.0, seed: int = 7, latency: float = 0.15):
        self.error_rate = error_rate
        self.rng = random.Random(seed)
        self.latency = latency
        self.calls = 0

    async def complete(self, system: str, user: str) -> Completion:
        self.calls += 1
        await asyncio.sleep(self.latency * (0.5 + self.rng.random()))
        if self.error_rate and self.rng.random() < self.error_rate:
            raise ProviderError("HTTP 429: rate limit (імітація)", retryable=True, retry_after=0.1)
        payload = json.loads(user)
        fixing = "fix" in payload
        candidates = payload["candidates"]
        fix = payload.get("fix", {})
        items = [
            self._item(p, candidates, fixing, fix.get(str(p["id"]), []))
            for p in payload["products"]
        ]
        text = json.dumps({"items": items}, ensure_ascii=False)
        return Completion(
            text=text,
            input_tokens=estimate_tokens(system) + estimate_tokens(user),
            output_tokens=estimate_tokens(text),
        )

    def _item(self, p: dict, candidates: list[dict], fixing: bool, fix_errors: list[str]) -> dict:
        pid = str(p["id"])
        title = _field(p, "назв", "title", "name") or pid
        brand = _field(p, "бренд", "brand", "виробник")
        raw_desc = _field(p, "опис", "description")
        raw_attrs = _field(p, "характер", "attributes", "spec")
        everything = " ".join(str(v) for v in p.values())

        # Категорія: як локальний відбір — слова з назви товару важать більше за опис,
        # збіг з назвою листка (і його синонімами) — більше, ніж зі шляхом
        title_words, desc_words = stems(title), stems(raw_desc)
        scored = []
        for c in candidates:
            leaf_part = c["path"].split(" > ")[-1]
            leaf_words = stems(leaf_part)
            s = (
                3 * len(title_words & leaf_words)
                + len(desc_words & leaf_words)
                + 0.5 * len((title_words | desc_words) & stems(c["path"]))
            )
            # Тип товару зазвичай перше слово назви: «Павербанк ... з швидкою зарядкою»
            first = stems(title.split()[0]) if title.split() else set()
            if first & leaf_words:
                s += 2
            scored.append((s, c))
        scored.sort(key=lambda x: -x[0])
        best_score, best = scored[0]
        second = scored[1][0] if len(scored) > 1 else 0
        if best_score < 1:
            confidence = 0.35
        else:
            confidence = min(0.97, 0.55 + 0.1 * best_score)
            if best_score - second < 1:  # дві категорії майже рівні — сумнів
                confidence = min(confidence, 0.55)
        path = c_path = best["path"].split(" (також:")[0]
        top = c_path.split(" > ")[0]
        leaf = c_path.split(" > ")[-1]

        attrs: dict[str, str] = {}
        if brand:
            attrs["Бренд"] = brand
        attrs.update(_supplier_attrs(raw_attrs))
        low = everything.lower()
        if "Колір" not in attrs:
            for color in _COLORS:
                if re.search(rf"\b{color[:-2]}\w*", low):
                    attrs["Колір"] = color
                    break
        for name, rx in _PATTERNS:
            m = rx.search(title) or rx.search(raw_attrs)
            if m and name not in attrs and f"{m.group(1)} {m.group(2)}" not in attrs.values():
                attrs[name] = f"{m.group(1)} {m.group(2)}"

        intro = _pick(_INTRO.get(top, _GENERIC_INTRO), pid).format(title=title)
        if brand and brand.lower() not in title.lower():
            intro = intro.replace(title, f"{title} від {brand}", 1)
        supplier = _first_sentences(_PRICE.sub("", raw_desc))
        # Перша відповідь іноді переписує ціну з даних постачальника, як це робить модель
        leaked = None if fixing else _PRICE.search(raw_desc)
        if fixing:  # запит на виправлення: прибираємо речення із забороненими словами
            banned = [
                w.strip().lower()
                for e in fix_errors
                if "заборонені слова:" in e
                for w in e.split("заборонені слова:", 1)[1].split(",")
            ]
            if banned:
                supplier = " ".join(
                    s
                    for s in re.split(r"(?<=[.!?])\s+", supplier)
                    if not any(b in s.lower() for b in banned)
                )
        specs = [f"{k.lower()} — {v}" for k, v in attrs.items() if k != "Бренд"][:5]
        p2 = ""
        if specs:
            p2 = "Основні характеристики: " + ", ".join(specs) + "."
        if supplier:
            p2 = f"{p2} {supplier}".strip()
        if leaked:  # типова помилка моделі: переписала ціну з даних постачальника
            p2 = f"{p2} {leaked.group(0).strip()}"
        p3 = f"{_TIP.get(top, _GENERIC_TIP)} {_pick(_CLOSE, pid + 'c')}"
        description = "\n\n".join(x for x in (intro, p2, p3) if x)
        if len(description) < 360:
            description += (
                f"\n\nТовар належить до розділу «{path}», тож його легко знайти "
                "в каталозі поруч зі схожими моделями."
            )

        tags = [leaf.lower()]
        if brand:
            tags += [brand.lower(), f"{leaf.lower()} {brand.lower()}"]
        words = [w for w in re.split(r"\s+", title.lower()) if len(w) > 2]
        tags.append(" ".join(words[:3]))
        tags.append(top.lower())

        seo_title = _trim(f"{title} — купити в Україні", 70)
        spec_short = ", ".join(specs[:2])
        spec_short = spec_short[:1].upper() + spec_short[1:]
        meta = _trim(
            f"{title}. {spec_short + '. ' if spec_short else ''}Опис, характеристики та відгуки.",
            160,
        )
        return {
            "id": pid,
            "category_id": best["id"],
            "category_name": leaf,
            "description": description,
            "attributes": attrs,
            "tags": tags,
            "seo_title": seo_title,
            "meta_description": meta,
            "confidence": round(confidence, 2),
        }
