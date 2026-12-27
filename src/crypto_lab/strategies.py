"""Estratégias baseline (regras determinísticas, sem IA).

Cada função devolve um DataFrame de pesos-alvo decididos no FECHAMENTO de
cada vela. O motor executa esses pesos na abertura da vela seguinte.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"]


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window, min_periods=window).mean()


def rsi_wilder(close: pd.Series, period: int = 14) -> pd.Series:
    """RSI de Wilder (suavização exponencial com alpha = 1/period)."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss
    rsi = 100 - 100 / (1 + rs)
    rsi = rsi.where(avg_loss != 0, 100.0)
    rsi[avg_gain.isna() | avg_loss.isna()] = np.nan
    return rsi


def donchian_signal(
    df: pd.DataFrame,
    entry_window: int = 20,
    exit_window: int = 10,
    *,
    allow_long: pd.Series | None = None,
) -> pd.Series:
    """Posição Donchian com canais anteriores e filtro opcional de permanência."""
    upper = df["high"].shift(1).rolling(entry_window, min_periods=entry_window).max()
    lower = df["low"].shift(1).rolling(exit_window, min_periods=exit_window).min()
    pos = np.zeros(len(df))
    state = 0
    close = df["close"].to_numpy()
    up = upper.to_numpy()
    lo = lower.to_numpy()
    allowed = np.ones(len(df), dtype=bool)
    if allow_long is not None:
        allowed = allow_long.reindex(df.index, fill_value=False).to_numpy(dtype=bool, na_value=False)
    for i in range(len(df)):
        if not allowed[i]:
            state = 0
        elif state == 0:
            if not np.isnan(up[i]) and close[i] > up[i]:
                state = 1
        else:
            if not np.isnan(lo[i]) and close[i] < lo[i]:
                state = 0
        pos[i] = state
    return pd.Series(pos, index=df.index)


def mean_reversion_signal(df: pd.DataFrame, sma_window: int = 200, rsi_period: int = 14,
                          rsi_entry: float = 35.0, rsi_exit: float = 55.0) -> pd.Series:
    close = df["close"]
    ma = sma(close, sma_window)
    r = rsi_wilder(close, rsi_period)
    pos = np.zeros(len(df))
    state = 0
    c = close.to_numpy()
    m = ma.to_numpy()
    rv = r.to_numpy()
    for i in range(len(df)):
        if np.isnan(m[i]) or np.isnan(rv[i]):
            pos[i] = 0
            continue
        if state == 0:
            if c[i] > m[i] and rv[i] < rsi_entry:
                state = 1
        else:
            if rv[i] > rsi_exit or c[i] < m[i]:
                state = 0
        pos[i] = state
    return pd.Series(pos, index=df.index)


def _common_index(data: dict[str, pd.DataFrame]) -> pd.DatetimeIndex:
    idx = None
    for df in data.values():
        idx = df.index if idx is None else idx.intersection(df.index)
    return idx


def sleeve_portfolio(signals: dict[str, pd.Series]) -> pd.DataFrame:
    """Cada ativo recebe uma fatia fixa de 1/N do capital; se o sinal estiver
    desligado, a fatia fica em USDT (não é redistribuída)."""
    n = len(signals)
    idx = None
    for s in signals.values():
        idx = s.index if idx is None else idx.intersection(s.index)
    out = pd.DataFrame({sym: sig.reindex(idx).fillna(0.0) / n for sym, sig in signals.items()})
    return out


def donchian_targets(data: dict[str, pd.DataFrame], symbols: list[str] | None = None) -> pd.DataFrame:
    symbols = symbols or list(data.keys())
    sigs = {s: donchian_signal(data[s]) for s in symbols}
    if len(symbols) == 1:
        return pd.DataFrame({symbols[0]: sigs[symbols[0]]})
    return sleeve_portfolio(sigs)


def mean_reversion_targets(data: dict[str, pd.DataFrame], symbols: list[str] | None = None) -> pd.DataFrame:
    symbols = symbols or list(data.keys())
    sigs = {s: mean_reversion_signal(data[s]) for s in symbols}
    if len(symbols) == 1:
        return pd.DataFrame({symbols[0]: sigs[symbols[0]]})
    return sleeve_portfolio(sigs)


def momentum_rotation_targets(
    data: dict[str, pd.DataFrame],
    symbols: list[str] | None = None,
    lookback: int = 30,
    top_n: int = 2,
    sma_window: int = 200,
    slot_weight: float = 0.5,
) -> pd.DataFrame:
    """Rotação semanal de momentum.

    A decisão é tomada no fechamento de domingo (UTC) e executada na abertura
    de segunda-feira. Ranking por retorno de `lookback` dias / volatilidade
    realizada (desvio-padrão dos retornos diários) de `lookback` dias.
    Os `top_n` melhores recebem `slot_weight` cada, somente se estiverem
    acima da SMA de `sma_window` dias; caso contrário a vaga fica em USDT.
    """
    symbols = symbols or list(data.keys())
    idx = _common_index({s: data[s] for s in symbols})
    close = pd.DataFrame({s: data[s]["close"].reindex(idx) for s in symbols})
    ret = close.pct_change()
    mom = close / close.shift(lookback) - 1
    vol = ret.rolling(lookback, min_periods=lookback).std(ddof=1)
    score = mom / vol.replace(0, np.nan)
    ma = close.rolling(sma_window, min_periods=sma_window).mean()

    weights = pd.DataFrame(0.0, index=idx, columns=symbols)
    current = pd.Series(0.0, index=symbols)
    for i, ts in enumerate(idx):
        if ts.weekday() == 6:  # domingo: decide para a abertura de segunda
            sc = score.iloc[i].dropna()
            if len(sc) == len(symbols) and not ma.iloc[i].isna().any():
                ranked = sc.sort_values(ascending=False, kind="mergesort")
                current = pd.Series(0.0, index=symbols)
                for sym in ranked.index[:top_n]:
                    if close.iloc[i][sym] > ma.iloc[i][sym]:
                        current[sym] = slot_weight
        weights.iloc[i] = current.to_numpy()
    return weights


def buy_and_hold_targets(df: pd.DataFrame, symbol: str = "BTC/USDT") -> pd.DataFrame:
    """Sempre 100% comprado: a compra ocorre na primeira abertura do período."""
    return pd.DataFrame({symbol: np.ones(len(df))}, index=df.index)
