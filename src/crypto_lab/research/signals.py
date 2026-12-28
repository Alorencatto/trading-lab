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


def keltner_signal(df: pd.DataFrame, ema_window: int, atr_window: int, band_mult: float, exit_mult: float) -> pd.Series:
    """Entra quando o fechamento rompe a banda superior (EMA + band_mult × ATR).
    Sai quando o fechamento fica abaixo da banda de saída (EMA - exit_mult × ATR);
    exit_mult = 0 equivale a sair abaixo da própria EMA."""
    close = df["close"]
    ema = close.ewm(span=ema_window, adjust=False, min_periods=ema_window).mean()
    atr = atr_wilder(df, atr_window)
    upper = ema + band_mult * atr
    exit_line = ema - exit_mult * atr
    c, u, x = close.to_numpy(), upper.to_numpy(), exit_line.to_numpy()
    out = np.zeros(len(df))
    st = 0
    for i in range(len(df)):
        if np.isnan(u[i]) or np.isnan(x[i]):
            out[i] = 0
            continue
        if st == 0:
            if c[i] > u[i]:
                st = 1
        elif c[i] < x[i]:
            st = 0
        out[i] = st
    return pd.Series(out, index=df.index)


def supertrend_signal(df: pd.DataFrame, atr_window: int, multiplier: float) -> pd.Series:
    """SuperTrend clássico. Tendência +1 (comprado) ou -1 (caixa).
    As bandas finais só usam dados até a vela atual; a virada depende do fechamento de t."""
    hl2 = ((df["high"] + df["low"]) / 2).to_numpy()
    atr = atr_wilder(df, atr_window).to_numpy()
    close = df["close"].to_numpy()
    n = len(df)
    out = np.zeros(n)
    upper = np.full(n, np.nan)
    lower = np.full(n, np.nan)
    trend = 1
    started = False
    for i in range(n):
        if np.isnan(atr[i]):
            continue
        bu = hl2[i] + multiplier * atr[i]
        bl = hl2[i] - multiplier * atr[i]
        if not started:
            upper[i], lower[i] = bu, bl
            trend = 1 if close[i] > bu else -1
            started = True
        else:
            upper[i] = bu if (bu < upper[i - 1] or close[i - 1] > upper[i - 1]) else upper[i - 1]
            lower[i] = bl if (bl > lower[i - 1] or close[i - 1] < lower[i - 1]) else lower[i - 1]
            if trend == -1 and close[i] > upper[i]:
                trend = 1
            elif trend == 1 and close[i] < lower[i]:
                trend = -1
        out[i] = 1.0 if trend == 1 else 0.0
    return pd.Series(out, index=df.index)


def vol_compression_signal(df: pd.DataFrame, bb_window: int, bb_mult: float, squeeze_pct: float,
                          squeeze_lookback: int, squeeze_recent: int) -> pd.Series:
    """Bollinger squeeze: entra quando a largura das bandas esteve, em alguma das
    últimas `squeeze_recent` velas (incluindo a atual), abaixo do percentil
    `squeeze_pct` da largura nas `squeeze_lookback` velas anteriores, E o fechamento
    rompe a banda superior. Sai quando o fechamento fica abaixo da banda média.
    O stop ATR opcional do spec funciona como trailing stop adicional."""
    close = df["close"]
    mid = close.rolling(bb_window, min_periods=bb_window).mean()
    sd = close.rolling(bb_window, min_periods=bb_window).std(ddof=0)
    upper = mid + bb_mult * sd
    width = (2 * bb_mult * sd) / mid
    thresh = width.shift(1).rolling(squeeze_lookback, min_periods=squeeze_lookback).quantile(squeeze_pct / 100)
    squeezed = (width < thresh).fillna(False)
    recent = squeezed.rolling(squeeze_recent, min_periods=1).max().fillna(0) > 0
    c, u, m, rq = close.to_numpy(), upper.to_numpy(), mid.to_numpy(), recent.to_numpy()
    out = np.zeros(len(df))
    st = 0
    for i in range(len(df)):
        if np.isnan(u[i]) or np.isnan(m[i]):
            out[i] = 0
            continue
        if st == 0:
            if rq[i] and c[i] > u[i]:
                st = 1
        elif c[i] < m[i]:
            st = 0
        out[i] = st
    return pd.Series(out, index=df.index)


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
    if spec.signal_type == "keltner_breakout":
        return keltner_signal(df, p["ema_window"], p["atr_window"], p["band_mult"], p["exit_mult"])
    if spec.signal_type == "supertrend":
        return supertrend_signal(df, p["atr_window"], p["multiplier"])
    if spec.signal_type == "vol_compression_breakout":
        return vol_compression_signal(df, p["bb_window"], p["bb_mult"], p["squeeze_pct"],
                                      p["squeeze_lookback"], p["squeeze_recent"])
    raise ValueError(f"sinal base não suportado: {spec.signal_type}")


def _sma_regime_with_hysteresis(close: pd.Series, window: int, buffer: float) -> pd.Series:
    """Filtro de tendência por SMA com histerese opcional (`buffer` em fração, ex.: 0.02 = ±2%).

    Quando `buffer == 0`, equivale exatamente a `close > SMA(window)`.
    Quando `buffer > 0`, só liga acima de `SMA × (1 + buffer)` e só desliga abaixo de `SMA × (1 - buffer)`,
    evitando violinadas quando o preço oscila lateralmente sobre a média longa.
    """
    sma = close.rolling(window, min_periods=window).mean()
    if buffer <= 0.0:
        return (close > sma).fillna(False)
    c = close.to_numpy()
    m = sma.to_numpy()
    up_mult = 1.0 + buffer
    dn_mult = 1.0 - buffer
    out = np.zeros(len(close), dtype=bool)
    ok = False
    for i in range(len(close)):
        if np.isnan(m[i]) or np.isnan(c[i]):
            ok = False
            out[i] = False
            continue
        if not ok and c[i] > m[i] * up_mult:
            ok = True
        elif ok and c[i] < m[i] * dn_mult:
            ok = False
        out[i] = ok
    return pd.Series(out, index=close.index)


def _regime_ok(df: pd.DataFrame, spec: StrategySpec, btc: pd.DataFrame | None) -> pd.Series:
    if spec.regime_filter == "none":
        return pd.Series(True, index=df.index)
    buf = float(getattr(spec, "regime_buffer", 0.0) or 0.0)
    if spec.regime_filter == "asset_sma":
        return _sma_regime_with_hysteresis(df["close"], spec.regime_window, buf)
    if spec.regime_filter == "btc_sma":
        if btc is None:
            raise ValueError("regime btc_sma requer dados de BTC/USDT")
        ok = _sma_regime_with_hysteresis(btc["close"], spec.regime_window, buf)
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
            hh = np.nan
        else:
            was_in_pos = in_pos
            if not in_pos and not blocked and (fresh_entry or prev_base):
                # entra se o sinal está ligado, não estamos bloqueados e o regime permite
                if regime[i]:
                    in_pos = True
                    hh = np.nan  # máximo do stop ATR inicia na vela de entrada (t+1)
            elif not in_pos and not blocked and regime[i]:
                in_pos = True
                hh = np.nan
            if in_pos:
                if not regime[i]:
                    in_pos = False
                    blocked = True
                    hh = np.nan
                elif was_in_pos:
                    hh = high[i] if np.isnan(hh) else max(hh, high[i])
                    if use_stop and not np.isnan(atr[i]) and close[i] < hh - spec.atr_stop_mult * atr[i]:
                        in_pos = False
                        blocked = True
                        hh = np.nan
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
    Top-k por retorno bruto (`dual_momentum`) ou retorno ajustado à volatilidade (`risk_adj_momentum`),
    exigindo sempre momentum absoluto positivo (`ret > 0`)."""
    p = spec.params
    close = pd.DataFrame({s: data[s]["close"].reindex(idx) for s in data})
    ret = close / close.shift(p["lookback"]) - 1.0
    if spec.signal_type == "risk_adj_momentum":
        v_win = p["vol_lookback"]
        vol = close.pct_change().rolling(v_win, min_periods=v_win).std(ddof=1)
        score_df = ret / vol.where(vol > 1e-12)
    else:
        score_df = ret
    sel = pd.DataFrame(0.0, index=idx, columns=close.columns)
    current = pd.Series(0.0, index=close.columns)
    for i, ts in enumerate(idx):
        if ts.weekday() == 6:
            sc = score_df.iloc[i].dropna()
            rt = ret.iloc[i]
            if rt.notna().all() and len(sc) > 0:
                ranked = sc.sort_values(ascending=False, kind="mergesort")
                current = pd.Series(0.0, index=close.columns)
                for sym in ranked.index[: p["top_k"]]:
                    if pd.notna(rt[sym]) and rt[sym] > 0:
                        current[sym] = 1.0
        sel.iloc[i] = current.to_numpy()
    return sel


def _apply_relative_strength_filter(
    states: pd.DataFrame,
    data: dict[str, pd.DataFrame],
    spec: StrategySpec,
    idx: pd.DatetimeIndex,
    btc: pd.DataFrame | None,
) -> tuple[pd.DataFrame, pd.Series]:
    """Filtra altcoins por força relativa contra o BTC (`rs_filter`).

    Retorna `(states_filtrados, extra_btc_slots)`:
    - `beat_btc`: altcoin com retorno em `rs_window` inferior ao do BTC é zerada (fica em caixa).
    - `fallback_btc`: além de zerar a altcoin que perde para o BTC, transfere essa vaga para `BTC/USDT`
      quando o próprio BTC está aprovado pelo filtro de regime da estratégia.
    """
    rs_mode = getattr(spec, "rs_filter", "none") or "none"
    extra_btc_slots = pd.Series(0.0, index=idx)
    if rs_mode == "none" or btc is None:
        return states, extra_btc_slots

    rs_win = int(getattr(spec, "rs_window", 30) or 30)
    btc_aligned = btc.reindex(idx)
    btc_ret = btc_aligned["close"] / btc_aligned["close"].shift(rs_win) - 1.0
    btc_reg_ok = _regime_ok(btc_aligned, spec, btc_aligned)

    filtered = states.copy()
    redirected = pd.Series(0.0, index=idx)
    rs_exit_tol = -0.05  # histerese de 5 pp para evitar giro diário quando retorno ~= retorno do BTC
    b_arr = btc_ret.to_numpy()
    for s in states.columns:
        if s == BTC:
            continue
        asset_close = data[s]["close"].reindex(idx)
        a_arr = (asset_close / asset_close.shift(rs_win) - 1.0).to_numpy()
        beats = np.zeros(len(idx), dtype=bool)
        rs_ok = False
        for i in range(len(idx)):
            if np.isnan(a_arr[i]) or np.isnan(b_arr[i]):
                rs_ok = False
            else:
                diff = a_arr[i] - b_arr[i]
                if not rs_ok and diff >= 0.0:
                    rs_ok = True
                elif rs_ok and diff < rs_exit_tol:
                    rs_ok = False
            beats[i] = rs_ok
        beats_s = pd.Series(beats, index=idx)
        was_on = filtered[s] > 0
        blocked_by_rs = was_on & (~beats_s)
        filtered.loc[blocked_by_rs, s] = 0.0
        if rs_mode == "fallback_btc" and BTC in states.columns:
            redirected = redirected + (blocked_by_rs & btc_reg_ok).astype(float)

    return filtered, redirected


def generate_targets(spec: StrategySpec, data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    symbols = list(data.keys())
    n_assets = len(symbols)
    idx = _common_index(data)
    btc = data.get(BTC)

    if spec.signal_type in ("dual_momentum", "risk_adj_momentum"):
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
                    in_pos, blocked, hh = False, False, np.nan
                else:
                    was_in_pos = in_pos
                    if not in_pos and not blocked and regime[i]:
                        in_pos, hh = True, np.nan  # máximo do stop ATR inicia na vela de entrada (t+1)
                    if in_pos:
                        if not regime[i]:
                            in_pos, blocked, hh = False, True, np.nan
                        elif was_in_pos:
                            hh = high[i] if np.isnan(hh) else max(hh, high[i])
                            if atr is not None and not np.isnan(atr[i]) and close[i] < hh - spec.atr_stop_mult * atr[i]:
                                in_pos, blocked, hh = False, True, np.nan
                out[i] = 1.0 if in_pos else 0.0
            states[s] = out
        slot = 1.0 / min(spec.params["top_k"], n_assets)
    else:
        states = pd.DataFrame(
            {s: asset_position(data[s].reindex(idx), spec, btc.reindex(idx) if btc is not None else None) for s in symbols}
        )
        slot = 1.0 / n_assets

    states, extra_btc_slots = _apply_relative_strength_filter(states, data, spec, idx, btc)
    active = states > 0
    if BTC in active.columns and (extra_btc_slots > 0).any():
        active[BTC] = active[BTC] | (extra_btc_slots > 0)
    weights = pd.DataFrame(0.0, index=idx, columns=symbols)

    if spec.sizing_mode == "equal":
        weights = states.astype(float) * slot
        if BTC in weights.columns and (extra_btc_slots > 0).any():
            weights[BTC] = weights[BTC] + extra_btc_slots * slot
    else:
        vol = pd.DataFrame(
            {s: data[s]["close"].reindex(idx).pct_change().rolling(spec.vol_window, min_periods=spec.vol_window).std(ddof=1)
             for s in symbols}
        )
        inv = (1.0 / vol.where(vol > 0)).where(active)
        slot_units = states.astype(float).copy()
        if BTC in slot_units.columns and (extra_btc_slots > 0).any():
            slot_units[BTC] = slot_units[BTC] + extra_btc_slots
        # Pesos congelados enquanto a contagem de slots ativos por par não muda
        # (evita giro diário por drift da volatilidade).
        prev_key = None
        prev_w = pd.Series(0.0, index=symbols)
        for i in range(len(idx)):
            key = tuple(slot_units.iloc[i].to_numpy())
            if key != prev_key:
                budget = min(1.0, slot * float(slot_units.iloc[i].sum()))
                row = inv.iloc[i] * slot_units.iloc[i]
                if active.iloc[i].any() and inv.iloc[i][active.iloc[i]].notna().all() and row.sum() > 0:
                    w = row.fillna(0.0)
                    w = w / w.sum() * budget
                else:
                    w = slot_units.iloc[i] * slot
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
