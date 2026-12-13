"""Нормалізація тексту і грубе «стемування» для локального підбору категорій."""

from __future__ import annotations

import re

_WORD = re.compile(r"[a-zа-яіїєґ0-9]+", re.IGNORECASE)
_STOP = {
    "для",
    "та",
    "і",
    "й",
    "з",
    "із",
    "зі",
    "в",
    "у",
    "на",
    "до",
    "від",
    "по",
    "the",
    "and",
    "for",
    "with",
    "без",
    "або",
    "що",
    "це",
    "як",
    "шт",
    "набір",
}


def normalize(text: str) -> str:
    text = text.lower().replace("’", "'").replace("ʼ", "'").replace("ё", "е")
    return re.sub(r"\s+", " ", text).strip()


# Найчастіші закінчення українських слів, від довших до коротших
_ENDINGS = sorted(
    [
        "ами",
        "ями",
        "ові",
        "еві",
        "ого",
        "ому",
        "ими",
        "ах",
        "ях",
        "ів",
        "ей",
        "ий",
        "ій",
        "ої",
        "ою",
        "ом",
        "ем",
        "им",
        "ки",
        "ка",
        "ку",
        "ні",
        "на",
        "не",
        "і",
        "и",
        "а",
        "я",
        "у",
        "ю",
        "о",
        "е",
        "ь",
    ],
    key=len,
    reverse=True,
)


def stem(word: str, size: int = 5) -> str:
    """Груба основа слова: без закінчення і не довше 5 літер («миша»/«миші» → «миш»)."""
    for end in _ENDINGS:
        if word.endswith(end) and len(word) - len(end) >= 3:
            word = word[: -len(end)]
            break
    return word[:size]


def stems(text: str) -> set[str]:
    """Множина основ слів тексту. Без залежностей, для каталогів українською вистачає."""
    out: set[str] = set()
    for word in _WORD.findall(normalize(text).replace("'", "")):
        if word in _STOP or len(word) < 3 or word.isdigit():
            continue
        out.add(stem(word))
    return out
