"""Hipóteses diárias de reversão em tendência. Não executa ordens."""

from __future__ import annotations

import numpy as np
import pandas as pd

from crypto_lab.research.reversal import BTC, WEIGHT
from crypto_lab.research.signals import atr_wilder
from crypto_lab.strategies import rsi_wilder

FAMILIES = ("rsi", "duas_quedas", "falso_rompimento", "retomada", "canal")
WINDOWS = (20, 50, 100, 200)
V3_WINDOW = 100
V3_THRESHOLD = 15


def candidate(
    core, family, window, *, fast=10, threshold=V3_THRESHOLD, stop_atr=2.5, symbol=BTC
):
    d = core[symbol]
    c = d.close
    trend = c.rolling(window).mean()
    ema = c.ewm(span=fast, adjust=False, min_periods=fast).mean()
    atr = atr_wilder(d)
    low = d.low.shift().rolling(fast).min()
    high = d.high.shift().rolling(2 * fast).max()
    if family == "rsi":
        rsi = rsi_wilder(c, 2)
        setup = rsi < threshold
    elif family == "duas_quedas":
        setup = (c.diff() < 0) & (c.diff().shift() < 0)
    elif family == "falso_rompimento":
        setup = (d.low < low) & (c > low) & (c > d.open)
    elif family == "retomada":
        setup = (c > ema) & (c.shift() <= ema.shift())
    elif family == "canal":
        setup = (c > high) & (c < ema).shift(1).rolling(2 * fast).max().eq(1)
    else:
        raise ValueError(family)
    short = family in ("rsi", "duas_quedas", "falso_rompimento")
    trigger = setup & (c > trend) & atr.notna()
    take = (c > c.rolling(5).mean()) if short else (c < low)
    rows = []
    entry = None
    stop = np.nan
    for i, price in enumerate(c):
        if entry is None:
            stop = np.nan
            action = "Caixa"
            if trigger.iat[i]:
                entry = i
                action = "Entrada"
                stop = price - stop_atr * atr.iat[i]
        else:
            stop = max(stop, price - stop_atr * atr.iat[i])
            action = "Manter posição"
            if price <= stop:
                action = "Saída · stop"
            elif take.iat[i]:
                action = "Saída · média" if short else "Saída · canal"
            elif short and i - entry >= 5:
                action = "Saída · prazo"
            if action.startswith("Saída"):
                entry = None
        rows.append((action, WEIGHT if entry is not None else 0.0, stop))
    out = pd.DataFrame(rows, index=d.index, columns=["action", "target", "stop"])
    if family == "rsi":
        out["rsi"] = rsi
    out["trend"] = trend
    out["setup"] = setup
    return out


def snapshot(core):
    frame = candidate(core, "rsi", V3_WINDOW)
    last = frame.iloc[-1]
    entries = frame.index[frame.action == "Entrada"]
    return {
        "action": last.action,
        "target": float(last.target),
        "last_entry": str(entries[-1].date()) if len(entries) else None,
        "sma100": float(last.trend),
        "close": float(core[BTC].close.iloc[-1]),
        "rsi2": float(last.rsi) if pd.notna(last.rsi) else None,
        "stop": float(last.stop) if pd.notna(last.stop) else None,
        "sma5": float(core[BTC].close.tail(5).mean()),
    }
