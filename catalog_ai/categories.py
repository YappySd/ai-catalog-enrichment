"""Дерево категорій: розбір текстового файлу, пошук, відбір кандидатів для товару."""

from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from .textutil import normalize, stems

_LINE = re.compile(
    r"^(?P<indent>\s*)(?P<name>[^\[(]+?)\s*(?:\[(?P<id>[^\]]+)\])?\s*"
    r"(?:\((?P<syn>[^)]*)\))?\s*$"
)


@dataclass
class Category:
    id: str
    name: str
    path: tuple[str, ...]
    synonyms: tuple[str, ...] = ()
    children: list[Category] = field(default_factory=list)

    @property
    def is_leaf(self) -> bool:
        return not self.children

    @property
    def full_path(self) -> str:
        return " > ".join(self.path)

    @property
    def hint(self) -> str:
        """Шлях і синоніми — те, що бачить модель у списку кандидатів."""
        if not self.synonyms:
            return self.full_path
        return f"{self.full_path} (також: {', '.join(self.synonyms)})"


class CategoryTree:
    def __init__(self, roots: list[Category]):
        self.roots = roots
        self.by_id: dict[str, Category] = {}
        for node in self._walk(roots):
            if node.id in self.by_id:
                raise ValueError(f"Повторюється ID категорії: {node.id}")
            self.by_id[node.id] = node
        self.leaves = [c for c in self.by_id.values() if c.is_leaf]
        # Основи слів з усього шляху: «Аудіо > Навушники» знаходить і за «аудіо»
        self._stems = {c.id: stems(" ".join(c.path)) for c in self.leaves}
        self._leaf_stems = {c.id: stems(" ".join((c.name, *c.synonyms))) for c in self.leaves}

    @staticmethod
    def _walk(nodes: list[Category]):
        for n in nodes:
            yield n
            yield from CategoryTree._walk(n.children)

    @classmethod
    def from_text(cls, text: str) -> CategoryTree:
        roots: list[Category] = []
        stack: list[tuple[int, Category]] = []
        for lineno, raw in enumerate(text.splitlines(), 1):
            if not raw.strip() or raw.lstrip().startswith("#"):
                continue
            m = _LINE.match(raw.replace("\t", "  "))
            if not m:
                raise ValueError(f"Рядок {lineno}: не вдалося розібрати «{raw}»")
            indent = len(m["indent"])
            name = m["name"].strip()
            while stack and stack[-1][0] >= indent:
                stack.pop()
            parent = stack[-1][1] if stack else None
            path = (*parent.path, name) if parent else (name,)
            cat_id = (m["id"] or "").strip() or _auto_id(path)
            syn = tuple(s.strip() for s in (m["syn"] or "").split(",") if s.strip())
            node = Category(id=cat_id, name=name, path=path, synonyms=syn)
            (parent.children if parent else roots).append(node)
            stack.append((indent, node))
        if not roots:
            raise ValueError("Дерево категорій порожнє")
        return cls(roots)

    @classmethod
    def from_file(cls, path: str | Path) -> CategoryTree:
        return cls.from_text(Path(path).read_text(encoding="utf-8-sig"))

    def fingerprint(self) -> str:
        """Відбиток дерева: змінили дерево — кеш для товарів перераховується."""
        payload = "\n".join(f"{c.id}|{c.full_path}" for c in self.leaves)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]

    def get(self, cat_id: str) -> Category | None:
        return self.by_id.get(str(cat_id).strip())

    def resolve(self, cat_id: str | None, name: str | None = None) -> tuple[Category | None, str]:
        """Знаходить листок за ID, а якщо модель помилилась в ID — за назвою/шляхом.

        Повертає (категорія, примітка). Примітка порожня, якщо ID був правильний.
        """
        node = self.get(cat_id) if cat_id is not None else None
        if node and node.is_leaf:
            return node, ""
        if name:
            wanted = normalize(name.split(">")[-1])
            names = {normalize(c.name): c for c in self.leaves}
            match = difflib.get_close_matches(wanted, list(names), n=1, cutoff=0.85)
            if match:
                return names[match[0]], f"ID категорії виправлено за назвою «{name}»"
        if node and not node.is_leaf:
            return None, f"«{node.full_path}» — не кінцева категорія"
        return None, f"немає категорії з ID {cat_id!r}"

    def score(self, text: str, title: str = "") -> list[tuple[float, Category]]:
        """Схожість товару з кожним листком.

        Збіг з назвою листка важить більше, ніж зі шляхом, а слова з назви товару —
        більше, ніж з опису постачальника.
        """
        words = stems(text)
        title_words = stems(title)
        scored = []
        for leaf in self.leaves:
            leaf_stems = self._leaf_stems[leaf.id]
            s = (
                3.0 * len(title_words & leaf_stems)
                + 1.0 * len(words & leaf_stems)
                + 0.5 * len((words | title_words) & self._stems[leaf.id])
            )
            scored.append((s, leaf))
        scored.sort(key=lambda p: (-p[0], p[1].full_path))
        return scored

    def candidates(self, text: str, limit: int, title: str = "") -> list[Category]:
        """Кандидати для запиту до моделі. limit=0 — усе дерево."""
        if limit <= 0 or limit >= len(self.leaves):
            return list(self.leaves)
        return [c for _, c in self.score(text, title)[:limit]]


def _auto_id(path: tuple[str, ...]) -> str:
    return hashlib.md5(" > ".join(path).encode()).hexdigest()[:8]
