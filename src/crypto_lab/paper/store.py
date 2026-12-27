"""Estado persistente do paper trading (SQLite)."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS positions (
    symbol TEXT PRIMARY KEY,
    qty REAL NOT NULL,
    cost_basis REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    candle_open_utc TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    qty REAL NOT NULL,
    ref_price REAL NOT NULL,
    fill_price REAL NOT NULL,
    gross REAL NOT NULL,
    fee REAL NOT NULL,
    cash_after REAL NOT NULL,
    mode TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS equity_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    candle_open_utc TEXT NOT NULL,
    cash REAL NOT NULL,
    positions_value REAL NOT NULL,
    equity REAL NOT NULL,
    peak_equity REAL NOT NULL,
    drawdown REAL NOT NULL,
    kill_switch INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS processed_candles (
    candle_open_utc TEXT PRIMARY KEY,
    processed_at_utc TEXT NOT NULL,
    action TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS target_weights (
    symbol TEXT PRIMARY KEY,
    weight REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL
);
"""


def utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


class PaperStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---- meta ----
    def get(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set(self, key: str, value) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )

    def get_float(self, key: str, default: float = 0.0) -> float:
        v = self.get(key)
        return float(v) if v is not None else default

    @property
    def initialized(self) -> bool:
        return self.get("initialized") == "1"

    def initialize(self, capital: float, strategy: str, mode: str, max_drawdown: float, symbols: list[str]) -> None:
        with self.conn:
            self.set("initialized", "1")
            self.set("initial_capital", capital)
            self.set("cash", capital)
            self.set("peak_equity", capital)
            self.set("kill_switch", "0")
            self.set("strategy", strategy)
            self.set("mode", mode)
            self.set("max_drawdown", max_drawdown)
            self.set("created_at_utc", utc_now_str())
            for s in symbols:
                self.conn.execute(
                    "INSERT OR REPLACE INTO positions(symbol, qty, cost_basis) VALUES(?, 0, 0)", (s,)
                )
                self.conn.execute(
                    "INSERT OR REPLACE INTO target_weights(symbol, weight) VALUES(?, 0)", (s,)
                )

    def reset(self) -> None:
        with self.conn:
            for t in ("meta", "positions", "orders", "equity_snapshots", "processed_candles", "target_weights", "events"):
                self.conn.execute(f"DELETE FROM {t}")

    # ---- positions / targets ----
    def positions(self) -> dict[str, dict]:
        rows = self.conn.execute("SELECT symbol, qty, cost_basis FROM positions").fetchall()
        return {r["symbol"]: {"qty": float(r["qty"]), "cost_basis": float(r["cost_basis"])} for r in rows}

    def set_position(self, symbol: str, qty: float, cost_basis: float) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO positions(symbol, qty, cost_basis) VALUES(?, ?, ?)",
            (symbol, qty, cost_basis),
        )

    def targets(self) -> dict[str, float]:
        rows = self.conn.execute("SELECT symbol, weight FROM target_weights").fetchall()
        return {r["symbol"]: float(r["weight"]) for r in rows}

    def set_target(self, symbol: str, weight: float) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO target_weights(symbol, weight) VALUES(?, ?)", (symbol, weight)
        )

    # ---- processed candles ----
    def is_processed(self, candle_open_utc: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM processed_candles WHERE candle_open_utc = ?", (candle_open_utc,)
        ).fetchone()
        return row is not None

    def last_processed(self) -> str | None:
        row = self.conn.execute(
            "SELECT candle_open_utc FROM processed_candles ORDER BY candle_open_utc DESC LIMIT 1"
        ).fetchone()
        return row["candle_open_utc"] if row else None

    def mark_processed(self, candle_open_utc: str, action: str) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO processed_candles(candle_open_utc, processed_at_utc, action) VALUES(?, ?, ?)",
            (candle_open_utc, utc_now_str(), action),
        )

    # ---- orders / snapshots / events ----
    def add_order(self, **kw) -> None:
        cols = ["ts_utc", "candle_open_utc", "symbol", "side", "qty", "ref_price", "fill_price", "gross", "fee", "cash_after", "mode", "note"]
        kw.setdefault("ts_utc", utc_now_str())
        self.conn.execute(
            f"INSERT INTO orders({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})",
            [kw.get(c) for c in cols],
        )

    def orders(self, limit: int | None = None) -> list[dict]:
        q = "SELECT * FROM orders ORDER BY id DESC"
        if limit:
            q += f" LIMIT {int(limit)}"
        return [dict(r) for r in self.conn.execute(q).fetchall()]

    def order_count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"])

    def add_snapshot(self, candle_open_utc: str, cash: float, positions_value: float, equity: float,
                     peak: float, drawdown: float, kill: bool) -> None:
        self.conn.execute(
            "INSERT INTO equity_snapshots(ts_utc, candle_open_utc, cash, positions_value, equity, peak_equity, drawdown, kill_switch)"
            " VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (utc_now_str(), candle_open_utc, cash, positions_value, equity, peak, drawdown, int(kill)),
        )

    def snapshots(self, limit: int | None = None) -> list[dict]:
        q = "SELECT * FROM equity_snapshots ORDER BY id DESC"
        if limit:
            q += f" LIMIT {int(limit)}"
        return [dict(r) for r in self.conn.execute(q).fetchall()]

    def add_event(self, kind: str, message: str) -> None:
        self.conn.execute(
            "INSERT INTO events(ts_utc, kind, message) VALUES(?, ?, ?)", (utc_now_str(), kind, message)
        )

    def events(self, limit: int = 10) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()]

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
