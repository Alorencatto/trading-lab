#!/usr/bin/env python3
"""Comparação offline V3 e V4 sem escrita em carteiras."""

from __future__ import annotations

import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from backtest_reversal import load_history

from crypto_lab.data import load_ohlcv
from crypto_lab.engine import FEE, SLIPPAGE, run_backtest
from crypto_lab.research.reversal_v3 import BTC, V3_WINDOW, candidate
from crypto_lab.research.reversal_v4 import FILTERS, UNIVERSE, features, portfolio


def delay_quotes(core):
    opens = {}
    for s in UNIVERSE:
        bars = load_ohlcv(s, "4h")
        series = bars.loc[bars.index.hour == 8, "open"].copy()
        series.index = series.index.normalize()
        opens[s] = series
    end = min(core[BTC].index[-1], *(x.index[-1] for x in opens.values()))
    idx = core[BTC].loc[:end].index
    result = {}
    for s, x in opens.items():
        p = x.reindex(idx)
        if not np.isfinite(p).all() or (p <= 0).any():
            raise ValueError(f"Faltam cotações das 08h UTC em {s}")
        result[s] = core[s].loc[idx].assign(open=p)
    return result


def run(core, out):
    out.mkdir(exist_ok=True, parents=True)
    inputs = features(core)
    weights, events = portfolio(inputs)
    base = candidate(core, "rsi", V3_WINDOW)
    v3 = weights * 0.0
    v3[BTC] = base.target
    pd.concat([events, weights], axis=1).to_csv(out / "signals.csv", index_label="date")
    quotes = {s: core[s] for s in UNIVERSE}
    delayed = delay_quotes(core)
    start = "2025-01-01"
    end = str(weights.index[-1].date())
    first = "2021-07-20"
    paired = str(delayed[BTC].index[-1].date())
    periods = {
        "recente": (start, end),
        "anterior": (first, "2024-12-31"),
        "total": (first, end),
    }
    for year in range(2021, weights.index[-1].year + 1):
        periods[str(year)] = (max(first, f"{year}-01-01"), min(end, f"{year}-12-31"))
    rows = []
    curves = {}
    trades = []

    def test(name, w, period="recente", scenario="base", cost=1, prices=quotes):
        a, b = periods[period] if period != "atraso" else (start, paired)
        bt = run_backtest(
            prices,
            w,
            initial_capital=15,
            fee=FEE * cost,
            slippage=SLIPPAGE * cost,
            start=a,
            end=b,
        )
        closed = bt.trades[bt.trades.status == "closed"]
        rows.append(
            {
                "model": name,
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

    alt, alt_events = portfolio(features(core, 20))
    pd.concat([alt_events, alt], axis=1).to_csv(
        out / "signals_20d.csv", index_label="date"
    )
    for name, w, details in [
        ("V3", v3, base),
        ("V4", weights, events),
        ("V4 20d", alt, alt_events),
    ]:
        for p in periods:
            bt = test(name, w, p)
            if p == "recente":
                curves[name] = bt.equity
                t = bt.trades.copy()
                t["model"] = name
                t["decision"] = t.entry_time - pd.Timedelta(days=1)
                t["exit_reason"] = [
                    details.at[x.exit_time - pd.Timedelta(days=1), "action"]
                    if x.status == "closed"
                    else "Em aberto"
                    for x in t.itertuples()
                ]
                trades.append(t)
                reduced = w.copy()
                for x in (
                    t[(t.status == "closed") & (t.pnl > 0)]
                    .nlargest(2, "return_pct")
                    .itertuples()
                ):
                    reduced.loc[
                        x.decision : x.exit_time - pd.Timedelta(days=1), x.symbol
                    ] = 0.0
                test(name, reduced, scenario="Sem os dois maiores ganhos")
                test(
                    name,
                    reduced,
                    scenario="Sem os dois maiores ganhos e custos 2×",
                    cost=2,
                )
            if p in ("recente", "anterior", "total", "2025", "2026"):
                test(name, w, p, "Custos 2×", cost=2)
        test(name, w, "atraso", "00h UTC")
        test(name, w, "atraso", "08h UTC", prices=delayed)
    for n in range(4):
        for combo in combinations(sorted(FILTERS), n):
            subset, _ = portfolio(inputs, combo)
            for p in ("anterior", "recente"):
                test(
                    "Filtros", subset, p, " + ".join(combo) or "Sem filtros adicionais"
                )
    for n in (40,):
        trial, _ = portfolio(features(core, n))
        test("V4", trial, scenario=f"Força em {n} dias")
    summary = pd.DataFrame(rows)
    summary.to_csv(out / "summary.csv", index=False)
    history = pd.concat(trades, ignore_index=True)
    history.to_csv(out / "trades.csv", index=False)
    equity = pd.DataFrame(curves)
    equity.to_csv(out / "equity.csv", index_label="date")
    plot(equity, out)
    report(summary, history, out)


def plot(eq, out):
    fig = Figure(figsize=(10, 5.5), layout="constrained")
    top, bottom = fig.subplots(2, 1, sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    top.set_title(
        "Patrimônio simulado em USDT · 15 USDT iniciais", loc="left", weight="bold"
    )
    bottom.set_title("Queda desde o pico (%)", loc="left")
    top.axhline(15, color="#82919b", ls="--", lw=1)
    for key, color in [("V3", "#087b70"), ("V4", "#b35421"), ("V4 20d", "#514aab")]:
        top.plot(eq.index, eq[key], lw=1.65, label=key, color=color)
        dd = 100 * (eq[key] / eq[key].cummax().clip(lower=15) - 1)
        bottom.plot(eq.index, dd, lw=1.3, color=color)
    top.legend(ncol=3, frameon=False, loc="lower right")
    for ax in (top, bottom):
        ax.grid(axis="y", alpha=0.2)
        ax.spines[["top", "right", "left"]].set_visible(False)
    fig.savefig(out / "comparison.png", dpi=150)


def report(df, trades, out):
    lines = [
        "# Reversão antecipada · V3 e V4",
        "",
        "Simulação spot local. O histórico de 2025–2026 já foi usado na escolha da V3 e na pesquisa da V4. Os números são exploratórios.",
        "",
        "![Patrimônio e queda desde o pico](comparison.png)",
        "",
        "Ambas entram com 50% do patrimônio depois de um fechamento acima da SMA100 com RSI de dois dias abaixo de 15. Saem no fechamento acima da SMA5, no stop móvel de 2,5 ATR14 avaliado no fechamento ou no quinto dia. A ordem simulada usa a abertura seguinte, com 0,10% de taxa e 0,05% de slippage por ponta. O teste principal não arredonda lotes nem impõe mínimo de ordem.",
        "",
        "A V3 opera BTC. A V4 exige dois de BTC, ETH e BNB acima das respectivas SMA100. O candidato deve estar entre os dois maiores retornos de 30 dias e ter volume entre 0,5 e 1,5 vez a mediana dos 20 dias anteriores. O ativo elegível com o maior retorno vence. Sem troca de ativo durante a posição.",
        "",
        "A variante V4 20d mantém todos os filtros, mas compara os retornos de 20 dias. Ganhou destaque após examinar a sensibilidade a 20 e 40 dias. A escolha é retrospectiva e não altera a V4 padrão do radar.",
        "",
        "Cada recorte reinicia em 15 USDT e recebe o alvo da véspera. Os anos não devem ser somados. Operações em aberto são marcadas ao último fechamento e ficam fora da contagem de vitórias.",
    ]

    def pct(x):
        return f"{x:.2f}%".replace(".", ",")

    def table(title, data):
        lines.extend(
            [
                "",
                "## " + title,
                "",
                "Versão | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Dias com posição | USDT finais",
                "---|---|---|---:|---:|---:|---:|---:|---:",
            ]
        )
        for x in data.itertuples():
            lines.append(
                f"{x.model} | {x.start[:10]} a {x.end[:10]} | {x.scenario} | {pct(x.total_return_pct)} | {pct(x.max_drawdown_pct)} | {x.wins}/{x.closed} | {x.open} | {pct(x.time_in_market_pct)} | {x.final_equity:.2f}"
            )

    standard = df[df.scenario == "base"]
    table(
        "Períodos completos",
        standard[~standard.period.str.isnumeric()].sort_values(["period", "model"]),
    )
    table(
        "Por ano",
        standard[standard.period.str.isnumeric()].sort_values(["period", "model"]),
    )
    table(
        "Robustez",
        df[(df.model != "Filtros") & (df.scenario != "base")].sort_values(
            ["period", "scenario", "model"]
        ),
    )
    lines.extend(
        [
            "",
            "O teste de concentração remove a posteriori as duas melhores operações encerradas por retorno percentual, sem alterar as demais datas. O teste de atraso usa aberturas de velas de quatro horas no último período comum aos três ativos.",
            "",
            "## Resultado por ativo em 2025–2026",
            "",
            "Versão | Ativo | Fechadas | Vitórias | Lucro líquido em USDT",
            "---|---|---:|---:|---:",
        ]
    )
    for (m, s), t in trades[trades.status == "closed"].groupby(["model", "symbol"]):
        lines.append(f"{m} | {s} | {len(t)} | {(t.pnl > 0).sum()} | {t.pnl.sum():+.4f}")
    table(
        "Efeito dos filtros nos três ativos",
        df[df.model == "Filtros"].sort_values("period", kind="stable"),
    )
    lines.extend(
        [
            "",
            "Sem força relativa, o desempate privilegia o RSI mais baixo. Sem filtros adicionais, permanecem a SMA100 e o RSI de cada ativo. Estes cenários servem para avaliar os filtros e não integram o consenso.",
            "",
            "[Resumo CSV](summary.csv) · [Operações recentes](trades.csv) · [Sinais V4](signals.csv) · [Sinais V4 20d](signals_20d.csv) · [Patrimônio](equity.csv)",
        ]
    )
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    folder = ROOT / "results" / "reversal_v4"
    run(load_history()[0], folder)
    print(folder / "report.md")
