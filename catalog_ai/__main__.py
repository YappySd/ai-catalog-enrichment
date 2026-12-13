"""Командний рядок.

python -m catalog_ai run examples/products.xlsx -o out/products_enriched.xlsx
python -m catalog_ai estimate examples/products.xlsx
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from .cache import ResultCache
from .categories import CategoryTree
from .config import load_config
from .pipeline import Enricher, _fmt, count_statuses
from .providers import make_provider
from .schema import STATUS_ERROR, STATUS_OK, STATUS_PENDING, STATUS_REVIEW
from .tableio import read_table, write_table


def _build(args):
    cfg = load_config(args.config)
    if args.provider:
        cfg.ai.provider = args.provider
    if args.budget is not None:
        cfg.pricing.budget_usd = args.budget
    if args.batch_size:
        cfg.ai.batch_size = args.batch_size
    if args.concurrency:
        cfg.ai.concurrency = args.concurrency
    tree = CategoryTree.from_file(cfg.categories.file)
    df = read_table(args.input, cfg.input.sheet)
    if args.limit:
        df = df.head(args.limit)
    return cfg, tree, df


def cmd_estimate(args) -> int:
    cfg, tree, df = _build(args)
    cache = ResultCache(cfg.cache.path)
    enricher = Enricher(cfg, tree, provider=None, cache=cache)  # type: ignore[arg-type]
    products = enricher.prepare(df)
    todo = enricher.pending(products)
    tin, tout, cost = enricher.estimate(products)
    print(
        f"Товарів: {len(products)} · вже в кеші: {len(products) - len(todo)}"
        f" · до обробки: {len(todo)}"
    )
    print(f"Категорій у дереві: {len(tree.leaves)} кінцевих")
    print(f"Прогноз: ~{_fmt(tin)} вхідних + ~{_fmt(tout)} вихідних токенів ≈ ${cost:.4f}")
    if todo:
        print(f"На 1000 товарів: ≈ ${cost / len(todo) * 1000:.2f}")
    return 0


def cmd_run(args) -> int:
    cfg, tree, df = _build(args)
    cache = ResultCache(cfg.cache.path)
    provider = make_provider(cfg)
    enricher = Enricher(cfg, tree, provider, cache)
    products = enricher.prepare(df)
    if args.redo_review:
        dropped = cache.drop_review([p.key for p in products])
        print(f"Повторно обробимо позначені «{STATUS_REVIEW}»: {dropped}")
    todo = enricher.pending(products)
    _, _, forecast = enricher.estimate(products)
    model = "" if cfg.ai.provider == "mock" else f" ({cfg.ai.model})"
    print(
        f"Каталог: {Path(args.input).name} · {len(products)} товарів · {len(tree.leaves)} категорій"
    )
    print(
        f"Провайдер: {cfg.ai.provider}{model} · пачки по {cfg.ai.batch_size}"
        f" · паралельно {cfg.ai.concurrency}"
    )
    print(
        f"З кешу: {len(products) - len(todo)} · до обробки: {len(todo)} · прогноз ≈ ${forecast:.4f}"
    )

    interrupted = False

    async def go():
        try:
            return await enricher.run(products)
        finally:
            await provider.aclose()

    try:
        stats = asyncio.run(go())
    except KeyboardInterrupt:
        interrupted = True
        stats = enricher.stats
        print("\nЗупинено. Оброблене збережено в кеші — наступний запуск продовжить з цього місця.")

    results = enricher.results(products)
    counts = count_statuses(results)
    out_df = enricher.merge(df, products, results)
    o = cfg.output
    summary = [
        ("Файл", Path(args.input).name),
        ("Провайдер", cfg.ai.provider),
        ("Модель", "" if cfg.ai.provider == "mock" else cfg.ai.model),
        ("Товарів", len(products)),
        ("Взято з кешу", stats.from_cache),
        ("Оброблено зараз", stats.sent),
        (STATUS_OK, counts[STATUS_OK]),
        (STATUS_REVIEW, counts[STATUS_REVIEW]),
        (STATUS_ERROR, counts[STATUS_ERROR]),
        (STATUS_PENDING, counts[STATUS_PENDING]),
        ("Запитів до моделі", stats.calls),
        ("Повторів після збоїв", stats.retries),
        ("Виправлено після перевірки", stats.fixed),
        ("Вхідних токенів", enricher.cost.input_tokens),
        ("Вихідних токенів", enricher.cost.output_tokens),
        ("Вартість запуску, $", round(enricher.cost.spent, 4)),
        ("Тривалість, с", round(stats.seconds, 1)),
    ]
    path = write_table(
        out_df,
        args.output,
        status_column=o.status_column,
        wide_columns=[o.description_column, o.attributes_column, o.meta_description_column],
        summary=summary,
    )

    print(
        f"\nГотово за {stats.seconds:.1f} с · запитів {stats.calls}, повторів {stats.retries},"
        f" виправлено після перевірки {stats.fixed}"
    )
    for status in (STATUS_OK, STATUS_REVIEW, STATUS_ERROR, STATUS_PENDING):
        if counts[status]:
            print(f"  {status:<14}{counts[status]:>5}")
    print(
        f"Витрачено: {_fmt(enricher.cost.input_tokens)} вхідних + "
        f"{_fmt(enricher.cost.output_tokens)} вихідних токенів · ${enricher.cost.spent:.4f}"
    )
    if stats.stop_reason:
        print(f"Зупинено: {stats.stop_reason}. Запустіть ще раз, щоб продовжити.")
    print(f"Файл: {path}")
    if interrupted or stats.stop_reason:
        return 2
    return 1 if counts[STATUS_ERROR] else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="catalog_ai", description="Наповнення каталогу товарів через ШІ"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("run", "estimate"):
        p = sub.add_parser(name)
        p.add_argument("input", help="Excel (.xlsx) або CSV з товарами")
        p.add_argument("-c", "--config", default="config.toml")
        p.add_argument("--provider", help="перевизначити [ai] provider")
        p.add_argument("--limit", type=int, default=0, help="тільки перші N рядків")
        p.add_argument("--budget", type=float, default=None, help="ліміт витрат, $")
        p.add_argument("--batch-size", type=int, default=0, help="товарів в одному запиті")
        p.add_argument("--concurrency", type=int, default=0, help="запитів одночасно")
        if name == "run":
            p.add_argument("-o", "--output", default="out/catalog_enriched.xlsx")
            p.add_argument(
                "--redo-review",
                action="store_true",
                help="заново обробити товари, позначені «перевірити»",
            )
    args = parser.parse_args(argv)
    return cmd_run(args) if args.cmd == "run" else cmd_estimate(args)


if __name__ == "__main__":
    sys.exit(main())
