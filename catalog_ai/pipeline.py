"""Обробка каталогу: пачки, паралельність, повтори, перевірка, кеш, бюджет."""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from .cache import ResultCache
from .categories import Category, CategoryTree
from .config import Config
from .cost import CostTracker
from .prompt import PROMPT_VERSION, estimate_tokens, fix_prompt, system_prompt, user_prompt
from .providers import Provider, ProviderError
from .schema import (
    STATUS_ERROR,
    STATUS_OK,
    STATUS_PENDING,
    STATUS_REVIEW,
    AIBatch,
    AIItem,
    ItemResult,
)
from .validate import check_item

# Скільки вихідних токенів у середньому йде на один товар — для прогнозу вартості
OUTPUT_TOKENS_PER_ITEM = 420


@dataclass
class Product:
    row: int
    id: str
    payload: dict
    key: str


@dataclass
class RunStats:
    total: int = 0
    from_cache: int = 0
    sent: int = 0
    calls: int = 0
    retries: int = 0
    fixed: int = 0
    seconds: float = 0.0
    stop_reason: str = ""
    errors: dict[str, str] = field(default_factory=dict)


def _fmt(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def parse_json(text: str) -> dict:
    """Дістає JSON навіть якщо модель загорнула його в ```json ... ``` або додала текст."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise ValueError("у відповіді немає JSON")
    return json.loads(m.group(0))


class Enricher:
    def __init__(
        self,
        cfg: Config,
        tree: CategoryTree,
        provider: Provider,
        cache: ResultCache,
        log: Callable[[str], None] = print,
        backoff_base: float = 1.0,
    ):
        self.cfg = cfg
        self.tree = tree
        self.provider = provider
        self.cache = cache
        self.log = log
        self.backoff_base = backoff_base
        self.cost = CostTracker(cfg.pricing)
        self.stats = RunStats()
        self._stop = ""
        self._system = system_prompt(cfg.rules, cfg.ai.language)
        rules_hash = hashlib.sha256(cfg.rules.model_dump_json().encode()).hexdigest()[:8]
        self._context = "|".join(
            [
                PROMPT_VERSION,
                cfg.ai.provider,
                cfg.ai.model,
                cfg.ai.language,
                tree.fingerprint(),
                rules_hash,
            ]
        )

    # ---------- підготовка ----------

    def prepare(self, df: pd.DataFrame) -> list[Product]:
        inp = self.cfg.input
        missing = [c for c in inp.text_columns if c not in df.columns]
        if missing:
            raise SystemExit(
                f"У файлі немає колонок: {', '.join(missing)}. Є: {', '.join(df.columns)}"
            )
        products: list[Product] = []
        seen: set[str] = set()
        for row, rec in enumerate(df.to_dict("records")):
            pid = str(rec.get(inp.id_column, "")).strip() or f"row-{row + 2}"
            if pid in seen:  # повтор артикула: робимо унікальним, щоб не злипся результат
                pid = f"{pid}#{row + 2}"
            seen.add(pid)
            payload = {"id": pid}
            for col in inp.text_columns:
                value = str(rec.get(col, "")).strip()
                if value:
                    payload[col] = value
            key_src = self._context + "|" + json.dumps(payload, ensure_ascii=False, sort_keys=True)
            key = hashlib.sha256(key_src.encode()).hexdigest()
            products.append(Product(row=row, id=pid, payload=payload, key=key))
        return products

    def pending(self, products: list[Product]) -> list[Product]:
        return [p for p in products if self.cache.get(p.key) is None]

    def batches(self, products: list[Product]) -> list[list[Product]]:
        size = self.cfg.ai.batch_size
        return [products[i : i + size] for i in range(0, len(products), size)]

    def _candidates(self, batch: list[Product]) -> list[Category]:
        limit = self.cfg.categories.candidates_per_item
        seen: dict[str, Category] = {}
        title_col = self.cfg.input.title_column
        for p in batch:
            text = " ".join(str(v) for k, v in p.payload.items() if k != "id")
            for c in self.tree.candidates(text, limit, p.payload.get(title_col, "")):
                seen.setdefault(c.id, c)
        return list(seen.values())

    def estimate(self, products: list[Product]) -> tuple[int, int, float]:
        """Прогноз токенів і вартості для товарів, яких ще немає в кеші."""
        todo = self.pending(products)
        tin = tout = 0
        for batch in self.batches(todo):
            prompt = user_prompt([p.payload for p in batch], self._candidates(batch))
            tin += estimate_tokens(self._system) + estimate_tokens(prompt)
            tout += OUTPUT_TOKENS_PER_ITEM * len(batch)
        return tin, tout, self.cost.price(tin, tout)

    # ---------- виклик моделі ----------

    async def _ask(self, user: str, usage: list[int] | None = None) -> dict:
        """Запит з повторами: мережеві збої, 429/5xx і зіпсований JSON."""
        attempts = self.cfg.ai.max_retries + 1
        last: Exception | None = None
        for attempt in range(attempts):
            if self._stop:
                raise ProviderError(self._stop, retryable=False)
            try:
                self.stats.calls += 1
                done = await self.provider.complete(self._system, user)
                self.cost.add(done.input_tokens, done.output_tokens)
                if usage is not None:  # токени цієї пачки (пачки йдуть паралельно)
                    usage[0] += done.input_tokens
                    usage[1] += done.output_tokens
                return parse_json(done.text)
            except ProviderError as exc:
                if not exc.retryable:
                    raise
                last = exc
                delay = exc.retry_after
            except (ValueError, json.JSONDecodeError) as exc:
                last = ProviderError(f"зіпсований JSON: {exc}", retryable=True)
                delay = None
            if attempt + 1 < attempts:
                self.stats.retries += 1
                wait = (
                    delay
                    if delay is not None
                    else min(
                        30.0, self.backoff_base * (2**attempt) + random.random() * self.backoff_base
                    )
                )
                await asyncio.sleep(wait)
        assert last is not None
        raise last

    @staticmethod
    def _items(data: dict) -> dict[str, AIItem]:
        batch = AIBatch.model_validate(data)
        return {it.id: it for it in batch.items}

    # ---------- пачка ----------

    async def _process(
        self, batch: list[Product], number: int, total: int, sem: asyncio.Semaphore
    ) -> None:
        async with sem:
            if self._stop:
                return
            upcoming = self.cost.price(
                estimate_tokens(self._system) * 2, OUTPUT_TOKENS_PER_ITEM * len(batch)
            )
            if self.cost.over_budget(upcoming):
                self._stop = f"досягнуто бюджет ${self.cfg.pricing.budget_usd:.2f}"
                return
            started = time.monotonic()
            usage = [0, 0]
            candidates = self._candidates(batch)
            by_id = {p.id: p for p in batch}
            try:
                items = self._items(
                    await self._ask(user_prompt([p.payload for p in batch], candidates), usage)
                )
            except ProviderError as exc:
                if not exc.retryable and not self._stop:
                    self._stop = f"провайдер: {exc}"
                for p in batch:
                    self.stats.errors[p.id] = str(exc)
                self.log(f"[{number}/{total}] пачка не оброблена: {exc}")
                return
            except Exception as exc:  # неправильна структура JSON
                for p in batch:
                    self.stats.errors[p.id] = f"відповідь не за форматом: {exc}"
                self.log(f"[{number}/{total}] відповідь не за форматом: {exc}")
                return

            good: dict[str, ItemResult] = {}
            draft: dict[str, ItemResult] = {}
            problems: dict[str, list[str]] = {}

            def review(found: dict[str, AIItem], ids: list[str]) -> None:
                for pid in ids:
                    item = found.get(pid)
                    if item is None:
                        problems[pid] = ["товару немає у відповіді — поверніть його"]
                        continue
                    res, errs = check_item(item, self.tree, self.cfg.rules)
                    if errs:
                        problems[pid] = errs
                        draft[pid] = res
                    else:
                        problems.pop(pid, None)
                        good[pid] = res

            review(items, list(by_id))
            first_problems = set(problems)
            for _ in range(self.cfg.ai.fix_attempts):
                if not problems or self._stop:
                    break
                ids = list(problems)
                try:
                    fixed = self._items(
                        await self._ask(
                            fix_prompt(
                                [by_id[i].payload for i in ids],
                                candidates,
                                {i: problems[i] for i in ids},
                            ),
                            usage,
                        )
                    )
                except Exception as exc:
                    self.log(f"[{number}/{total}] виправлення не вдалося: {exc}")
                    break
                review(fixed, ids)
            self.stats.fixed += len(first_problems - set(problems))

            for pid, errs in problems.items():
                if pid in draft:  # є текст, але з помилками — віддаємо людині
                    res = draft[pid]
                    res.status = STATUS_REVIEW
                    res.notes = errs + res.notes
                    good[pid] = res
                else:
                    self.stats.errors[pid] = "; ".join(errs)
            for pid, res in good.items():
                self.cache.put(by_id[pid].key, res)
            self.stats.sent += len(batch)

            secs = time.monotonic() - started
            tin, tout = usage
            flags = []
            n_review = sum(1 for r in good.values() if r.status == STATUS_REVIEW)
            if first_problems - set(problems):
                flags.append(f"виправлено {len(first_problems - set(problems))}")
            if n_review:
                flags.append(f"перевірити {n_review}")
            tail = f" · {', '.join(flags)}" if flags else ""
            self.log(
                f"[{number}/{total}] {len(batch)} товарів · {secs:.1f} с · "
                f"{_fmt(tin)} → {_fmt(tout)} токенів · ${self.cost.price(tin, tout):.4f}{tail}"
            )

    async def run(self, products: list[Product]) -> RunStats:
        started = time.monotonic()
        self.stats.total = len(products)
        todo = self.pending(products)
        self.stats.from_cache = len(products) - len(todo)
        batches = self.batches(todo)
        sem = asyncio.Semaphore(self.cfg.ai.concurrency)
        try:
            await asyncio.gather(
                *(self._process(b, i, len(batches), sem) for i, b in enumerate(batches, 1))
            )
        finally:
            self.stats.stop_reason = self._stop
            self.stats.seconds = time.monotonic() - started
            if self.stats.calls:
                self.cache.log_run(
                    self.cfg.ai.provider,
                    self.cfg.ai.model,
                    self.stats.sent,
                    self.cost.input_tokens,
                    self.cost.output_tokens,
                    self.cost.spent,
                )
        return self.stats

    # ---------- результат ----------

    def results(self, products: list[Product]) -> list[ItemResult]:
        out = []
        for p in products:
            res = self.cache.get(p.key)
            if res is None:
                err = self.stats.errors.get(p.id)
                res = ItemResult(
                    id=p.id,
                    status=STATUS_ERROR if err else STATUS_PENDING,
                    notes=[err] if err else [],
                )
            out.append(res)
        return out

    def merge(
        self, df: pd.DataFrame, products: list[Product], results: list[ItemResult]
    ) -> pd.DataFrame:
        o = self.cfg.output
        df = df.copy()
        cols = {
            o.category_column: [r.category_path for r in results],
            o.category_id_column: [r.category_id for r in results],
            o.description_column: [r.description for r in results],
            o.attributes_column: [
                "\n".join(f"{k}: {v}" for k, v in r.attributes.items()) for r in results
            ],
            o.tags_column: [", ".join(r.tags) for r in results],
            o.seo_title_column: [r.seo_title for r in results],
            o.meta_description_column: [r.meta_description for r in results],
            o.status_column: [r.status for r in results],
            o.notes_column: ["; ".join(r.notes) for r in results],
        }
        order = [p.row for p in products]
        for name, values in cols.items():
            series = pd.Series(values, index=order)
            df[name] = series.reindex(range(len(df))).fillna("").values
        return df


def count_statuses(results: list[ItemResult]) -> dict[str, int]:
    out = {s: 0 for s in (STATUS_OK, STATUS_REVIEW, STATUS_ERROR, STATUS_PENDING)}
    for r in results:
        out[r.status] = out.get(r.status, 0) + 1
    return out
