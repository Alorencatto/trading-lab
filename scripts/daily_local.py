#!/usr/bin/env python3
"""Atualiza os quatro ledgers de simulação com a mesma vela e cotação spot."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import SYMBOLS, load_ohlcv
from crypto_lab.paper.advisory import generate_advisory_briefing
from crypto_lab.paper.broker import fetch_live_prices
from crypto_lab.paper.radar import PRIMARY
from crypto_lab.paper.reversal import BTC, LEDGER, record_paper
from crypto_lab.paper.lock import LockAlreadyHeldError, file_lock
from crypto_lab.paper.runner import STATE_DIR, PaperTrader, resolve_research_spec


def main():
    if len(sys.argv) != 1:
        raise SystemExit(
            "Uso: .venv/bin/python scripts/daily_local.py (somente simulação local)"
        )
    lock_path = STATE_DIR / "daily_local.lock"
    try:
        with file_lock(lock_path, blocking=False):
            return _run_daily_locked()
    except LockAlreadyHeldError as exc:
        raise SystemExit(str(exc))


def _run_daily_locked():
    os.environ["TELEGRAM_BOT_TOKEN"] = ""
    first = generate_advisory_briefing(
        mode_filter="local", user_capital_usdt=15, refresh=True
    )
    print(first["latest_path"], first["candle"], flush=True)
    data = {s: load_ohlcv(s, "1d") for s in SYMBOLS}
    expected = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=1)
    if (
        "market" not in first["radar"]
        or first["candle"] != str(expected.date())
        or any(d.index[-1] != expected for d in data.values())
    ):
        raise SystemExit("Verifique as velas antes de processar as carteiras.")
    prices = fetch_live_prices(SYMBOLS)
    observed = pd.Timestamp.now(tz="UTC")
    for slug in PRIMARY:
        trader = PaperTrader(mode="local", spec=resolve_research_spec(slug))
        try:
            report = trader.run_cycle(data=data, prices=prices)
            print(
                slug,
                "já processada" if report.already_processed else "processada",
                flush=True,
            )
        finally:
            trader.store.close()
    reversal = record_paper(
        STATE_DIR / LEDGER, first["radar"]["reversal"], prices[BTC], observed
    )
    print("Reversão experimental", reversal["side"], flush=True)
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/paper_report.py"), "--mode", "local"],
        cwd=ROOT,
        check=True,
    )
    final = generate_advisory_briefing(mode_filter="local", user_capital_usdt=15)
    print(final["latest_path"], final["candle"], final["radar"]["status"])
    print(final["latest_path"].with_name("latest_radar.html"))
    return int(bool(final["radar"]["errors"]))


if __name__ == "__main__":
    sys.exit(main())
