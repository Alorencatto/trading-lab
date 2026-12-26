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

PERIODS_PER_YEAR = {"1d": 365.0, "4h": 365.0 * 6}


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
        pagando custos de saída.
    """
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

            # 1) Vendas primeiro
            for s in symbols:
                if desired[s] <= 1e-15 and qty[s] > 0:
                    q_sell = qty[s]
                elif qty[s] > desired_qty[s] + 1e-15:
                    q_sell = qty[s] - desired_qty[s]
                else:
                    continue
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
            if abs(cash) < 1e-9:
                cash = 0.0
            executed_target = desired

        # Marcação a mercado no fechamento
        pos_value = {s: qty[s] * c[s] for s in symbols}
        equity = cash + sum(pos_value.values())

        if liquidate_at_end and i == last:
            for s in symbols:
                if qty[s] > 0:
                    proceeds = qty[s] * c[s] * sell_mult
                    cash += proceeds
                    tr = open_trade[s]
                    if tr is not None:
                        tr["proceeds"] += proceeds
                    qty[s] = 0.0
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

    metrics = compute_metrics(equity_series, trades, exposure_series, timeframe, initial_capital)
    return BacktestResult(equity_series, weights, trades, metrics, exposure_series)


def max_drawdown(equity: pd.Series, initial_capital: float | None = None) -> float:
    """Maior queda percentual (valor negativo) a partir de um pico anterior."""
    eq = equity.astype(float)
    if initial_capital is not None:
        eq = pd.concat([pd.Series([initial_capital]), eq.reset_index(drop=True)], ignore_index=True)
    peak = eq.cummax()
    dd = eq / peak - 1.0
    return float(dd.min())


def compute_metrics(
    equity: pd.Series,
    trades: pd.DataFrame,
    exposure: pd.Series,
    timeframe: str,
    initial_capital: float = INITIAL_CAPITAL,
) -> dict:
    eq = equity.astype(float)
    final = float(eq.iloc[-1])
    total_return = final / initial_capital - 1.0

    step = pd.Timedelta(days=1) if timeframe == "1d" else pd.Timedelta(hours=4)
    elapsed_days = ((eq.index[-1] + step) - eq.index[0]).total_seconds() / 86_400
    years = elapsed_days / 365.0
    cagr = (final / initial_capital) ** (1 / years) - 1 if years > 0 and final > 0 else float("nan")

    rets = pd.concat([pd.Series([initial_capital]), eq.reset_index(drop=True)]).pct_change().dropna()
    std = float(rets.std(ddof=1)) if len(rets) > 1 else 0.0
    ppy = PERIODS_PER_YEAR[timeframe]
    sharpe = float(rets.mean() / std * np.sqrt(ppy)) if std > 0 else 0.0

    mdd = max_drawdown(eq, initial_capital)

    if len(trades):
        pnl = trades["pnl"].astype(float)
        gains = float(pnl[pnl > 0].sum())
        losses = float(-pnl[pnl < 0].sum())
        profit_factor = gains / losses if losses > 0 else (float("inf") if gains > 0 else 0.0)
        win_rate = float((pnl > 0).mean() * 100)
        n_trades = int(len(trades))
    else:
        profit_factor = 0.0
        win_rate = 0.0
        n_trades = 0

    return {
        "start": eq.index[0].strftime("%Y-%m-%d %H:%M UTC"),
        "end": eq.index[-1].strftime("%Y-%m-%d %H:%M UTC"),
        "initial_capital": initial_capital,
        "final_equity": round(final, 2),
        "total_return_pct": round(total_return * 100, 2),
        "cagr_pct": round(cagr * 100, 2),
        "sharpe": round(sharpe, 3),
        "max_drawdown_pct": round(mdd * 100, 2),
        "profit_factor": round(profit_factor, 3) if np.isfinite(profit_factor) else None,
        "win_rate_pct": round(win_rate, 2),
        "trades": n_trades,
        "exposure_pct": round(float(exposure.mean() * 100), 2),
        "time_in_market_pct": round(float((exposure > 1e-9).mean() * 100), 2),
    }
