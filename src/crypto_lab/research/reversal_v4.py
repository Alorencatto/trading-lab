"""Reversão de curto prazo com seleção de um único ativo spot."""

from __future__ import annotations

import numpy as np
import pandas as pd

from crypto_lab.research.reversal import BTC, WEIGHT
from crypto_lab.research.reversal_v3 import V3_THRESHOLD, V3_WINDOW
from crypto_lab.research.signals import atr_wilder
from crypto_lab.strategies import rsi_wilder

UNIVERSE = (BTC, "ETH/USDT", "BNB/USDT")
FILTERS = frozenset(("forca", "volume", "regime"))


def features(core, lookback=30):
    index = core[BTC].index
    if not index.equals(pd.date_range(index[0], index[-1], freq="D")):
        raise ValueError("Velas diárias descontínuas.")
    out = {}
    for sym in UNIVERSE:
        d = core[sym]
        if not d.index.equals(index):
            raise ValueError(f"Datas divergentes em {sym}.")
        c = d.close
        median = d.volume.shift().rolling(20).median()
        out[sym] = pd.DataFrame(
            {
                "close": c,
                "trend": c.rolling(V3_WINDOW).mean(),
                "rsi": rsi_wilder(c, 2),
                "strength": c.pct_change(lookback, fill_method=None),
                "volume_ratio": d.volume / median.where(median > 0),
                "atr": atr_wilder(d),
                "mean5": c.rolling(5).mean(),
            }
        )
    ranks = pd.DataFrame({s: f.strength for s, f in out.items()}).rank(
        axis=1, ascending=False, method="first"
    )
    breadth = sum((f.close > f.trend).astype(int) for f in out.values())
    for sym, f in out.items():
        f["rank"] = ranks[sym]
        f["breadth"] = breadth
        f["base"] = (f.close > f.trend) & (f.rsi < V3_THRESHOLD) & f.atr.notna()
        f["forca"] = f["rank"] <= 2
        f["volume"] = f.volume_ratio.between(0.5, 1.5)
        f["regime"] = breadth >= 2
    return out


def portfolio(inputs, filters=FILTERS):
    """Só compara forças na entrada. Mudança de líder não gira a carteira."""
    if not set(filters) <= FILTERS:
        raise ValueError("Filtro desconhecido")
    index = inputs[BTC].index
    scores = {}
    for sym, f in inputs.items():
        eligible = f["base"] & f[sorted(filters)].all(axis=1)
        # Sem força relativa, prioriza o ativo mais sobrevendido.
        score = f["rank"] if "forca" in filters else f.rsi
        scores[sym] = score.where(eligible, np.inf)
    values = pd.DataFrame(scores, columns=UNIVERSE).to_numpy()
    weights = pd.DataFrame(0.0, index=index, columns=UNIVERSE)
    held = None
    rows = []
    for i, row in enumerate(values):
        if held is None:
            stop = None
            action = "Caixa"
            if np.isfinite(row).any():
                held = UNIVERSE[int(row.argmin())]
                f = inputs[held]
                entry = i
                stop = f.close.iat[i] - 2.5 * f.atr.iat[i]
                action = "Entrada"
            asset = held
        else:
            asset = held
            close = f.close.iat[i]
            stop = max(stop, close - 2.5 * f.atr.iat[i])
            action = "Manter posição"
            if close <= stop:
                action = "Saída · stop"
            elif close > f.mean5.iat[i]:
                action = "Saída · média"
            elif i - entry >= 5:
                action = "Saída · prazo"
            if action.startswith("Saída"):
                held = None
        if held:
            weights.iat[i, UNIVERSE.index(held)] = WEIGHT
        rows.append((action, asset, stop))
    return weights, pd.DataFrame(rows, index=index, columns=["action", "asset", "stop"])


def snapshot(core):
    inputs = features(core)
    weights, events = portfolio(inputs)
    event = events.iloc[-1]
    entries = events.index[events.action == "Entrada"]

    def value(x):
        return float(x) if pd.notna(x) else None

    return {
        "action": event.action,
        "asset": event.asset,
        "target": float(weights.iloc[-1].sum()),
        "stop": value(event.stop),
        "breadth": int(inputs[BTC].breadth.iloc[-1]),
        "last_entry": str(entries[-1].date()) if len(entries) else None,
        "assets": [
            {
                "symbol": s,
                "above": bool(f.close.iloc[-1] > f.trend.iloc[-1]),
                "rsi": value(f.rsi.iloc[-1]),
                "strength": value(f.strength.iloc[-1]),
                "volume": value(f.volume_ratio.iloc[-1]),
                "eligible": bool(f.iloc[-1][["base", *sorted(FILTERS)]].all()),
            }
            for s, f in inputs.items()
        ],
    }
