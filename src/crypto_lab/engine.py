"""Motor de backtest Spot determinístico e sem look-ahead.

Convenções
----------
* O sinal (pesos-alvo) calculado no FECHAMENTO da vela `t` é executado na
  ABERTURA da vela `t+1`. Nenhuma informação da vela de execução é usada
  para decidir a ordem.
* Custos por lado: taxa de 0,10% (`fee=0.001`) + slippage de 0,05%
  (`slippage=0.0005`). Compra executa a `open * (1 + slippage)` e paga taxa
  sobre o nocional; venda executa a `open * (1 - slippage)` e paga taxa
  sobre o nocional.
* Somente comprado (long) ou caixa em USDT. Sem alavancagem, sem short.
* Rebalanceia apenas quando o peso-alvo muda (não rebalanceia o drift diário).
* Cada período avaliado começa 100% em USDT.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

FEE = 0.001
SLIPPAGE = 0.0005
INITIAL_CAPITAL = 10_000.0

PERIODS_PER_YEAR = {
    "1d": 365.0,
    "4h": 365.0 * 6,
    "1h": 365.0 * 24,
    "15m": 365.0 * 96,
}


@dataclass
class BacktestResult:
    equity: pd.Series
    weights: pd.DataFrame  # pesos efetivos no fechamento de cada vela
    trades: pd.DataFrame
    metrics: dict = field(default_factory=dict)
    exposure_series: pd.Series | None = None


def _align(prices: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    opens = pd.DataFrame({s: df["open"] for s, df in prices.items()}).sort_index()
    closes = pd.DataFrame({s: df["close"] for s, df in prices.items()}).sort_index()
    # Mantém apenas velas em que todos os ativos têm preço.
    mask = opens.notna().all(axis=1) & closes.notna().all(axis=1)
    return opens[mask], closes[mask]


def run_backtest(
    prices: dict[str, pd.DataFrame],
    targets: pd.DataFrame,
    timeframe: str = "1d",
    fee: float = FEE,
    slippage: float = SLIPPAGE,
    initial_capital: float = INITIAL_CAPITAL,
    start: str | pd.Timestamp | None = None,
    end: str | pd.Timestamp | None = None,
    liquidate_at_end: bool = False,
    seed_weights: dict[str, float] | None = None,
) -> BacktestResult:
    """Simula um portfólio Spot.

    Parameters
    ----------
    prices: {símbolo: DataFrame OHLCV indexado por timestamp UTC de abertura}.
    targets: DataFrame de pesos-alvo (fração do patrimônio) decididos no
        fechamento de cada vela. Índice = timestamps; colunas = símbolos.
        Pode conter histórico anterior a `start` (usado para aquecer
        indicadores); o peso decidido na vela imediatamente anterior a
        `start` é executado na primeira abertura do período.
    start, end: limites (inclusivos, pelo horário de abertura da vela) do
        período simulado.
    liquidate_at_end: se True, vende tudo no fechamento da última vela
        pagando custos de saída e registrando os trades liquidados.
    """
    if timeframe not in PERIODS_PER_YEAR:
        raise ValueError(f"Timeframe não suportado: {timeframe!r}. Válidos: {sorted(PERIODS_PER_YEAR)}")

    opens, closes = _align(prices)
    symbols = list(opens.columns)
    targets = targets.reindex(opens.index).reindex(columns=symbols).fillna(0.0).astype(float)
    if (targets < -1e-12).any().any():
        raise ValueError("Pesos negativos (short) não são suportados em Spot.")
    if (targets.sum(axis=1) > 1 + 1e-9).any():
        raise ValueError("Soma dos pesos-alvo > 1 (alavancagem) não é suportada.")

    start_ts = pd.Timestamp(start, tz="UTC") if start is not None else opens.index[0]
    end_ts = pd.Timestamp(end, tz="UTC") if end is not None else opens.index[-1]
    if start_ts.tzinfo is None:
        start_ts = start_ts.tz_localize("UTC")
    if end_ts.tzinfo is None:
        end_ts = end_ts.tz_localize("UTC")

    idx = opens.index
    in_period = np.where((idx >= start_ts) & (idx <= end_ts))[0]
    if len(in_period) == 0:
        raise ValueError("Período sem dados.")
    first, last = int(in_period[0]), int(in_period[-1])

    cash = float(initial_capital)
    qty = {s: 0.0 for s in symbols}
    executed_target = {s: 0.0 for s in symbols}

    # Controle de trades (round-trips por ativo: da entrada até voltar a zero).
    open_trade: dict[str, dict | None] = {s: None for s in symbols}
    closed_trades: list[dict] = []

    equity_vals = []
    exposure_vals = []
    weight_rows = []
    out_index = idx[first : last + 1]
    total_turnover = 0.0

    buy_mult = (1 + slippage) * (1 + fee)
    sell_mult = (1 - slippage) * (1 - fee)

    for i in range(first, last + 1):
        ts = idx[i]
        o = opens.iloc[i]
        c = closes.iloc[i]

        # Peso decidido no fechamento da vela anterior (t-1) -> executa na abertura de t.
        if i - 1 >= 0:
            desired = {s: float(targets.iloc[i - 1][s]) for s in symbols}
        elif seed_weights is not None:
            # Sem vela anterior (início do histórico): usa o peso inicial informado.
            # Para Buy & Hold a decisão de estar comprado é conhecida antes do início.
            desired = {s: float(seed_weights.get(s, 0.0)) for s in symbols}
        else:
            desired = {s: 0.0 for s in symbols}

        changed = any(abs(desired[s] - executed_target[s]) > 1e-12 for s in symbols)
        if changed:
            equity_open = cash + sum(qty[s] * o[s] for s in symbols)
            desired_qty = {s: desired[s] * equity_open / o[s] for s in symbols}
            traded_notional = 0.0

            # 1) Vendas primeiro
            for s in symbols:
                if desired[s] <= 1e-15 and qty[s] > 0:
                    q_sell = qty[s]
                elif qty[s] > desired_qty[s] + 1e-15:
                    q_sell = qty[s] - desired_qty[s]
                else:
                    continue
                traded_notional += q_sell * float(o[s])
                proceeds = q_sell * o[s] * sell_mult
                cash += proceeds
                qty[s] -= q_sell
                tr = open_trade[s]
                if tr is not None:
                    tr["proceeds"] += proceeds
                if qty[s] <= 1e-12:
                    qty[s] = 0.0
                    if tr is not None:
                        tr["exit_time"] = ts
                        tr["exit_price"] = float(o[s])
                        tr["pnl"] = tr["proceeds"] - tr["cost"]
                        tr["return_pct"] = tr["pnl"] / tr["cost"] * 100 if tr["cost"] else 0.0
                        tr["status"] = "closed"
                        closed_trades.append(tr)
                        open_trade[s] = None

            # 2) Compras
            buys = []
            for s in symbols:
                if desired_qty[s] > qty[s] + 1e-15 and desired[s] > 0:
                    q_buy = desired_qty[s] - qty[s]
                    cost = q_buy * o[s] * buy_mult
                    buys.append([s, q_buy, cost])
            total_cost = sum(b[2] for b in buys)
            scale = 1.0
            if total_cost > cash and total_cost > 0:
                scale = max(cash, 0.0) / total_cost
            for s, q_buy, cost in buys:
                q_buy *= scale
                cost *= scale
                if q_buy <= 0:
                    continue
                traded_notional += q_buy * float(o[s])
                cash -= cost
                was_flat = qty[s] <= 1e-12
                qty[s] += q_buy
                if was_flat or open_trade[s] is None:
                    open_trade[s] = {
                        "symbol": s,
                        "entry_time": ts,
                        "entry_price": float(o[s]),
                        "cost": 0.0,
                        "proceeds": 0.0,
                    }
                open_trade[s]["cost"] += cost
            if equity_open > 0:
                total_turnover += traded_notional / equity_open
            if abs(cash) < 1e-9:
                cash = 0.0
            executed_target = desired

        # Marcação a mercado no fechamento
        pos_value = {s: qty[s] * c[s] for s in symbols}
        equity = cash + sum(pos_value.values())

        if liquidate_at_end and i == last:
            liq_notional = 0.0
            eq_before_liq = equity
            for s in symbols:
                if qty[s] > 0:
                    liq_notional += qty[s] * float(c[s])
                    proceeds = qty[s] * c[s] * sell_mult
                    cash += proceeds
                    tr = open_trade[s]
                    if tr is not None:
                        tr["proceeds"] += proceeds
                        tr["exit_time"] = ts
                        tr["exit_price"] = float(c[s])
                        tr["pnl"] = tr["proceeds"] - tr["cost"]
                        tr["return_pct"] = tr["pnl"] / tr["cost"] * 100 if tr["cost"] else 0.0
                        tr["status"] = "liquidated_at_end"
                        closed_trades.append(tr)
                        open_trade[s] = None
                    qty[s] = 0.0
            if eq_before_liq > 0 and liq_notional > 0:
                total_turnover += liq_notional / eq_before_liq
            equity = cash
            pos_value = {s: 0.0 for s in symbols}

        equity_vals.append(equity)
        invested = sum(pos_value.values())
        exposure_vals.append(invested / equity if equity > 0 else 0.0)
        weight_rows.append({s: (pos_value[s] / equity if equity > 0 else 0.0) for s in symbols})

    equity_series = pd.Series(equity_vals, index=out_index, name="equity")
    exposure_series = pd.Series(exposure_vals, index=out_index, name="exposure")
    weights = pd.DataFrame(weight_rows, index=out_index)

    # Trades ainda abertos no fim: marcados a mercado no último fechamento,
    # descontando custos hipotéticos de saída (para estatísticas de trade).
    last_close = closes.iloc[last]
    last_ts = idx[last]
    for s in symbols:
        tr = open_trade[s]
        if tr is not None and qty[s] > 0:
            mtm = qty[s] * last_close[s] * sell_mult
            tr = dict(tr)
            tr["exit_time"] = last_ts
            tr["exit_price"] = float(last_close[s])
            tr["pnl"] = tr["proceeds"] + mtm - tr["cost"]
            tr["return_pct"] = tr["pnl"] / tr["cost"] * 100 if tr["cost"] else 0.0
            tr["status"] = "open_at_end"
            closed_trades.append(tr)

    trades = pd.DataFrame(
        closed_trades,
        columns=["symbol", "entry_time", "entry_price", "exit_time", "exit_price", "cost", "proceeds", "pnl", "return_pct", "status"],
    )

    bench_close = prices["BTC/USDT"]["close"] if "BTC/USDT" in prices else None
    metrics = compute_metrics(
        equity_series,
        trades,
        exposure_series,
        timeframe,
        initial_capital,
        turnover=total_turnover,
        benchmark_close=bench_close,
    )
    return BacktestResult(equity_series, weights, trades, metrics, exposure_series)


def max_drawdown(equity: pd.Series, initial_capital: float | None = None) -> float:
    """Maior queda percentual (valor negativo) a partir de um pico anterior."""
    eq = equity.astype(float)
    if initial_capital is not None:
        eq = pd.concat([pd.Series([initial_capital]), eq.reset_index(drop=True)], ignore_index=True)
    peak = eq.cummax()
    dd = eq / peak - 1.0
    return float(dd.min())


def max_drawdown_duration(
    equity: pd.Series,
    timeframe: str = "1d",
    initial_capital: float | None = None,
) -> tuple[int, float]:
    """Maior duração contínua em drawdown (em número de barras e em dias)."""
    eq = equity.astype(float)
    if initial_capital is not None:
        eq = pd.concat([pd.Series([initial_capital]), eq.reset_index(drop=True)], ignore_index=True)
    peak = eq.cummax()
    underwater = (eq < peak - 1e-12).to_numpy()
    max_bars = 0
    cur = 0
    for flag in underwater:
        if flag:
            cur += 1
            if cur > max_bars:
                max_bars = cur
        else:
            cur = 0
    ppy = PERIODS_PER_YEAR[timeframe]
    days_per_bar = 365.0 / ppy
    return int(max_bars), round(float(max_bars * days_per_bar), 2)


def compute_regime_metrics(
    equity: pd.Series,
    benchmark_close: pd.Series,
    timeframe: str = "1d",
    window: int = 200,
    band: float = 0.02,
    initial_capital: float = INITIAL_CAPITAL,
) -> dict[str, dict]:
    """Desempenho separado por regime de tendência do benchmark (bull/sideways/bear).

    Classifica cada vela `t` usando o fechamento de `t-1` em relação à SMA(`window`)
    do benchmark (sem look-ahead):
      - bull: close[t-1] > SMA * (1 + band)
      - bear: close[t-1] < SMA * (1 - band)
      - sideways: dentro da faixa [-band, +band]
    """
    ppy = PERIODS_PER_YEAR[timeframe]
    bench = benchmark_close.sort_index().astype(float)
    sma = bench.rolling(window, min_periods=min(window, max(20, window // 4))).mean()
    # Usa o estado conhecido no fechamento da vela anterior (t-1).
    prev_close = bench.shift(1)
    prev_sma = sma.shift(1)
    ratio = (prev_close / prev_sma - 1.0).reindex(equity.index)

    eq = equity.astype(float)
    rets = pd.Series(
        pd.concat([pd.Series([initial_capital]), eq.reset_index(drop=True)]).pct_change().iloc[1:].to_numpy(),
        index=eq.index,
    )

    labels = pd.Series("unknown", index=eq.index, dtype=object)
    labels = labels.mask(ratio > band, "bull")
    labels = labels.mask(ratio < -band, "bear")
    labels = labels.mask(ratio.between(-band, band), "sideways")

    total_bars = len(eq)
    out: dict[str, dict] = {}
    for reg in ("bull", "sideways", "bear"):
        mask = labels == reg
        n = int(mask.sum())
        if n == 0:
            out[reg] = {"bars": 0, "pct_time": 0.0, "return_pct": 0.0, "sharpe": 0.0}
            continue
        r = rets[mask]
        comp_ret = float((1.0 + r).prod() - 1.0)
        std = float(r.std(ddof=1)) if n > 1 else 0.0
        sh = float(r.mean() / std * np.sqrt(ppy)) if std > 0 else 0.0
        out[reg] = {
            "bars": n,
            "pct_time": round(100.0 * n / total_bars, 2) if total_bars else 0.0,
            "return_pct": round(comp_ret * 100.0, 2),
            "sharpe": round(sh, 3),
        }
    return out


def compute_metrics(
    equity: pd.Series,
    trades: pd.DataFrame,
    exposure: pd.Series,
    timeframe: str,
    initial_capital: float = INITIAL_CAPITAL,
    turnover: float | None = None,
    benchmark_close: pd.Series | None = None,
) -> dict:
    eq = equity.astype(float)
    final = float(eq.iloc[-1])
    total_return = final / initial_capital - 1.0

    ppy = PERIODS_PER_YEAR[timeframe]
    step = pd.Timedelta(days=365 / ppy).round("s")
    elapsed_days = ((eq.index[-1] + step) - eq.index[0]).total_seconds() / 86_400
    years = elapsed_days / 365.0
    cagr = (final / initial_capital) ** (1 / years) - 1 if years > 0 and final > 0 else float("nan")

    rets = pd.concat([pd.Series([initial_capital]), eq.reset_index(drop=True)]).pct_change().dropna()
    std = float(rets.std(ddof=1)) if len(rets) > 1 else 0.0
    sharpe = float(rets.mean() / std * np.sqrt(ppy)) if std > 0 else 0.0

    downside = float(np.sqrt(np.mean(np.minimum(rets.to_numpy(dtype=float), 0.0) ** 2))) if len(rets) > 0 else 0.0
    sortino = float(rets.mean() / downside * np.sqrt(ppy)) if downside > 0 else 0.0

    mdd = max_drawdown(eq, initial_capital)
    mdd_bars, mdd_days = max_drawdown_duration(eq, timeframe=timeframe, initial_capital=initial_capital)
    calmar = float(cagr / abs(mdd)) if (mdd < -1e-12 and np.isfinite(cagr)) else 0.0

    if len(trades):
        pnl = trades["pnl"].astype(float)
        ret_pct = trades["return_pct"].astype(float)
        wins = pnl[pnl > 0]
        losses_s = pnl[pnl < 0]
        gains = float(wins.sum())
        losses = float(-losses_s.sum())
        profit_factor = gains / losses if losses > 0 else (float("inf") if gains > 0 else 0.0)
        win_rate = float((pnl > 0).mean() * 100)
        n_trades = int(len(trades))
        avg_win = float(wins.mean()) if len(wins) else 0.0
        avg_loss = float(-losses_s.mean()) if len(losses_s) else 0.0
        payoff = avg_win / avg_loss if avg_loss > 0 else (float("inf") if avg_win > 0 else 0.0)
        expectancy_usdt = float(pnl.mean())
        expectancy_pct = float(ret_pct.mean())
    else:
        profit_factor = 0.0
        win_rate = 0.0
        n_trades = 0
        payoff = 0.0
        expectancy_usdt = 0.0
        expectancy_pct = 0.0

    turn = float(turnover) if turnover is not None else 0.0
    annual_turn = float(turn / years) if years > 0 else 0.0

    metrics = {
        "start": eq.index[0].strftime("%Y-%m-%d %H:%M UTC"),
        "end": eq.index[-1].strftime("%Y-%m-%d %H:%M UTC"),
        "initial_capital": initial_capital,
        "final_equity": round(final, 2),
        "total_return_pct": round(total_return * 100, 2),
        "cagr_pct": round(cagr * 100, 2) if np.isfinite(cagr) else None,
        "sharpe": round(sharpe, 3),
        "sortino": round(sortino, 3),
        "calmar": round(calmar, 3) if np.isfinite(calmar) else None,
        "max_drawdown_pct": round(mdd * 100, 2),
        "max_drawdown_duration_bars": mdd_bars,
        "max_drawdown_duration_days": mdd_days,
        "profit_factor": round(profit_factor, 3) if np.isfinite(profit_factor) else None,
        "win_rate_pct": round(win_rate, 2),
        "payoff": round(payoff, 3) if np.isfinite(payoff) else None,
        "expectancy_usdt": round(expectancy_usdt, 2),
        "expectancy_pct": round(expectancy_pct, 3),
        "turnover": round(turn, 3),
        "annual_turnover": round(annual_turn, 3),
        "trades": n_trades,
        "exposure_pct": round(float(exposure.mean() * 100), 2),
        "time_in_market_pct": round(float((exposure > 1e-9).mean() * 100), 2),
    }
    if benchmark_close is not None and len(benchmark_close) > 0:
        metrics["regime_metrics"] = compute_regime_metrics(
            eq, benchmark_close, timeframe=timeframe, initial_capital=initial_capital
        )
    return metrics
