#!/usr/bin/env python3
"""Reproduz a comparação de reversões com o cache local, sem acessar carteiras."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import SYMBOLS, load_ohlcv
from crypto_lab.engine import FEE, SLIPPAGE, run_backtest
from crypto_lab.research.reversal import BTC, V2, VARIANTS, signals


def load_history():
    cutoff = pd.Timestamp.now(tz="UTC").normalize()
    core = {s: load_ohlcv(s, "1d") for s in SYMBOLS}
    end = min(cutoff - pd.Timedelta(days=1), *(d.index[-1] for d in core.values()))
    idx = pd.date_range(pd.Timestamp("2021-01-01", tz="UTC"), end, freq="D", tz="UTC")
    for sym, d in core.items():
        trimmed = d.loc[idx[0] : end]
        if not trimmed.index.equals(idx) or not np.isfinite(trimmed).all().all():
            raise ValueError(f"Histórico diário incompleto em {sym}")
        core[sym] = trimmed
    intraday = load_ohlcv(BTC, "4h")
    delay = intraday.loc[intraday.index.hour == 8, "open"].copy()
    delay.index = delay.index.normalize()
    delay = delay.loc[idx[0] : end]
    if (
        not delay.index.equals(idx[: len(delay)])
        or not np.isfinite(delay).all()
        or delay.empty
        or delay.index[-1] < pd.Timestamp("2025-01-02", tz="UTC")
    ):
        raise ValueError("Verifique o cache de BTC às 08h UTC.")
    return core, delay


def run(core, delay, out):
    out.mkdir(parents=True, exist_ok=True)
    btc = core[BTC]
    dates = btc.index
    first = str(dates[70].date())
    last = str(dates[-1].date())
    periods = {
        "desenvolvimento": (first, "2024-12-31"),
        "avaliacao": ("2025-01-01", last),
        "total": (first, last),
    }
    yearly = {
        str(y): (max(f"{y}-01-01", first), min(f"{y}-12-31", last))
        for y in range(2021, dates[-1].year + 1)
    }
    delayed = btc.loc[delay.index].assign(open=delay)
    rows, trades, curves = [], [], {}

    def simulate(name, frame, period, bounds, scenario="base", quotes=btc, cost=1):
        start, end = bounds
        result = run_backtest(
            {BTC: quotes},
            frame[["target"]].rename(columns={"target": BTC}),
            start=start,
            end=end,
            initial_capital=15,
            fee=FEE * cost,
            slippage=SLIPPAGE * cost,
        )
        closed = result.trades.query("status == 'closed'")
        rows.append(
            {
                "model": name,
                "period": period,
                "scenario": scenario,
                "closed": len(closed),
                "wins": int((closed.pnl > 0).sum()),
                "open": len(result.trades) - len(closed),
                **{
                    k: v
                    for k, v in result.metrics.items()
                    if k not in ("win_rate_pct", "profit_factor")
                },
            }
        )
        if scenario == "base" and period == "total":
            curves[name] = result.equity
            if name in VARIANTS:
                t = result.trades.copy()
                t["model"] = name
                t["signal_date"] = t.entry_time - pd.Timedelta(days=1)
                t["exit_reason"] = [
                    frame.at[x.exit_time - pd.Timedelta(days=1), "action"]
                    if x.status == "closed"
                    else "Em aberto"
                    for x in t.itertuples()
                ]
                trades.append(t)

    frames = {k: signals(core, k) for k in VARIANTS}
    for name, w in [("caixa", 0.0), ("btc50", 0.5), ("btc100", 1.0)]:
        frames[name] = pd.DataFrame({"target": w}, index=dates)
    for name, f in frames.items():
        for p, b in periods.items():
            simulate(name, f, p, b)
            if name in VARIANTS:
                simulate(name, f, p, b, "custos2x", cost=2)
        if name in ("v1", V2, "btc50", "btc100"):
            for p, b in yearly.items():
                simulate(name, f, p, b)
            # Mesmo horizonte para os dois horários, inclusive se faltar a última vela de 4h.
            b = ("2025-01-01", str(delay.index[-1].date()))
            simulate(name, f, "atraso", b, "00UTC")
            simulate(name, f, "atraso", b, "08UTC", delayed)
    for limit, days in [(0.25, 3), (0.35, 3), (0.30, 2), (0.30, 4)]:
        f = signals(core, V2, limit=limit, patience=days)
        for p in ("desenvolvimento", "avaliacao"):
            simulate(V2, f, p, periods[p], f"limite{limit:.0%}_{days}d")
    # Diagnóstico ex post de concentração. Zera o alvo dos dois melhores trades
    # completos sem deslocar o calendário dos demais sinais.
    winners = pd.concat(trades, ignore_index=True)
    best = winners[
        (winners.model == V2) & (winners.status == "closed") & (winners.pnl > 0)
    ].nlargest(2, "return_pct")
    if len(best) == 2:
        reduced = frames[V2].copy()
        for t in best.itertuples():
            reduced.loc[
                t.signal_date : t.exit_time - pd.Timedelta(days=1), "target"
            ] = 0.0
        simulate(V2, reduced, "total", periods["total"], "sem_duas_melhores")
    summary = pd.DataFrame(rows)
    summary.to_csv(out / "summary.csv", index=False)
    pd.concat(trades, ignore_index=True).to_csv(out / "trades.csv", index=False)
    pd.DataFrame(curves).to_csv(out / "equity.csv", index_label="date")
    frames[V2].to_csv(out / "signals_v2.csv")
    chart(summary, curves, out)
    report(summary, out)


def chart(summary, curves, out):
    from matplotlib.figure import Figure
    from matplotlib.ticker import PercentFormatter

    fig = Figure(figsize=(10, 6), layout="constrained")
    top, bottom = fig.subplots(2, 1, gridspec_kw={"height_ratios": [1.3, 1]})
    top.set_title("Patrimônio de 15 USDT após custos", loc="left", weight="bold")
    bottom.set_title("Retorno por ano com reinício em caixa", loc="left", weight="bold")
    top.axhline(15, ls="--", color="#8795a1", lw=1)
    top.axvline(pd.Timestamp("2025-01-01", tz="UTC"), ls=":", color="#8795a1")
    bottom.axhline(0, color="#8795a1", lw=1)
    annual = summary[summary.period.str.isnumeric()]
    for name, label, color, offset in [
        ("v1", "V1", "#64748b", -0.18),
        (V2, "V2 combinada", "#087c72", 0.18),
    ]:
        eq = curves[name]
        top.plot(eq.index, eq, label=label, color=color, lw=1.7)
        rows = annual[annual.model == name]
        bottom.bar(
            rows.period.astype(int) + offset,
            rows.total_return_pct,
            width=0.35,
            color=color,
        )
    top.legend(ncol=2, loc="upper left", frameon=False)
    bottom.yaxis.set_major_formatter(PercentFormatter(xmax=100, decimals=0))
    for ax in (top, bottom):
        ax.spines[["right", "top", "left"]].set_visible(False)
        ax.grid(axis="y", alpha=0.2)
        ax.set_axisbelow(True)
    fig.savefig(out / "comparison.png", dpi=160)


def report(summary, out):
    lines = [
        "# Reversão antecipada de BTC · comparação histórica",
        "",
        "A v2 combina limite de queda e saída por invalidação. Foi escolhida em 2021–2024 antes de comparar as variantes em 2025–2026. O histórico recente da v1 já era conhecido. A comparação é exploratória.",
        "",
        "![Patrimônio e retornos anuais das duas versões](comparison.png)",
        "",
        "A v2 aparece como combinada nas tabelas. Aceita queda de 15% a 30% e encerra se o fechamento voltar ao nível rompido ou abaixo dele, ou se no terceiro dia não superar o fechamento do sinal. As variantes queda_moderada e invalidacao isolam essas mudanças. A variante recuperacao_ema exige retomada da EMA10 e rompimento da máxima da véspera, com invalidação e sem limite superior de queda.",
        "",
        "Os valores de retorno e queda máxima estão em %. Cada recorte reinicia com 15 USDT e aplica o alvo da véspera na abertura. As posições em aberto são marcadas a mercado. Vitórias contam somente operações fechadas.",
        "",
        "A entrada usa 50% do capital. BTC50 compra com metade do capital e mantém. Caixa rende zero. Custos de 0,10% de taxa e 0,05% de slippage por lado. Sem arredondamento de lotes ou mínimo de ordem.",
    ]

    recent = summary[
        (summary.period == "avaliacao") & (summary.scenario == "base")
    ].set_index("model")
    lines.extend(["", "## Participação no mercado", ""])
    for k, label in [("v1", "V1"), (V2, "V2")]:
        x = recent.loc[k]
        lines.append(
            f"- {label} desde 2025 · {x.time_in_market_pct:.2f}% dos dias com BTC e exposição média de {x.exposure_pct:.2f}% do patrimônio.".replace(
                ".", ","
            ).rstrip(",")
        )
    lines.extend(
        [
            "",
            "Menos dias em posição também reduzem o risco. O teste não separa completamente esse efeito da qualidade das entradas.",
        ]
    )

    def table(title, selection):
        lines.extend(
            [
                "",
                "## " + title,
                "",
                "Modelo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Capital final",
                "---|---|---|---:|---:|---:|---:|---:",
            ]
        )
        for x in selection.itertuples():
            lines.append(
                f"{x.model} | {x.start[:10]} a {x.end[:10]} | {x.scenario} | {x.total_return_pct:+.2f} | {x.max_drawdown_pct:.2f} | {x.wins}/{x.closed} | {x.open} | {x.final_equity:.2f}".replace(
                    ".", ","
                )
            )

    for p, title in [
        ("avaliacao", "Avaliação recente"),
        ("desenvolvimento", "Desenvolvimento"),
        ("total", "Série contínua"),
    ]:
        table(title, summary[(summary.period == p) & (summary.scenario == "base")])
    table(
        "Concentração da v2 sem as duas melhores operações encerradas",
        summary[summary.scenario == "sem_duas_melhores"],
    )
    lines.extend(
        [
            "",
            "Diagnóstico feito a posteriori. Retira as duas maiores altas percentuais entre as operações fechadas e mantém as demais datas. Não é uma regra de negociação.",
        ]
    )
    table(
        "Anos isolados", summary[summary.period.str.isnumeric()].sort_values("period")
    )
    table(
        "Custos dobrados",
        summary[(summary.scenario == "custos2x") & summary.model.isin(["v1", V2])],
    )
    table(
        "Execução na abertura ou oito horas depois, em UTC",
        summary[summary.period == "atraso"],
    )
    table(
        "Sensibilidade da v2 ao limite de queda e ao prazo de progresso",
        summary[summary.scenario.str.startswith("limite")],
    )
    lines.extend(
        [
            "",
            "O teste de atraso usa a abertura das 08h UTC nas compras e vendas, sem mudar a vela de decisão. Não estima a execução intradiária do stop. O modelo avalia saídas somente ao fechamento.",
            "",
            "Arquivos de apoio · [Resumo](summary.csv) · [Operações contínuas](trades.csv) · [Patrimônio diário](equity.csv) · [Sinais da v2](signals_v2.csv)",
        ]
    )
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    output = ROOT / "results" / "reversal"
    run(*load_history(), output)
    print(output / "report.md")
