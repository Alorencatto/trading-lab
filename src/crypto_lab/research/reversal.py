"""Hipóteses de reversão. Pesquisa independente da carteira v1."""

from __future__ import annotations

import pandas as pd

from crypto_lab.research.signals import atr_wilder

BTC = "BTC/USDT"
WEIGHT = 0.5
V2 = "combinada"

# Nome, limitar queda, invalidar rompimento, antecipar gatilho.
VARIANTS = {
    "v1": (False, False, False),
    "invalidacao": (False, True, False),
    "queda_moderada": (True, False, False),
    "combinada": (True, True, False),
    "recuperacao_ema": (False, True, True),
}


def signals(core, variant="v1", *, limit=0.30, patience=3):
    """Decisões em t. O alvo só pode ser executado a partir da abertura seguinte."""
    moderate, invalidate, early = VARIANTS[variant]
    d = core[BTC]
    prices = pd.DataFrame({s: df.close for s, df in core.items()})
    ema = prices.ewm(span=10, adjust=False, min_periods=10).mean()
    prior_drawdown = (
        (d.close / d.close.rolling(60).max() - 1).shift(1).rolling(10).min()
    )
    resistance = d.high.shift(1) if early else d.high.shift(1).rolling(5).max()
    baseline = d.volume.shift(1).rolling(20).median()
    breadth = (prices > ema).sum(axis=1)
    atr = atr_wilder(d)
    confirmed = (
        (prior_drawdown <= -0.15)
        & (d.close > resistance)
        & (d.close > ema[BTC])
        & (breadth >= 3)
        & (baseline > 0)
        & (d.volume >= baseline)
    )
    if moderate:
        confirmed &= prior_drawdown >= -limit
    if early:
        confirmed &= d.close.shift(1) <= ema[BTC].shift(1)
    rows = []
    entry = None
    stop = None
    for i, (date, close) in enumerate(d.close.items()):
        if entry is not None:
            age = i - entry
            stop = max(stop, close - 2 * atr.iat[i])
            reason = None
            if close <= stop:
                reason = "stop móvel"
            elif close < ema[BTC].iat[i]:
                reason = "perda da EMA10"
            elif invalidate and close <= resistance.iat[entry]:
                reason = "rompimento perdido"
            elif invalidate and age == patience and close <= d.close.iat[entry]:
                reason = "sem progresso"
            elif age >= 15:
                reason = "prazo de 15 dias"
            if reason:
                action = "Saída · " + reason
                entry = None
            else:
                action = "Manter posição"
        elif confirmed.iat[i]:
            entry = i
            stop = close - 2 * atr.iat[i]
            action = "Entrada"
        else:
            stop = None
            action = "Em observação" if prior_drawdown.iat[i] <= -0.15 else "Caixa"
            if moderate and prior_drawdown.iat[i] < -limit:
                action = "Caixa · queda excessiva"
        rows.append((date, action, WEIGHT if entry is not None else 0.0, stop))
    out = pd.DataFrame(rows, columns=["date", "action", "target", "stop"]).set_index(
        "date"
    )
    out["drawdown"] = prior_drawdown
    out["resistance"] = resistance
    out["median_volume"] = baseline
    out["volume"] = d.volume
    out["breadth"] = breadth
    out["ema"] = ema[BTC]
    out["close"] = d.close
    return out
