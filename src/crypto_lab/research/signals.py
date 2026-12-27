"""Converte um StrategySpec em pesos-alvo por vela (decididos no fechamento).

Todas as regras usam apenas dados até o fechamento da vela `t`. O motor
executa os pesos na abertura de `t+1`, então não há look-ahead.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from crypto_lab.research.dsl import StrategySpec
from crypto_lab.strategies import donchian_signal, rsi_wilder

BTC = "BTC/USDT"


def atr_wilder(df: pd.DataFrame, window: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False, min_periods=window).mean()


def _base_state(df: pd.DataFrame, spec: StrategySpec) -> pd.Series:
    p = spec.params
    close = df["close"]
    if spec.signal_type == "donchian":
        return donchian_signal(df, p["entry_window"], p["exit_window"])
    if spec.signal_type == "ema_cross":
        fast = close.ewm(span=p["fast"], adjust=False, min_periods=p["fast"]).mean()
        slow = close.ewm(span=p["slow"], adjust=False, min_periods=p["slow"]).mean()
        state = (fast > slow) & slow.notna()
        return state.astype(float)
    if spec.signal_type == "rsi_reversion":
        r = rsi_wilder(close, p["rsi_period"])
        out = np.zeros(len(df))
        st = 0
        rv = r.to_numpy()
        for i in range(len(df)):
            if np.isnan(rv[i]):
                out[i] = 0
                continue
            if st == 0 and rv[i] < p["entry_rsi"]:
                st = 1
            elif st == 1 and rv[i] > p["exit_rsi"]:
                st = 0
            out[i] = st
        return pd.Series(out, index=df.index)
    raise ValueError(f"sinal base não suportado: {spec.signal_type}")


def _regime_ok(df: pd.DataFrame, spec: StrategySpec, btc: pd.DataFrame | None) -> pd.Series:
    if spec.regime_filter == "none":
        return pd.Series(True, index=df.index)
    if spec.regime_filter == "asset_sma":
        sma = df["close"].rolling(spec.regime_window, min_periods=spec.regime_window).mean()
        return (df["close"] > sma).fillna(False)
    if spec.regime_filter == "btc_sma":
        if btc is None:
            raise ValueError("regime btc_sma requer dados de BTC/USDT")
        sma = btc["close"].rolling(spec.regime_window, min_periods=spec.regime_window).mean()
        ok = (btc["close"] > sma).fillna(False)
        return ok.reindex(df.index).fillna(False).astype(bool)
    raise ValueError(spec.regime_filter)


def asset_position(df: pd.DataFrame, spec: StrategySpec, btc: pd.DataFrame | None = None) -> pd.Series:
    """Estado 0/1 por ativo, com filtro de regime e stop ATR (chandelier).

    Stop ATR: durante uma posição, acompanha a máxima desde a entrada.
    Se o fechamento de `t` ficar abaixo de (máxima desde a entrada - mult × ATR_t),
    a posição é zerada no fechamento de `t` (execução na abertura de `t+1`).
    Após um stop, só reentra quando o sinal base desligar e ligar de novo.
    """
    base = _base_state(df, spec).to_numpy() > 0
    regime = _regime_ok(df, spec, btc).to_numpy()
    close = df["close"].to_numpy()
    high = df["high"].to_numpy()
    use_stop = spec.atr_stop_mult is not None
    atr = atr_wilder(df, spec.atr_window).to_numpy() if use_stop else None

    n = len(df)
    out = np.zeros(n)
    in_pos = False
    blocked = False  # parado pelo stop ou pelo regime; espera novo ciclo do sinal base
    hh = np.nan
    prev_base = False
    for i in range(n):
        b = bool(base[i])
        fresh_entry = b and not prev_base
        if not b:
            in_pos = False
            blocked = False
        else:
            if not in_pos and not blocked and (fresh_entry or prev_base):
                # entra se o sinal está ligado, não estamos bloqueados e o regime permite
                if regime[i]:
                    in_pos = True
                    hh = high[i]
            elif not in_pos and not blocked and regime[i]:
                in_pos = True
                hh = high[i]
            if in_pos:
                hh = max(hh, high[i])
                if not regime[i]:
                    in_pos = False
                    blocked = True
                elif use_stop and not np.isnan(atr[i]) and close[i] < hh - spec.atr_stop_mult * atr[i]:
                    in_pos = False
                    blocked = True
        out[i] = 1.0 if in_pos else 0.0
        prev_base = b
    return pd.Series(out, index=df.index)


def _common_index(data: dict[str, pd.DataFrame]) -> pd.DatetimeIndex:
    idx = None
    for df in data.values():
        idx = df.index if idx is None else idx.intersection(df.index)
    return idx


def _dual_momentum_selection(data: dict[str, pd.DataFrame], spec: StrategySpec, idx) -> pd.DataFrame:
    """Seleção semanal: decisão no fechamento de domingo, vale a partir da segunda.
    Top-k por retorno do lookback, exigindo momentum absoluto positivo."""
    p = spec.params
    close = pd.DataFrame({s: data[s]["close"].reindex(idx) for s in data})
    mom = close / close.shift(p["lookback"]) - 1
    sel = pd.DataFrame(0.0, index=idx, columns=close.columns)
    current = pd.Series(0.0, index=close.columns)
    for i, ts in enumerate(idx):
        if ts.weekday() == 6:
            m = mom.iloc[i].dropna()
            if len(m) == close.shape[1]:
                ranked = m.sort_values(ascending=False, kind="mergesort")
                current = pd.Series(0.0, index=close.columns)
                for sym in ranked.index[: p["top_k"]]:
                    if ranked[sym] > 0:
                        current[sym] = 1.0
        sel.iloc[i] = current.to_numpy()
    return sel


def generate_targets(spec: StrategySpec, data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    symbols = list(data.keys())
    n_assets = len(symbols)
    idx = _common_index(data)
    btc = data.get(BTC)

    if spec.signal_type == "dual_momentum":
        states = _dual_momentum_selection(data, spec, idx)
        # Regime e stop aplicados por ativo sobre a seleção.
        for s in symbols:
            df = data[s].reindex(idx)
            regime = _regime_ok(df, spec, btc.reindex(idx) if btc is not None else None).to_numpy()
            sel = states[s].to_numpy() > 0
            close = df["close"].to_numpy()
            high = df["high"].to_numpy()
            atr = atr_wilder(df, spec.atr_window).to_numpy() if spec.atr_stop_mult is not None else None
            out = np.zeros(len(idx))
            in_pos = False
            blocked = False
            hh = np.nan
            for i in range(len(idx)):
                if not sel[i]:
                    in_pos, blocked = False, False
                else:
                    if not in_pos and not blocked and regime[i]:
                        in_pos, hh = True, high[i]
                    if in_pos:
                        hh = max(hh, high[i])
                        if not regime[i]:
                            in_pos, blocked = False, True
                        elif atr is not None and not np.isnan(atr[i]) and close[i] < hh - spec.atr_stop_mult * atr[i]:
                            in_pos, blocked = False, True
                out[i] = 1.0 if in_pos else 0.0
            states[s] = out
        slot = 1.0 / spec.params["top_k"]
    else:
        states = pd.DataFrame(
            {s: asset_position(data[s].reindex(idx), spec, btc.reindex(idx) if btc is not None else None) for s in symbols}
        )
        slot = 1.0 / n_assets

    active = states > 0
    weights = pd.DataFrame(0.0, index=idx, columns=symbols)

    if spec.sizing_mode == "equal":
        weights = active.astype(float) * slot
    else:
        vol = pd.DataFrame(
            {s: data[s]["close"].reindex(idx).pct_change().rolling(spec.vol_window, min_periods=spec.vol_window).std(ddof=1)
             for s in symbols}
        )
        inv = (1.0 / vol.where(vol > 0)).where(active)
        # Pesos congelados enquanto o conjunto de ativos ativos não muda
        # (evita giro diário por drift da volatilidade).
        prev_key = None
        prev_w = pd.Series(0.0, index=symbols)
        for i in range(len(idx)):
            key = tuple(active.iloc[i].to_numpy())
            if key != prev_key:
                budget = slot * int(active.iloc[i].sum())
                row = inv.iloc[i]
                if active.iloc[i].any() and row[active.iloc[i]].notna().all():
                    w = row.fillna(0.0)
                    w = w / w.sum() * budget
                else:
                    w = active.iloc[i].astype(float) * slot
                prev_w = w.reindex(symbols).fillna(0.0)
                prev_key = key
            weights.iloc[i] = prev_w.to_numpy()

    if spec.target_vol is not None:
        vol_ann = pd.DataFrame(
            {s: data[s]["close"].reindex(idx).pct_change().rolling(spec.vol_window, min_periods=spec.vol_window).std(ddof=1)
             * np.sqrt(365) for s in symbols}
        )
        # Estimativa conservadora: soma ponderada das vols (correlação = 1).
        port_vol = (weights * vol_ann.fillna(0.0)).sum(axis=1)
        scale = (spec.target_vol / port_vol.where(port_vol > 0)).clip(upper=1.0).fillna(1.0)
        # Aplica a escala apenas quando o conjunto ativo muda, mantendo pesos em degraus.
        scaled = weights.copy()
        prev_key = None
        cur_scale = 1.0
        for i in range(len(idx)):
            key = tuple(np.round(weights.iloc[i].to_numpy(), 10))
            if key != prev_key:
                cur_scale = float(scale.iloc[i])
                prev_key = key
            scaled.iloc[i] = weights.iloc[i] * cur_scale
        weights = scaled

    weights = weights.clip(lower=0.0)
    total = weights.sum(axis=1)
    over = total > 1.0
    if over.any():
        weights.loc[over] = weights.loc[over].div(total[over], axis=0)
    return weights.fillna(0.0)
