#!/usr/bin/env python3
"""Roda os baselines + Buy & Hold BTC nos períodos de treino, validação e completo."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import SYMBOLS, describe_cache, load_ohlcv  # noqa: E402
from crypto_lab.engine import FEE, INITIAL_CAPITAL, SLIPPAGE, run_backtest  # noqa: E402
from crypto_lab.strategies import (  # noqa: E402
    buy_and_hold_targets,
    donchian_targets,
    mean_reversion_targets,
    momentum_rotation_targets,
)

RESULTS = ROOT / "results"
TRAIN_START = "2021-01-01"
SPLIT = "2025-01-01"
TRAIN_END = "2024-12-31 23:59:59"


def load_all() -> dict[str, dict[str, pd.DataFrame]]:
    return {tf: {s: load_ohlcv(s, tf) for s in SYMBOLS} for tf in ("1d", "4h")}


def build_strategies(data):
    d1 = data["1d"]
    d4 = data["4h"]
    btc = "BTC/USDT"
    return [
        {
            "id": "donchian_1d_portfolio",
            "name": "Trend Following Donchian 20/10 (1d, portfólio 4 pares)",
            "timeframe": "1d",
            "prices": d1,
            "targets": donchian_targets(d1),
            "chart": True,
            "chart_label": "Trend Following Donchian 20/10 (1d, portfólio)",
        },
        {
            "id": "donchian_1d_btc",
            "name": "Trend Following Donchian 20/10 (1d, BTC)",
            "timeframe": "1d",
            "prices": {btc: d1[btc]},
            "targets": donchian_targets({btc: d1[btc]}, [btc]),
            "chart": False,
        },
        {
            "id": "donchian_4h_portfolio",
            "name": "Trend Following Donchian 20/10 (4h, portfólio 4 pares)",
            "timeframe": "4h",
            "prices": d4,
            "targets": donchian_targets(d4),
            "chart": False,
        },
        {
            "id": "donchian_4h_btc",
            "name": "Trend Following Donchian 20/10 (4h, BTC)",
            "timeframe": "4h",
            "prices": {btc: d4[btc]},
            "targets": donchian_targets({btc: d4[btc]}, [btc]),
            "chart": False,
        },
        {
            "id": "mean_reversion_1d_portfolio",
            "name": "Mean Reversion filtrada por tendência (1d, portfólio 4 pares)",
            "timeframe": "1d",
            "prices": d1,
            "targets": mean_reversion_targets(d1),
            "chart": True,
            "chart_label": "Mean Reversion filtrada (1d, portfólio)",
        },
        {
            "id": "momentum_weekly_1d",
            "name": "Rotação de Momentum Semanal (1d, top 2 de 4)",
            "timeframe": "1d",
            "prices": d1,
            "targets": momentum_rotation_targets(d1),
            "chart": True,
            "chart_label": "Rotação de Momentum Semanal (1d)",
        },
        {
            "id": "buy_hold_btc_1d",
            "name": "Buy & Hold BTC/USDT (1d)",
            "timeframe": "1d",
            "prices": {btc: d1[btc]},
            "targets": buy_and_hold_targets(d1[btc], btc),
            "seed": {btc: 1.0},
            "chart": True,
            "chart_label": "Buy & Hold BTC/USDT",
        },
    ]


def main() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    data = load_all()
    latest = min(df.index[-1] for df in data["1d"].values())
    periods = {
        "treino": (TRAIN_START, TRAIN_END, "Treino (In-Sample) 2021-2024"),
        "validacao": (SPLIT, None, "Validação (Out-of-Sample) 2025-último candle"),
        "completo": (TRAIN_START, None, "Período Completo 2021-último candle"),
    }

    strategies = build_strategies(data)
    rows = []
    curves: dict[str, dict[str, pd.Series]] = {}
    for period_key, (start, end, label) in periods.items():
        curves[period_key] = {}
        for st in strategies:
            res = run_backtest(
                st["prices"],
                st["targets"],
                timeframe=st["timeframe"],
                fee=FEE,
                slippage=SLIPPAGE,
                initial_capital=INITIAL_CAPITAL,
                start=start,
                end=end,
                seed_weights=st.get("seed"),
            )
            row = {"periodo": period_key, "periodo_label": label, "estrategia_id": st["id"], "estrategia": st["name"], "timeframe": st["timeframe"]}
            row.update(res.metrics)
            rows.append(row)
            if period_key == "completo" and st.get("chart"):
                curves["completo"][st["chart_label"]] = res.equity

    summary = pd.DataFrame(rows)
    summary.to_csv(RESULTS / "baselines_summary.csv", index=False)

    payload = {
        "config": {
            "fee_por_lado": FEE,
            "slippage_por_lado": SLIPPAGE,
            "capital_inicial": INITIAL_CAPITAL,
            "execucao": "sinal no fechamento de t, execução na abertura de t+1",
            "sharpe": "anualizado, sqrt(365) em 1d e sqrt(365*6) em 4h, taxa livre de risco 0",
            "exposure_pct": "média da fração do patrimônio investida em cripto no fechamento de cada vela",
            "trades": "round-trips por ativo (entrada até voltar a zero); posições abertas no fim são marcadas a mercado com custos de saída",
            "portfolios": "fatias fixas de 1/4 por ativo; fatia de sinal desligado fica em USDT",
            "inicio_de_cada_periodo": "100% USDT; o sinal conhecido no fechamento anterior é executado na primeira abertura",
        },
        "dados": describe_cache(),
        "ultimo_candle_comum_1d_abertura_utc": latest.strftime("%Y-%m-%d %H:%M UTC"),
        "resultados": rows,
    }
    (RESULTS / "baselines_summary.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str))

    plot(curves["completo"], latest)
    print_tables(summary)


def plot(curves: dict[str, pd.Series], latest: pd.Timestamp) -> None:
    fig, ax = plt.subplots(figsize=(14, 8), dpi=160)
    colors = {
        "Trend Following Donchian 20/10 (1d, portfólio)": "#1f77b4",
        "Mean Reversion filtrada (1d, portfólio)": "#2ca02c",
        "Rotação de Momentum Semanal (1d)": "#ff7f0e",
        "Buy & Hold BTC/USDT": "#7f7f7f",
    }
    for label, eq in curves.items():
        norm = eq / INITIAL_CAPITAL * 100
        ax.plot(norm.index, norm.values, label=label, linewidth=1.8, color=colors.get(label))
    split = pd.Timestamp(SPLIT, tz="UTC")
    ax.axvline(split, color="black", linestyle="--", linewidth=1.2)
    ymax = ax.get_ylim()[1]
    ax.text(split, ymax * 0.97, "  Início da validação (01/01/2025)", va="top", ha="left", fontsize=10)
    ax.set_yscale("log")
    ax.set_title(
        "Curvas de patrimônio — Baselines vs Buy & Hold BTC\n"
        f"Período completo: 01/01/2021 a {latest:%d/%m/%Y} (velas diárias, Spot, taxas 0,10% + slippage 0,05% por lado)",
        fontsize=13,
    )
    ax.set_xlabel("Data (UTC)")
    ax.set_ylabel("Patrimônio normalizado (início = 100, escala log)")
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%Y"))
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="upper left", frameon=True)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(RESULTS / "baselines_equity.png")
    plt.close(fig)


def print_tables(summary: pd.DataFrame) -> None:
    cols = ["estrategia", "total_return_pct", "cagr_pct", "sharpe", "max_drawdown_pct", "profit_factor", "win_rate_pct", "trades", "exposure_pct"]
    for key in ("treino", "validacao", "completo"):
        sub = summary[summary["periodo"] == key]
        print(f"\n=== {sub['periodo_label'].iloc[0]} | {sub['start'].iloc[0]} -> {sub['end'].iloc[0]} ===")
        print(sub[cols].to_string(index=False))


if __name__ == "__main__":
    main()
