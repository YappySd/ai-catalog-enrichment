"""SQLite-кеш результатів. Він же — точка відновлення після збою.

Кожен товар зберігається одразу після перевірки, тому впалий або перерваний запуск
продовжується з того місця, де зупинився, і вже оплачені товари не оплачуються вдруге.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from .schema import STATUS_REVIEW, ItemResult


class ResultCache:
    def __init__(self, path: str | Path):
        path = Path(path)
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS results (
                   key TEXT PRIMARY KEY,
                   item_id TEXT NOT NULL,
                   status TEXT NOT NULL,
                   data TEXT NOT NULL,
                   created_at REAL NOT NULL)"""
        )
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS runs (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   started_at REAL, provider TEXT, model TEXT, items INTEGER,
                   input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL)"""
        )
        self.db.commit()

    def get(self, key: str) -> ItemResult | None:
        row = self.db.execute("SELECT data FROM results WHERE key = ?", (key,)).fetchone()
        return ItemResult.model_validate_json(row[0]) if row else None

    def put(self, key: str, result: ItemResult) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO results VALUES (?, ?, ?, ?, ?)",
            (key, result.id, result.status, result.model_dump_json(), time.time()),
        )
        self.db.commit()

    def drop_review(self, keys: list[str]) -> int:
        """Видаляє позначені «перевірити», щоб обробити їх заново."""
        cur = self.db.executemany(
            "DELETE FROM results WHERE key = ? AND status = ?",
            [(k, STATUS_REVIEW) for k in keys],
        )
        self.db.commit()
        return cur.rowcount

    def log_run(self, provider: str, model: str, items: int, tin: int, tout: int, cost: float):
        self.db.execute(
            "INSERT INTO runs (started_at, provider, model, items, input_tokens, output_tokens,"
            " cost_usd) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (time.time(), provider, model, items, tin, tout, cost),
        )
        self.db.commit()

    def total_spent(self) -> float:
        row = self.db.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM runs").fetchone()
        return float(row[0])

    def close(self) -> None:
        self.db.close()
