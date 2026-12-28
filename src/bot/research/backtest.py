"""Walk-forward research for unlevered, long-only spot instruments.

All signals are calculated from completed bars and executed at the following
bar's open. Volume limits use the preceding completed bar, not future volume.
This deliberately is a research simulator, not an execution or tax model.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .catalog import STRATEGIES

FEE_BPS = 10.0                    # taker per side
SLIPPAGE_REGULAR_BPS = 5.0        # per side, on top of half-spread
SLIPPAGE_OUTSIDE_BPS = 10.0
MAX_PARTICIPATION = 0.01          # previous completed bar's base volume
GAP_STRESS_BPS = 50.0             # adverse additional move at session boundaries


def _sessions(index):
    """Labels for UTC candle opens, using New York wall-clock time and DST."""
    local = index.tz_convert("America/New_York")
    minute = np.asarray(local.hour * 60 + local.minute)
    weekday = np.asarray(local.dayofweek < 5)
    regular = weekday & (minute >= 570) & (minute < 960)
    labels = np.full(len(index), "fora", dtype=object)
    labels[regular] = "regular"
    labels[regular & (minute < 600)] = "abertura"
    labels[regular & (minute >= 930)] = "fechamento"
    boundaries = weekday & ((minute == 570) | (minute == 960))
    return labels, boundaries


def _empty_metrics():
    return dict.fromkeys(("return_pct", "drawdown_pct", "sharpe", "sortino", "win_pct",
                          "profit_factor", "hours", "trades", "cost_pct"))


def _number(value, fallback):
    try:
        result = float(value)
        return result if math.isfinite(result) else fallback
    except (TypeError, ValueError):
        return fallback


def _prepare(data, timeframe):
    """Normalize each symbol independently and retain explicit data gaps."""
    frames, warnings = {}, []
    delta = pd.Timedelta("15min" if timeframe == "15m" else "1d")
    for symbol, item in sorted(data.items()):
        frame = item.get(timeframe)
        if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
            warnings.append("%s: sem candles %s" % (symbol, timeframe))
            continue
        required = ["open", "high", "low", "close", "volume"]
        if any(column not in frame for column in required):
            warnings.append("%s: colunas OHLCV ausentes em %s" % (symbol, timeframe))
            continue
        frame = frame[required].copy()
        try:
            frame.index = pd.to_datetime(frame.index, utc=True)
        except (TypeError, ValueError):
            warnings.append("%s: datas inválidas em %s" % (symbol, timeframe))
            continue
        frame = frame[~frame.index.isna()].sort_index()
        if frame.index.has_duplicates:
            warnings.append("%s: candles duplicados removidos em %s" % (symbol, timeframe))
            frame = frame[~frame.index.duplicated(keep="last")]
        frame = frame.apply(pd.to_numeric, errors="coerce")
        valid = (frame.notna().all(axis=1) & (frame[["open", "high", "low", "close"]] > 0).all(axis=1)
                 & (frame.volume >= 0) & (frame.high >= frame.low)
                 & (frame.high >= frame[["open", "close"]].max(axis=1))
                 & (frame.low <= frame[["open", "close"]].min(axis=1)))
        if not valid.all():
            warnings.append("%s: %d candles inválidos removidos em %s" % (symbol, int((~valid).sum()), timeframe))
            frame = frame.loc[valid]
        if frame.empty:
            continue
        # A timestamp off the candle grid must not become a fabricated next open.
        on_grid = frame.index == frame.index.floor(delta)
        if not on_grid.all():
            warnings.append("%s: %d candles fora da grade em %s" % (symbol, int((~on_grid).sum()), timeframe))
            frame = frame.loc[on_grid]
        if frame.empty:
            continue
        expected = pd.date_range(frame.index[0], frame.index[-1], freq=delta)
        missing = len(expected.difference(frame.index))
        if missing:
            warnings.append("%s: %d intervalos sem candle em %s; ordens não atravessam lacunas" %
                            (symbol, missing, timeframe))
        frames[symbol] = frame
    if not frames:
        return None, warnings
    # Keep only intervals observed by at least one symbol. A symbol-specific
    # missing bar remains NaN and cannot manufacture a price or fill.
    index = pd.DatetimeIndex(sorted(set().union(*(set(f.index) for f in frames.values()))))
    symbols = list(frames)
    arrays = {col: np.column_stack([frames[s].reindex(index)[col].to_numpy(dtype=float) for s in symbols])
              for col in ("open", "high", "low", "close", "volume")}
    filters = []
    for symbol in symbols:
        item = data[symbol]
        step = _number(item.get("step"), 0.0)
        min_qty = max(0.0, _number(item.get("min_qty"), 0.0))
        max_qty = _number(item.get("max_qty"), float("inf"))
        min_notional = max(0.0, _number(item.get("min_notional"), 0.0))
        spread = _number(item.get("spread_bps"), 10.0)
        if step <= 0:
            warnings.append("%s: passo de quantidade ausente/inválido; ordens bloqueadas" % symbol)
        if max_qty <= 0:
            warnings.append("%s: quantidade máxima inválida; ordens bloqueadas" % symbol)
        if not math.isfinite(_number(item.get("spread_bps"), float("nan"))):
            warnings.append("%s: spread ausente; assumidos 10 bps" % symbol)
        if spread < 0:
            warnings.append("%s: spread negativo; ordens bloqueadas" % symbol)
        funding = item.get("funding")
        if funding is not None and len(funding):
            warnings.append("%s: funding ignorado: simulação é spot, não futuros" % symbol)
        filters.append((step, min_qty, max_qty, min_notional, spread))
    sessions, boundaries = _sessions(index)
    return {"index": index, "symbols": symbols, "arrays": arrays,
            "filters": filters, "timeframe": timeframe, "delta": delta,
            "sessions": sessions, "boundaries": boundaries}, warnings


def _signals(market, key, params):
    """Return desired holdings immediately after each candle closes."""
    index, arrays, symbols = market["index"], market["arrays"], market["symbols"]
    close = pd.DataFrame(arrays["close"], index=index, columns=symbols)
    high = pd.DataFrame(arrays["high"], index=index, columns=symbols)
    low = pd.DataFrame(arrays["low"], index=index, columns=symbols)
    result = np.full(close.shape, np.nan)
    if key == "rotation":
        score = close.pct_change(params["lookback"], fill_method=None)
        trend = close.rolling(20, min_periods=20).mean()
        ranks = score.where(close > trend).to_numpy()
        current = None
        for i in range(len(index)):
            valid = np.isfinite(ranks[i]) & np.isfinite(close.iloc[i].to_numpy())
            result[i, np.isfinite(close.iloc[i].to_numpy())] = 0
            if np.isfinite(score.iloc[i].to_numpy()).sum() < 2 or not valid.any():
                current = None
                continue
            top = int(np.nanargmax(np.where(valid, ranks[i], np.nan)))
            if ranks[i, top] <= 0:
                current = None
            elif current is None or not valid[current] or ranks[i, current] <= 0:
                current = top
            elif top != current and ranks[i, top] > ranks[i, current] + params["band"]:
                current = top
            if current is not None:
                result[i, current] = 1
        return result
    if key == "vwap":
        local = index.tz_convert("America/New_York")
        minute = np.asarray(local.hour * 60 + local.minute)
        weekday = np.asarray(local.dayofweek < 5)
        session = weekday & (minute >= 570) & (minute < 960)
        dates = pd.Series(local.date, index=index)
        for j, symbol in enumerate(symbols):
            typical = (high[symbol] + low[symbol] + close[symbol]) / 3
            vol = pd.Series(arrays["volume"][:, j], index=index)
            # Exclude all overnight and pre-market volume from the session VWAP.
            weighted = (typical * vol).where(session, 0).groupby(dates).cumsum()
            accumulated = vol.where(session, 0).groupby(dates).cumsum()
            vwap = (weighted / accumulated.replace(0, np.nan)).to_numpy()
            c = close[symbol].to_numpy()
            state = False
            spread_ok = 0 <= market["filters"][j][4] <= params["max_spread_bps"]
            for i in range(len(index)):
                if not np.isfinite(c[i]):
                    continue
                if not session[i] or minute[i] >= 945:
                    state = False
                elif np.isfinite(vwap[i]):
                    if state and c[i] >= vwap[i]:
                        state = False
                    elif not state and spread_ok and c[i] < vwap[i] * (1 - params["band_bps"] / 10000):
                        state = True
                result[i, j] = float(state)
        return result
    for j, symbol in enumerate(symbols):
        c = close[symbol].to_numpy()
        if key == "breakout":
            entry = (close[symbol] > high[symbol].shift(1).rolling(params["lookback"]).max()).to_numpy()
            exit_signal = (close[symbol] < low[symbol].shift(1).rolling(params["exit"]).min()).to_numpy()
        else:
            ma = close[symbol].rolling(params["trend"]).mean()
            ma_exit = close[symbol].rolling(5).mean()
            entry = ((close[symbol] > ma) & (close[symbol] < close[symbol].shift(1) * (1 - params["dip"]))).to_numpy()
            exit_signal = (close[symbol] >= ma_exit).to_numpy()
        state, entry_price, held = False, 0.0, 0
        for i in range(len(index)):
            if not np.isfinite(c[i]):
                continue
            if state:
                held += 1
                if exit_signal[i] or (key == "pullback" and (c[i] <= entry_price * 0.94 or held >= 10)):
                    state = False
            elif entry[i]:
                state, entry_price, held = True, c[i], 0
            result[i, j] = float(state)
    return result


def _floor_step(quantity, step):
    if not math.isfinite(quantity) or quantity <= 0 or step <= 0:
        return 0.0
    # Tiny relative tolerance addresses decimal representations without rounding up a lot.
    return max(0.0, math.floor(quantity / step + 1e-10) * step)


def _simulate(market, signals, start, stop, capital, multiplier=1.0, stress_bps=0.0, fraction=None):
    """One period, with fills at open; stop is an exclusive positional bound."""
    a, filters, index = market["arrays"], market["filters"], market["index"]
    stop = min(stop, len(index))
    count = len(filters)
    qty = np.zeros(count)
    basis = np.zeros(count)
    proceeds = np.zeros(count)
    entered = np.full(count, -1, dtype=int)
    last_price = np.full(count, np.nan)
    cash, cost = float(capital), 0.0
    equity, trade_pnl, durations, time_index = [float(capital)], [], [], []
    dollar_limit = 1.0 / count if fraction is None else fraction
    for i in range(start, stop):
        opening = a["open"][i]
        closing = a["close"][i]
        valid = np.isfinite(opening) & np.isfinite(closing)
        last_price[valid] = opening[valid]
        mark = np.where(np.isfinite(last_price), last_price, 0.0)
        portfolio = cash + float(np.dot(qty, mark))
        contiguous = i > 0 and index[i] - index[i - 1] == market["delta"]
        targets = signals[i - 1] if contiguous else np.full(count, np.nan)
        # No entry when the previous candle is missing. Positions survive gaps.
        for side in ("sell", "buy"):
            for j in range(count):
                step, min_qty, max_qty, min_notional, spread = filters[j]
                if not valid[j] or a["volume"][i, j] <= 0 or step <= 0 or max_qty <= 0 or spread < 0:
                    continue
                if side == "sell":
                    should = qty[j] > 0 and ((i == stop - 1) or (np.isfinite(targets[j]) and targets[j] == 0))
                else:
                    should = (i < stop - 1 and qty[j] <= 0 and np.isfinite(targets[j]) and targets[j] == 1)
                if not should or i == 0 or not np.isfinite(a["volume"][i - 1, j]):
                    continue
                liquidity = max(0.0, a["volume"][i - 1, j] * MAX_PARTICIPATION)
                session_slippage = (SLIPPAGE_OUTSIDE_BPS if market["sessions"][i] == "fora"
                                    else SLIPPAGE_REGULAR_BPS)
                is_gap_open = market["timeframe"] == "1d" or market["boundaries"][i]
                impact = multiplier * (session_slippage + spread / 2.0) + (stress_bps if is_gap_open else 0.0)
                if impact >= 10000:
                    continue
                price = opening[j] * (1 + impact / 10000.0 * (1 if side == "buy" else -1))
                fee_rate = multiplier * FEE_BPS / 10000.0
                if side == "buy":
                    order_qty = min(max_qty, liquidity, portfolio * dollar_limit / (price * (1 + fee_rate)),
                                    cash / (price * (1 + fee_rate)))
                else:
                    order_qty = min(qty[j], max_qty, liquidity)
                order_qty = _floor_step(order_qty, step)
                if order_qty <= 0 or order_qty + step * 1e-8 < min_qty or order_qty * price + 1e-10 < min_notional:
                    continue
                notional = order_qty * price
                fee = notional * fee_rate
                cost += fee + order_qty * abs(price - opening[j])
                if side == "buy":
                    cash -= notional + fee
                    qty[j] += order_qty
                    basis[j] = notional + fee
                    proceeds[j] = 0.0
                    entered[j] = i
                else:
                    cash += notional - fee
                    qty[j] = max(0.0, qty[j] - order_qty)
                    proceeds[j] += notional - fee
                    if qty[j] < step * 1e-6:
                        qty[j] = 0.0
                        trade_pnl.append(proceeds[j] - basis[j])
                        durations.append((index[i] - index[entered[j]]).total_seconds() / 3600.0)
                        basis[j] = proceeds[j] = 0.0
                        entered[j] = -1
        last_price[valid] = closing[valid]
        current = cash + float(np.dot(qty, np.where(np.isfinite(last_price), last_price, 0.0)))
        equity.append(current)
        time_index.append(index[i])
    eq = np.asarray(equity, dtype=float)
    returns = np.divide(eq[1:], eq[:-1], out=np.zeros(len(eq) - 1), where=eq[:-1] != 0) - 1
    return {"returns": returns, "index": pd.DatetimeIndex(time_index), "pnl": trade_pnl,
            "durations": durations, "cost": cost, "capital": capital,
            "open_positions": int(np.count_nonzero(qty)), "end_value": float(eq[-1])}


def _metrics(results, timeframe):
    if not results:
        return _empty_metrics()
    returns = np.concatenate([r["returns"] for r in results])
    if not len(returns):
        return _empty_metrics()
    curves = np.cumprod(np.r_[1.0, 1.0 + returns])
    # Use observed bar cadence. The intraday series covers the full 24/7 token
    # market, so its geometric time annualization is 365*96 bars/year.
    annual = 365 * (96 if timeframe == "15m" else 1)
    std = float(np.std(returns, ddof=1)) if len(returns) > 1 else 0.0
    downside = float(np.sqrt(np.mean(np.minimum(returns, 0.0) ** 2)))
    pnl = np.asarray([v for r in results for v in r["pnl"]], dtype=float)
    durations = [v for r in results for v in r["durations"]]
    losses = -float(pnl[pnl < 0].sum())
    wins = float(pnl[pnl > 0].sum())
    # OOS folds carry forward the previous ending equity, so aggregate costs
    # and closed-trade P&L are expressed in comparable account currency.
    total_cost_pct = sum(r["cost"] for r in results) / results[0]["capital"] * 100
    return {"return_pct": float((curves[-1] - 1) * 100),
            "drawdown_pct": float(np.max(1 - curves / np.maximum.accumulate(curves)) * 100),
            "sharpe": float(np.mean(returns) / std * math.sqrt(annual)) if std > 0 else None,
            "sortino": float(np.mean(returns) / downside * math.sqrt(annual)) if downside > 0 else None,
            "win_pct": float((pnl > 0).mean() * 100) if len(pnl) else None,
            "profit_factor": wins / losses if losses > 0 else None,
            "hours": float(np.mean(durations)) if durations else None,
            "trades": int(len(pnl)), "cost_pct": float(total_cost_pct)}


def _regimes(market, results):
    """Partition OOS account returns by prior 20-day basket return."""
    a = market["arrays"]["close"]
    index = market["index"]
    close = pd.DataFrame(a, index=index)
    if market["timeframe"] == "15m":
        # UTC daily close becomes known only at the following UTC midnight.
        close = close.resample("1D").last()
    daily = close.resample("1D").last() if market["timeframe"] == "15m" else close
    basket = daily.pct_change(20, fill_method=None).mean(axis=1).shift(1)
    labels_all, returns_all = [], []
    for result in results:
        times = result["index"]
        returns = result["returns"]
        if market["timeframe"] == "1d":
            regime = basket.reindex(times)
        else:
            regime = basket.reindex(times.normalize(), method="ffill")
        values = regime.to_numpy()
        labels = np.where(~np.isfinite(values), "indefinido",
                          np.where(values > 0.05, "alta", np.where(values < -0.05, "baixa", "lateral")))
        labels_all.extend(labels)
        returns_all.extend(returns)
    labels_all, returns_all = np.asarray(labels_all), np.asarray(returns_all)
    output = {}
    for label in ("alta", "baixa", "lateral", "indefinido"):
        mask = labels_all == label
        if mask.any():
            output[label] = float((np.prod(1 + returns_all[mask]) - 1) * 100)
    return output


def _session_returns(results):
    returns = np.concatenate([r["returns"] for r in results])
    times = pd.DatetimeIndex(pd.to_datetime(np.concatenate([r["index"].to_numpy() for r in results]), utc=True))
    labels, _ = _sessions(times)
    # Session groups are mutually exclusive; "regular" is all NY session
    # intervals and therefore overlaps opening and close buckets intentionally.
    result = {}
    for label in ("abertura", "fechamento", "regular", "fora"):
        mask = labels == label if label != "regular" else np.isin(labels, ("regular", "abertura", "fechamento"))
        result[label] = float((np.prod(1 + returns[mask]) - 1) * 100) if mask.any() else None
    return result


def run(data, capital):
    """Compare four strategies on expanding training / nonoverlapping OOS windows.

    Input candle indices must be UTC candle OPEN times. A sequence with at
    least 40 calendar days is required; otherwise metrics are marked unavailable.
    """
    capital = _number(capital, 0)
    if capital <= 0:
        raise ValueError("capital deve ser positivo e finito")
    if not isinstance(data, dict):
        raise TypeError("data deve mapear símbolo para seus dados")
    prepared = {tf: _prepare(data, tf) for tf in ("1d", "15m")}
    output = []
    for spec in STRATEGIES:
        market, warnings = prepared[spec["timeframe"]]
        warnings = list(warnings)
        warnings.append("Custos por lado: 10 bps taker + slippage de 5 bps na sessão regular "
                        "ou 10 bps fora dela + metade do spread; "
                        "liquidez limitada a 1% do volume do candle anterior.")
        if spec["key"] == "vwap":
            warnings.append("Sessão NY 09:30–16:00 em dias úteis; feriados e fechamentos antecipados não modelados.")
        base = {"name": spec["name"], "timeframe": spec["timeframe"], "hypothesis": spec["hypothesis"],
                "params": "", "symbols": market["symbols"] if market else [], "is_metrics": _empty_metrics(),
                "oos": _empty_metrics(), "double": _empty_metrics(), "gap": _empty_metrics(),
                "regimes": {}, "sessions": {}, "folds": [], "gaps": warnings}
        output.append(base)
        if market is None:
            warnings.append("Sem dados suficientes para simulação.")
            continue
        if spec["key"] == "rotation" and len(market["symbols"]) < 2:
            warnings.append("Rotação inelegível: são necessários pelo menos dois ativos com histórico.")
            continue
        n = len(market["index"])
        per_day = 96 if spec["timeframe"] == "15m" else 1
        if n < 40 * per_day:
            warnings.append("Histórico inferior a 40 dias; walk-forward indisponível.")
            continue
        # Ensure training bars precede OOS and keep each OOS fold disjoint.
        first_oos = max(30 * per_day, n // 2)
        remainder = n - first_oos
        num_folds = min(3, remainder // (10 * per_day))
        boundaries = np.linspace(first_oos, n, int(num_folds) + 1, dtype=int)
        candidates = [(params, _signals(market, spec["key"], params)) for params in spec["grid"]]
        tests, doubles, gaps = [], [], []
        running = [capital, capital, capital]
        fraction = 1.0 if spec["key"] == "rotation" else 1.0 / len(market["symbols"])
        selected = []
        for fold_no in range(int(num_folds)):
            split, end = int(boundaries[fold_no]), int(boundaries[fold_no + 1])
            # Train only on history available at the split. Training results
            # are never used as OOS evidence and each fold starts fresh.
            trained = []
            for params, signals in candidates:
                sim = _simulate(market, signals, 0, split, capital, fraction=fraction)
                metrics = _metrics([sim], spec["timeframe"])
                score = metrics["sharpe"] if metrics["trades"] >= 3 and metrics["sharpe"] is not None else -float("inf")
                trained.append((score, params, signals, metrics))
            best = max(trained, key=lambda item: item[0])
            if not math.isfinite(best[0]):
                warnings.append("Janela %d: menos de 3 operações no treino; usado primeiro conjunto fixo." % (fold_no + 1))
            _, params, signals, train_metrics = best
            # OOS windows are independent experiments with a fresh capital
            # allocation. This avoids carrying hidden positions across folds.
            normal = _simulate(market, signals, split, end, capital, fraction=fraction)
            doubled = _simulate(market, signals, split, end, capital, multiplier=2.0, fraction=fraction)
            adverse = _simulate(market, signals, split, end, capital, stress_bps=GAP_STRESS_BPS, fraction=fraction)
            tests.append(normal)
            doubles.append(doubled)
            gaps.append(adverse)
            selected.append(params)
            if normal["open_positions"] or doubled["open_positions"] or adverse["open_positions"]:
                warnings.append("Janela %d: posição residual marcada a mercado por limite de lote/liquidez; "
                                "valor considerado líquido na janela seguinte." % (fold_no + 1))
            idx = market["index"]
            base["folds"].append({"is_start": idx[0].isoformat(), "is_end": idx[split - 1].isoformat(),
                                  "oos_start": idx[split].isoformat(), "oos_end": idx[end - 1].isoformat(),
                                  "params": dict(params), "is_metrics": train_metrics,
                                  "oos": _metrics([normal], spec["timeframe"])})
        base["is_metrics"] = base["folds"][-1]["is_metrics"]
        base["oos"] = _metrics(tests, spec["timeframe"])
        base["double"] = _metrics(doubles, spec["timeframe"])
        base["gap"] = _metrics(gaps, spec["timeframe"])
        base["regimes"] = _regimes(market, tests)
        if spec["timeframe"] == "15m":
            base["sessions"] = _session_returns(tests)
        exits = {
            "breakout": "entrada acima da máxima anterior; saída abaixo da mínima móvel",
            "vwap": "entrada abaixo do VWAP com banda e trava de spread; saída no VWAP ou às 16:00 NY",
            "pullback": "entrada em recuo acima da média de tendência; saída na média de 5 dias, "
                        "queda de 6% desde o sinal ou 10 dias",
            "rotation": "maior momentum positivo acima da média de 20 dias; troca apenas com vantagem "
                        "maior que a banda, saída se momentum deixar de ser positivo",
        }
        sizing = ("até 100% no líder" if spec["key"] == "rotation" else "capital em parcelas iguais por símbolo")
        base["params"] = ("Último ajuste IS — %s. Regra de %s. Tamanho — %s, sem alavancagem. "
                          "Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. "
                          "Estresse de gap de +50 bps adversos em aberturas diárias UTC ou "
                          "nas aberturas de 09:30 e 16:00 de Nova York." % (", ".join(f"{k}={v}" for k, v in selected[-1].items()), exits[spec["key"]], sizing))
    return output
