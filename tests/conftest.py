from pathlib import Path

import pandas as pd
import pytest

from catalog_ai.cache import ResultCache
from catalog_ai.categories import CategoryTree
from catalog_ai.config import load_config
from catalog_ai.pipeline import Enricher
from catalog_ai.providers.mock import MockProvider

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c.cache.path = tmp_path / "cache.sqlite"
    c.ai.provider = "mock"
    return c


@pytest.fixture
def tree(cfg):
    return CategoryTree.from_file(cfg.categories.file)


@pytest.fixture
def catalog():
    return pd.read_excel(ROOT / "examples" / "products.xlsx", dtype=str, keep_default_na=False)


@pytest.fixture
def make_enricher(cfg, tree):
    def factory(provider=None, cache=None, **kw):
        provider = provider or MockProvider(latency=0)
        cache = cache or ResultCache(cfg.cache.path)
        return Enricher(cfg, tree, provider, cache, log=lambda _: None, backoff_base=0.001, **kw)

    return factory
