#!/usr/bin/env python3
"""Teste complementar com lotes e nocional hipotéticos, sem consultar conta."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from crypto_lab.data import load_ohlcv
from crypto_lab.engine import FEE, SLIPPAGE, max_drawdown
from crypto_lab.research.reversal_v3 import BTC, V3_WINDOW, candidate


def replay(d, targets, start, end, multiplier, step, minimum):
    cash, qty = 15.0, 0.0
    fee, slip = FEE * multiplier, SLIPPAGE * multiplier
    equity = []
    entries = exits = skips = 0
    previous = 0.0
    orders = targets.shift(1).fillna(0.0)
    for t, row in d.loc[start:end].iterrows():
        w = orders.loc[t]
        if w and not previous and not qty:
            price = row.open * (1 + slip)
            amount = cash * w / row.open
            amount = math.floor(amount / step) * step if step else amount
            if amount * price >= minimum and amount > 0:
                qty = amount
                cash -= qty * price * (1 + fee)
                entries += 1
            else:
                skips += 1
        elif not w and qty:
            value = qty * row.open * (1 - slip)
            if value >= minimum:
                cash += value * (1 - fee)
                qty = 0.0
                exits += 1
            else:
                skips += 1
        previous = w
        equity.append(cash + qty * row.close)
    return {
        "start": start,
        "end": end,
        "cost_factor": multiplier,
        "step_btc": step,
        "minimum": minimum,
        "entries": entries,
        "exits": exits,
        "skips": skips,
        "final_usdt": equity[-1],
        "return_pct": 100 * (equity[-1] / 15 - 1),
        "drawdown_pct": 100 * max_drawdown(pd.Series(equity), 15),
    }


if __name__ == "__main__":
    folder = ROOT / "results" / "reversal_v3"
    folder.mkdir(exist_ok=True, parents=True)
    btc = load_ohlcv(BTC, "1d")
    btc = btc.loc[btc.index < pd.Timestamp.now(tz="UTC").normalize()]
    last = str(btc.index[-1].date())
    targets = candidate({BTC: btc}, "rsi", V3_WINDOW).target
    checks = pd.DataFrame(
        [
            replay(btc, targets, start, end, m, s, n)
            for start, end in [
                ("2025-01-01", last),
                ("2025-01-01", "2025-12-31"),
                ("2026-01-01", last),
            ]
            for m in (1, 2)
            for s, n in [(0, 0), (0.00001, 5)]
        ]
    )
    checks.to_csv(folder / "capital.csv", index=False)
    print(checks.round(5).to_string(index=False))
