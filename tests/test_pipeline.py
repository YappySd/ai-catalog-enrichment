import asyncio
import json

import pytest

from catalog_ai.cache import ResultCache
from catalog_ai.pipeline import parse_json
from catalog_ai.providers.base import Completion, Provider, ProviderError
from catalog_ai.providers.mock import MockProvider
from catalog_ai.schema import STATUS_ERROR, STATUS_OK, STATUS_PENDING, STATUS_REVIEW


def run(enricher, products):
    return asyncio.run(enricher.run(products))


def test_full_catalog_with_mock(make_enricher, catalog):
    enr = make_enricher()
    products = enr.prepare(catalog)
    stats = run(enr, products)
    results = enr.results(products)
    assert stats.total == 40
    assert all(r.status in (STATUS_OK, STATUS_REVIEW) for r in results)
    by_id = {r.id: r for r in results}
    assert by_id["NB-1502"].category_path.endswith("Павербанки")  # «повербанк» через синонім
    assert by_id["AV-1401"].status == STATUS_REVIEW  # для набору для пікніка немає категорії
    # заглушка навмисно лишає ціну в першій відповіді — перевірка ловить, модель виправляє
    assert stats.fixed >= 1
    assert all("грн" not in r.description for r in results)
    assert enr.cost.spent > 0

    df = enr.merge(catalog, products, results)
    assert list(df.columns[: len(catalog.columns)]) == list(catalog.columns)
    assert (df["Статус"] != "").all()
    assert df.loc[df["Артикул"] == "NH-501", "ID категорії"].item() == "211"


def test_second_run_is_free_thanks_to_cache(make_enricher, catalog, cfg):
    first = make_enricher()
    products = first.prepare(catalog)
    run(first, products)

    provider = MockProvider(latency=0)
    second = make_enricher(provider=provider, cache=ResultCache(cfg.cache.path))
    stats = run(second, second.prepare(catalog))
    assert stats.from_cache == 40
    assert provider.calls == 0
    assert second.cost.spent == 0


def test_changed_row_is_reprocessed(make_enricher, catalog):
    enr = make_enricher()
    run(enr, enr.prepare(catalog))
    changed = catalog.copy()
    changed.loc[0, "Назва"] = "Навушники бездротові Sonora Air 4 чорні"
    provider = MockProvider(latency=0)
    enr2 = make_enricher(provider=provider)
    stats = run(enr2, enr2.prepare(changed))
    assert stats.from_cache == 39
    assert stats.sent == 1


class CrashAfter(Provider):
    """Віддає N відповідей, потім «падає» назавжди (немає грошей на рахунку, тощо)."""

    def __init__(self, ok_calls):
        self.inner = MockProvider(latency=0)
        self.left = ok_calls

    async def complete(self, system, user):
        if self.left <= 0:
            raise ProviderError("HTTP 402: insufficient quota", retryable=False)
        self.left -= 1
        return await self.inner.complete(system, user)


def test_resume_after_crash(make_enricher, catalog, cfg):
    cfg.ai.concurrency = 1
    cfg.ai.fix_attempts = 0
    enr = make_enricher(provider=CrashAfter(ok_calls=2))
    products = enr.prepare(catalog)
    stats = run(enr, products)
    assert "провайдер" in stats.stop_reason
    statuses = [r.status for r in enr.results(products)]
    assert statuses.count(STATUS_PENDING) + statuses.count(STATUS_ERROR) == 20
    assert sum(s in (STATUS_OK, STATUS_REVIEW) for s in statuses) == 20

    provider = MockProvider(latency=0)
    again = make_enricher(provider=provider)
    stats2 = run(again, again.prepare(catalog))
    assert stats2.from_cache == 20 and stats2.sent == 20
    assert provider.calls == 2  # лише дві пачки, що лишились
    assert all(r.status in (STATUS_OK, STATUS_REVIEW) for r in again.results(products))


class Flaky(Provider):
    """Кожен другий запит — 429, а раз — зламаний JSON."""

    def __init__(self):
        self.inner = MockProvider(latency=0)
        self.n = 0

    async def complete(self, system, user):
        self.n += 1
        if self.n % 2 == 1:
            raise ProviderError("HTTP 429", retryable=True, retry_after=0)
        done = await self.inner.complete(system, user)
        if self.n == 2:
            return Completion('```json\n{"items": [ обрізано', 10, 10)
        return done


def test_retries_on_rate_limit_and_broken_json(make_enricher, catalog, cfg):
    cfg.ai.concurrency = 1
    enr = make_enricher(provider=Flaky())
    products = enr.prepare(catalog.head(10))
    stats = run(enr, products)
    assert stats.retries >= 2
    assert all(r.status in (STATUS_OK, STATUS_REVIEW) for r in enr.results(products))


class DropsOne(Provider):
    """Перша відповідь губить один товар із пачки — як буває з довгими пачками."""

    def __init__(self):
        self.inner = MockProvider(latency=0)
        self.first = True

    async def complete(self, system, user):
        done = await self.inner.complete(system, user)
        if self.first:
            self.first = False
            data = json.loads(done.text)
            data["items"] = data["items"][1:]
            done.text = json.dumps(data, ensure_ascii=False)
        return done


def test_missing_item_is_requested_again(make_enricher, catalog, cfg):
    cfg.ai.concurrency = 1
    enr = make_enricher(provider=DropsOne())
    products = enr.prepare(catalog.head(5))
    run(enr, products)
    assert enr.results(products)[0].status == STATUS_OK


def test_budget_stops_run(make_enricher, catalog, cfg):
    cfg.ai.concurrency = 1
    cfg.ai.batch_size = 5
    cfg.pricing.budget_usd = 0.003
    enr = make_enricher()
    products = enr.prepare(catalog)
    stats = run(enr, products)
    assert "бюджет" in stats.stop_reason
    assert 0 < stats.sent < 40
    assert enr.cost.spent <= 0.003 + 0.002


def test_estimate_counts_only_uncached(make_enricher, catalog):
    enr = make_enricher()
    products = enr.prepare(catalog)
    tin, tout, cost = enr.estimate(products)
    assert tin > 0 and tout > 0 and cost > 0
    run(enr, products)
    assert enr.estimate(products) == (0, 0, 0.0)


def test_duplicate_ids_and_empty_ids(make_enricher, catalog):
    df = catalog.head(3).copy()
    df.loc[1, "Артикул"] = df.loc[0, "Артикул"]
    df.loc[2, "Артикул"] = ""
    ids = [p.id for p in make_enricher().prepare(df)]
    assert len(set(ids)) == 3
    assert ids[2] == "row-4"


def test_missing_columns_explained(make_enricher, catalog):
    with pytest.raises(SystemExit, match="немає колонок"):
        make_enricher().prepare(catalog.drop(columns=["Бренд"]))


@pytest.mark.parametrize(
    "text",
    [
        '{"items": []}',
        'Ось результат:\n```json\n{"items": []}\n```',
    ],
)
def test_parse_json_tolerates_wrapping(text):
    assert parse_json(text) == {"items": []}
