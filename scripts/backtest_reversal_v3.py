#!/usr/bin/env python3
"""Triagem exploratória, sem conexão à corretora ou aos ledgers."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from matplotlib.figure import Figure

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from backtest_reversal import load_history

from crypto_lab.engine import FEE, SLIPPAGE, run_backtest
from crypto_lab.research.reversal import BTC, V2, signals
from crypto_lab.research.reversal_v3 import FAMILIES, V3_WINDOW, WINDOWS, candidate


def run(core, delay, out):
    out.mkdir(exist_ok=True, parents=True)
    d = core[BTC]
    end = str(d.index[-1].date())
    recent = ("2025-01-01", end)
    first = str(d.index[max(WINDOWS)].date())
    periods = {
        "anterior": (first, "2024-12-31"),
        "recente": recent,
        "2025": ("2025-01-01", "2025-12-31"),
        "2026": ("2026-01-01", end),
    }
    rows = []
    curves = {}

    def simulate(
        name,
        frame,
        period,
        *,
        cost=1,
        asset=BTC,
        prices=None,
        bounds=None,
        scenario="base",
    ):
        start, finish = bounds or periods[period]
        bt = run_backtest(
            {asset: core[asset] if prices is None else prices},
            frame[["target"]].rename(columns={"target": asset}),
            start=start,
            end=finish,
            initial_capital=15,
            fee=FEE * cost,
            slippage=SLIPPAGE * cost,
        )
        closed = bt.trades[bt.trades.status == "closed"]
        rows.append(
            {
                "model": name,
                "asset": asset,
                "period": period,
                "scenario": scenario,
                "closed": len(closed),
                "wins": int((closed.pnl > 0).sum()),
                "open": len(bt.trades) - len(closed),
                **{
                    k: v
                    for k, v in bt.metrics.items()
                    if k not in ("win_rate_pct", "profit_factor")
                },
            }
        )
        return bt

    chosen = f"rsi_{V3_WINDOW}"
    frames = {
        f"{family}_{window}": candidate(core, family, window)
        for family in FAMILIES
        for window in WINDOWS
    }
    frames.update(
        {
            "v1": signals(core),
            "v2": signals(core, V2),
            "caixa": pd.DataFrame({"target": 0.0}, index=d.index),
            "btc50": pd.DataFrame({"target": 0.5}, index=d.index),
        }
    )
    selected = frames[chosen]
    selected.to_csv(out / "signals.csv")
    for name, f in frames.items():
        for period in periods:
            bt = simulate(name, f, period)
            if period == "recente" and name in (chosen, "v1", "v2", "caixa"):
                curves[name] = bt.equity
                if name == chosen:
                    t = bt.trades.copy()
                    t["signal_date"] = t.entry_time - pd.Timedelta(days=1)
                    t["exit_reason"] = [
                        f.at[x.exit_time - pd.Timedelta(days=1), "action"]
                        if x.status == "closed"
                        else "Em aberto"
                        for x in t.itertuples()
                    ]
                    t.to_csv(out / "trades.csv", index=False)
                    reduced = f.copy()
                    for x in (
                        t[(t.status == "closed") & (t.pnl > 0)]
                        .nlargest(2, "return_pct")
                        .itertuples()
                    ):
                        reduced.loc[
                            x.signal_date : x.exit_time - pd.Timedelta(days=1), "target"
                        ] = 0.0
                    simulate(name, reduced, "recente", scenario="sem_top2")
                    simulate(name, reduced, "recente", cost=2, scenario="sem_top2_2x")
    delayed = d.loc[delay.index].assign(open=delay)
    common = (recent[0], str(delay.index[-1].date()))
    if common[1] < common[0]:
        raise ValueError("Cache de 4h insuficiente.")
    for w, threshold in [
        (V3_WINDOW, 15),
        (80, 15),
        (120, 15),
        (100, 10),
        (100, 20),
        (20, 15),
        (50, 15),
    ]:
        f = candidate(core, "rsi", w, threshold=threshold)
        label = f"sma{w}_rsi{threshold}"
        for cost in (1, 2):
            simulate(
                label,
                f,
                "sensibilidade",
                bounds=recent,
                cost=cost,
                scenario=f"custo{cost}x",
            )
            for hour, prices in [(0, d), (8, delayed)]:
                simulate(
                    label,
                    f,
                    "atraso",
                    bounds=common,
                    prices=prices,
                    cost=cost,
                    scenario=f"{hour}h_{cost}x",
                )
    for sym in core:
        f = candidate(core, "rsi", V3_WINDOW, symbol=sym)
        simulate(chosen, f, "transferencia", bounds=recent, asset=sym)
    for year in range(2021, 2025):
        simulate(
            chosen,
            selected,
            "ano",
            bounds=(max(first, f"{year}-01-01"), f"{year}-12-31"),
        )
    for cost in (1, 2):
        simulate(
            chosen,
            selected,
            "continuo",
            bounds=(first, end),
            cost=cost,
            scenario=f"custo{cost}x",
        )
        simulate(
            chosen,
            selected,
            "anterior_2x" if cost == 2 else "anterior_1x",
            bounds=periods["anterior"],
            cost=cost,
            scenario=f"custo{cost}x",
        )
    summary = pd.DataFrame(rows)
    summary.to_csv(out / "summary.csv", index=False)
    grid = summary[(summary.scenario == "base") & summary.period.isin(periods)].pivot(
        index="model", columns="period", values="total_return_pct"
    )[list(periods)]
    grid = grid.join(
        summary[(summary.period == "recente") & (summary.scenario == "base")].set_index(
            "model"
        )[["closed", "wins", "max_drawdown_pct"]]
    )
    grid.to_csv(out / "grid.csv")
    equity = pd.DataFrame(curves)
    equity.to_csv(out / "equity.csv")
    chart(equity, chosen, out)
    report(summary, grid, chosen, out)


def chart(equity, chosen, out):
    fig = Figure(figsize=(10, 4.5), layout="constrained")
    ax = fig.subplots()
    for key, label, color in [
        ("v1", "V1", "#9a6a45"),
        ("v2", "V2", "#4e6c9c"),
        ("caixa", "Caixa", "#79828d"),
        (chosen, "V3 · RSI 2", "#007968"),
    ]:
        ax.plot(
            equity.index,
            equity[key],
            color=color,
            label=label,
            lw=2 if key == chosen else 1.4,
            ls="--" if key == "caixa" else "-",
        )
    ax.set_title(
        "Patrimônio simulado em USDT · início com 15 USDT", loc="left", weight="bold"
    )
    ax.grid(axis="y", alpha=0.2)
    ax.legend(frameon=False, ncol=4, loc="lower left")
    ax.spines[["top", "right", "left"]].set_visible(False)
    fig.savefig(out / "comparison.png", dpi=160)


def report(summary, grid, chosen, out):
    def fmt(x):
        return f"{x:+.2f}%".replace(".", ",")

    lines = [
        "# Reversão v3 · BTC/USDT",
        "",
        "A v3 foi escolhida depois de comparar 20 combinações no próprio período de 2025–2026. Os resultados são exploratórios. A amostra anterior também já era conhecida. Somente dados futuros poderão testar a escolha de forma independente.",
        "",
        "![Comparação de patrimônio](comparison.png)",
        "",
        "Entra com 50% do capital quando o BTC fecha acima da média simples de 100 dias e o RSI de Wilder de dois dias fica abaixo de 15. Sai ao fechar acima da média de cinco dias, ao tocar ou perder no fechamento o stop móvel de 2,5 ATR14 ou ao completar cinco dias. O stop nunca recua.",
        "",
        "Decisão no fechamento UTC e operação na abertura seguinte. Cada período começa com 15 USDT e recebe o alvo da véspera. Taxa de 0,10% e slippage de 0,05% por lado. Sem lote mínimo ou arredondamento. As posições abertas usam o último fechamento. A contagem de vitórias considera apenas operações encerradas.",
        "",
        "## Comparação das hipóteses",
        "",
        "O número indica a janela da média simples. Todas exigem fechamento acima dela. RSI e duas quedas compram correções curtas. Falso rompimento exige recuperação da mínima anterior de dez dias em vela de alta. Retomada exige cruzar a EMA10 para cima. Canal exige fechamento acima da máxima prévia de 20 dias após pelo menos um fechamento abaixo da EMA10 nesse intervalo. As duas últimas saem ao perder a mínima anterior de dez dias ou pelo stop. BTC50 compra e mantém metade do capital em BTC.",
        "",
        "Regra | Antes de 2025 | 2025 | 2026 | 2025–26 | Queda máxima recente | Vitórias / fechadas recentes",
        "---|---:|---:|---:|---:|---:|---:",
    ]
    for key, x in grid.sort_values("recente", ascending=False).iterrows():
        lines.append(
            " | ".join(
                [
                    key,
                    *[
                        fmt(x[n])
                        for n in (
                            "anterior",
                            "2025",
                            "2026",
                            "recente",
                            "max_drawdown_pct",
                        )
                    ],
                    f"{int(x.wins)}/{int(x.closed)}",
                ]
            )
        )

    def table(title, df):
        lines.extend(
            [
                "",
                "## " + title,
                "",
                "Modelo | Ativo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas",
                "---|---|---|---|---:|---:|---:|---:",
            ]
        )
        for x in df.itertuples():
            lines.append(
                f"{x.model} | {x.asset} | {x.start[:10]} a {x.end[:10]} | {x.scenario} | {fmt(x.total_return_pct)} | {fmt(x.max_drawdown_pct)} | {x.wins}/{x.closed} | {x.open}"
            )

    table(
        "V3 por período e concentração",
        summary[(summary.model == chosen) & (summary.period != "transferencia")],
    )
    lines.extend(
        [
            "",
            "Sem top 2 exclui a posteriori os dois maiores ganhos percentuais encerrados e preserva as demais datas. É um teste de dependência, sem uso para escolher entradas.",
        ]
    )
    table(
        "Sensibilidade a parâmetros e custos",
        summary[summary.period == "sensibilidade"],
    )
    table(
        "Execução em horários comparáveis, UTC",
        summary[(summary.period == "atraso") & (summary.model == "sma100_rsi15")],
    )
    table(
        "Mesma regra em cada ativo separadamente",
        summary[summary.period == "transferencia"],
    )
    lines.extend(
        [
            "",
            "## Leituras e limites",
            "",
            "- [Liu e Tsyvinski](https://www.nber.org/papers/w24877) estudam persistência dos retornos em cripto. A média longa é uma adaptação local.",
            "- [RSI de dois períodos](https://tradingmarkets.com/recent/how_i_apply_connors_rsi_2__to_trading_pullbacks-640342) apresenta uma aplicação em ações. Os parâmetros da v3 foram avaliados aqui em BTC.",
            "- [Reversão, momentum e liquidez](https://www.sciencedirect.com/science/article/pii/S1057521921002349) motiva testar a transferência entre ativos. Não há simulação de profundidade do livro.",
            "- [Hudson e Urquhart](https://link.springer.com/article/10.1007/s10479-019-03357-1) mostram o risco de regras técnicas perderem poder preditivo no BTC fora da amostra.",
            "",
            "[Resumo completo](summary.csv) · [Operações recentes](trades.csv) · [Sinais diários](signals.csv) · [Patrimônio](equity.csv)",
        ]
    )
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    output = ROOT / "results" / "reversal_v3"
    run(*load_history(), output)
    print(output / "report.md")
