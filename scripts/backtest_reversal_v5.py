#!/usr/bin/env python3
"""Reproduz V5, análise de risco e validação. Só lê os caches de mercado."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from matplotlib.figure import Figure

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from backtest_reversal import load_history
from backtest_reversal_v4 import delay_quotes

from crypto_lab.research.reversal_v5 import (
    BTC,
    START,
    monte_carlo,
    prepare,
    replay,
    snapshot,
    stress_tests,
    walk_forward,
)

CAPITAL = 15.0
MODELS = ("V3", "V4 20d", "V5")


def explain(trades, core):
    """Atribuição aditiva e contrafactuais separados, nunca usados como sinais."""
    history = []
    for t in trades.itertuples():
        d = core[t.asset]
        btc = core[BTC]
        if t.status == "fechada":
            benchmark_exit = btc.at[t.exit, "open"]
            tomorrow = t.exit + pd.Timedelta(days=1)
            extra = (
                t.qty * (d.at[tomorrow, "open"] - t.exit_price)
                if tomorrow in d.index
                else None
            )
        else:
            benchmark_exit = btc.close.iloc[-1]
            extra = None
        btc_window = (
            t.qty * t.entry_price * (benchmark_exit / btc.at[t.entry, "open"] - 1)
        )
        history.append(
            {
                "entry": t.entry,
                "symbol": t.asset,
                "btc_window": btc_window,
                "selection": t.gross - btc_window,
                "fees": t.fees,
                "slippage": t.slippage,
                "net": t.net,
                "entry_gap": t.qty * (t.entry_price - d.at[t.signal, "close"]),
                "extra_day": extra,
            }
        )
    return pd.DataFrame(history)


def run(core, out):
    out.mkdir(parents=True, exist_ok=True)
    h = prepare(core)
    budgets, folds = walk_forward(h, CAPITAL)
    end = str(h.dates[-1].date())
    delayed = delay_quotes(core)
    paired = str(next(iter(delayed.values())).index[-1].date())
    prices = {s: d.open.to_numpy() for s, d in delayed.items()}
    scores = []
    trials = {}

    def test(model, period, start, finish, scenario="base", **kw):
        result = replay(h, start, finish, CAPITAL, mode=model, budgets=budgets, **kw)
        scores.append(
            {
                "model": model,
                "period": period,
                "start": start,
                "end": finish,
                "scenario": scenario,
                **result.metrics,
            }
        )
        return result

    periods = {
        "recente": ("2025-01-01", end),
        "anterior": (START, "2024-12-31"),
        "walk-forward": ("2023-01-01", end),
        "total": (START, end),
    }
    for model in MODELS:
        for label, (a, b) in periods.items():
            trials[model, label] = test(model, label, a, b)
        for year in range(2023, h.dates[-1].year + 1):
            test(model, str(year), f"{year}-01-01", min(f"{year}-12-31", end))
        test(model, "recente", "2025-01-01", end, "custos 2×", costs=2)
        test(model, "atraso", "2025-01-01", paired, "00h UTC")
        test(model, "atraso", "2025-01-01", paired, "08h UTC", execution=prices)
        test(
            model,
            "atraso",
            "2025-01-01",
            paired,
            "08h e custos 2×",
            execution=prices,
            costs=2,
        )
    for model in ("fixo", "sem_z"):
        test(model, "recente", "2025-01-01", end)
        test(model, "walk-forward", "2023-01-01", end)
    summary = pd.DataFrame(scores)
    summary.to_csv(out / "summary.csv", index=False)
    for fold in folds:
        m = summary[
            (summary.model == "V5") & (summary.period == str(fold["year"]))
        ].iloc[0]
        fold.update(
            test_start=m.start,
            test_end=m.end,
            test_return=m.return_pct,
            test_dd=m.dd_pct,
            closed=m.closed,
        )
    pd.DataFrame(folds).to_csv(out / "walk_forward.csv", index=False)
    equity = pd.DataFrame({m: trials[m, "recente"].daily.equity for m in MODELS})
    equity.to_csv(out / "equity.csv")
    recent = trials["V5", "recente"]
    recent.daily.to_csv(out / "daily.csv")
    recent.trades.to_csv(out / "trades.csv", index=False)
    impact = explain(recent.trades, core)
    impact.to_csv(out / "timing.csv", index=False)
    pd.DataFrame(recent.skips, columns=["date", "asset", "reason"]).to_csv(
        out / "skipped.csv", index=False
    )
    mc = pd.DataFrame(
        [
            {
                "model": m,
                **monte_carlo(trials[m, "walk-forward"].daily.equity, CAPITAL, block=b),
            }
            for m in MODELS
            for b in (7, 14, 28)
        ]
    )
    mc.to_csv(out / "monte_carlo.csv", index=False)
    attr = []
    for col in ("asset", "source", "reason"):
        for name, part in recent.trades.groupby(col):
            attr.append(
                {
                    "group": col,
                    "name": name,
                    "count": len(part),
                    **part[["gross", "fees", "slippage", "net"]].sum().to_dict(),
                }
            )
    attribution = pd.DataFrame(attr)
    attribution.to_csv(out / "attribution.csv", index=False)
    shocks = []
    for day, r in recent.daily.iterrows():
        exp = {r.asset: r.weight} if r.asset else {}
        shocks.append(
            {
                "date": day,
                "asset": r.asset,
                "equity": r.equity,
                **stress_tests(r.equity, exp),
            }
        )
    stress = pd.DataFrame(shocks)
    stress.to_csv(out / "stress.csv", index=False)
    risk = snapshot(core, CAPITAL)
    (out / "risk.json").write_text(
        json.dumps(risk, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    daily_ret = equity.pct_change(fill_method=None)
    daily_ret.iloc[0] = equity.iloc[0] / CAPITAL - 1
    corr = daily_ret.corr()
    corr.to_csv(out / "correlation.csv")
    chart(equity, recent, out)
    report(summary, attribution, mc, folds, stress, corr, impact, out)


def chart(eq, sim, out):
    fig = Figure(figsize=(10, 6), layout="constrained")
    top, bottom = fig.subplots(
        2, 1, sharex=True, gridspec_kw={"height_ratios": [2.1, 1]}
    )
    top.set_title(
        "Patrimônio após custos · início com 15 USDT", loc="left", weight="bold"
    )
    top.axhline(15, ls="--", color="#8995a1", lw=1)
    for model, color in zip(MODELS, ["#64748b", "#ba6427", "#007867"]):
        top.plot(
            eq.index,
            eq[model],
            label=model,
            color=color,
            lw=2 if model == "V5" else 1.3,
        )
    top.legend(frameon=False, loc="upper left", ncol=3)
    bottom.set_title("V5 · exposição efetiva no fechamento (%)", loc="left")
    for sym, color in zip(
        ["BTC/USDT", "ETH/USDT", "BNB/USDT"], ["#007867", "#6855ad", "#ba6427"]
    ):
        series = sim.daily.weight.where(sim.daily.asset == sym, 0) * 100
        bottom.bar(series.index, series, width=2, color=color, label=sym.split("/")[0])
    bottom.set_ylim(0, 75)
    bottom.legend(frameon=False, ncol=3, loc="upper left")
    for ax in (top, bottom):
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.grid(axis="y", alpha=0.2)
        ax.set_axisbelow(True)
    fig.savefig(out / "comparison.png", dpi=160)


def report(df, attr, mc, folds, stress, corr, impact, out):
    def n(x, d=2):
        return f"{x:.{d}f}".replace(".", ",")

    lines = [
        "# V5 · combinação adaptativa de V3 e V4 20d",
        "",
        "Simulação local de 15 USDT. Cada recorte começa em caixa e aceita apenas sinais novos. A exposição inicial nunca supera 50%. A comparação inclui os mesmos lotes e mínimo de ordem em todos os modelos. As versões anteriores admitiam alvos já abertos no começo do período.",
        "",
        "![Patrimônio e exposição](comparison.png)",
        "",
        "Se os três ativos estiverem acima das médias de 100 dias, um conflito de entradas favorece V4 20d. Nos demais casos, prevalece V3. A V5 segue a saída do modelo escolhido e não abre uma segunda posição. Se o primeiro candidato não atingir o mínimo, verifica o segundo.",
        "",
        "O tamanho respeita o teto de 50%, a meta anual dividida pela volatilidade de 20 dias e um orçamento de 6% para a perda média na cauda de 1%. Quando o Z-Score de 20 dias supera −0,5 ou é indefinido, aplica-se um desconto de 20%. Mínimo de 5 USDT e passos hipotéticos de 0,00001 BTC, 0,0001 ETH e 0,001 BNB.",
        "",
        "As regras foram desenvolvidas com acesso ao histórico. A validação cronológica separa a calibração anual dos dados futuros, mas não elimina o viés de pesquisa. Nenhuma ordem foi enviada.",
    ]

    def table(title, part):
        lines.extend(
            [
                "",
                "## " + title,
                "",
                "Modelo | Janela | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Bloqueios | Saldo USDT",
                "---|---|---|---:|---:|---:|---:|---:",
            ]
        )
        for x in part.itertuples():
            lines.append(
                f"{x.model} | {x.start} a {x.end} | {x.scenario} | {n(x.return_pct)}% | {n(x.dd_pct)}% | {x.wins}/{x.closed} | {x.skipped} | {n(x.final)}"
            )

    table(
        "Período recente e efeito dos componentes",
        df[(df.period == "recente") & (df.scenario == "base")],
    )
    lines.extend(
        [
            "",
            "Fixo combina os modelos com 50% por entrada. Sem Z usa o tamanho ajustado a risco. V5 também reduz o tamanho em 20% quando a correção é fraca ou o Z-Score não está disponível.",
            "",
            f"Correlação entre retornos diários da V3 e V4 20d, incluindo dias em caixa, de {n(corr.loc['V3', 'V4 20d'], 3)}. Os sinais coincidentes em BTC viram uma única posição.",
        ]
    )
    table(
        "Custos e execução atrasada",
        df[df.scenario != "base"].sort_values(["scenario", "model"]),
    )
    lines.extend(
        [
            "",
            "As simulações às 08h UTC usam preços de abertura de velas de quatro horas até a última data comum. Slippage de 0,05% e taxa de 0,10% por lado no cenário base.",
            "",
            "## Atribuição da V5 desde 2025",
            "",
            "Cada agrupamento explica o mesmo resultado. Não somar grupos diferentes. Bruto é a variação do preço sem custos. Líquido deduz taxas e slippage. Posições abertas ficam marcadas ao último fechamento.",
            "",
            "Grupo | Categoria | Quantidade | Bruto | Taxas | Slippage | Líquido (USDT)",
            "---|---|---:|---:|---:|---:|---:",
        ]
    )
    for x in attr.itertuples():
        lines.append(
            f"{x.group} | {x.name} | {x.count} | {n(x.gross, 4)} | {n(x.fees, 4)} | {n(x.slippage, 4)} | {n(x.net, 4)}"
        )
    lines.extend(
        [
            "",
            "## Seleção de ativo e momento de execução",
            "",
            f"Se cada posição tivesse usado BTC com o mesmo nocional e nas mesmas datas, o resultado bruto seria {n(impact.btc_window.sum(), 4)} USDT. O efeito da escolha dos ativos foi de {n(impact.selection.sum(), 4)} USDT. Após taxas e slippage, o resultado foi {n(impact.net.sum(), 4)} USDT.",
            "",
            f"Em {impact.extra_day.count()} saídas com dados no dia seguinte, o efeito bruto de aguardar outra abertura seria de {n(impact.extra_day.sum(), 4)} USDT. É um diagnóstico isolado, sem restrições de capital entre operações. Não somar ao resultado. O [detalhe por operação](timing.csv) inclui também a diferença entre o fechamento do sinal e a abertura da compra.",
            "",
            "## Choques aplicados às posições históricas da V5 desde 2025",
            "",
            "Cada cenário é aplicado separadamente ao saldo de cada fechamento. Caixa em USDT constante. Sem liquidação intradiária ou garantia de stop.",
            "",
        ]
    )
    for col in stress.columns[3:]:
        series = stress[col]
        i = series.abs().idxmax()
        lines.append(
            f"- {col} · maior impacto de {n(series[i], 3)} USDT em {stress.date[i].date()}."
        )
    table(
        "Comparação histórica",
        df[df.period.isin(["anterior", "walk-forward", "total"])].sort_values(
            ["period", "model"]
        ),
    )
    lines.extend(
        [
            "",
            "## Calibração anual com treino expansivo",
            "",
            "Escolha entre metas de volatilidade de 20%, 25% e 30% pelo retorno acumulado menos a magnitude da queda máxima até dezembro anterior. A meta vale para sinais do novo ano. A primeira abertura respeita o sinal da véspera. Os anos isolados reiniciam em caixa e não se somam.",
            "",
            "Treino até | Ano | Meta | Retorno | Queda máxima | Fechadas",
            "---|---|---:|---:|---:|---:",
        ]
    )
    for x in folds:
        lines.append(
            f"{x['train_end']} | {x['year']} | {n(100 * x['budget'], 0)}% | {n(x['test_return'])}% | {n(x['test_dd'])}% | {x['closed']}"
        )
    lines.extend(
        [
            "",
            "## Monte Carlo · horizonte de 365 dias",
            "",
            "5.000 trajetórias por configuração. Blocos circulares dos retornos líquidos diários desde 2023, incluindo dias em caixa. As trajetórias não recalculam lotes, sinais ou regimes. P5 da queda máxima representa o extremo mais negativo. As frequências simuladas não são probabilidades calibradas do futuro.",
            "",
            "Modelo | Bloco | P5 | Mediana | P95 | Em perda | Queda máxima P5",
            "---|---:|---:|---:|---:|---:|---:",
        ]
    )
    for x in mc.itertuples():
        lines.append(
            f"{x.model} | {x.block} dias | {n(x.p05_pct)}% | {n(x.median_pct)}% | {n(x.p95_pct)}% | {n(x.loss_pct)}% | {n(x.dd05_pct)}%"
        )
    lines.extend(
        [
            "",
            "[Resultados](summary.csv) · [Operações](trades.csv) · [Bloqueios](skipped.csv) · [Atribuição](attribution.csv) · [Cenários](stress.csv) · [Treino anual](walk_forward.csv) · [Monte Carlo](monte_carlo.csv) · [Risco atual](risk.json)",
        ]
    )
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    output = ROOT / "results" / "reversal_v5"
    run(load_history()[0], output)
    print(output / "report.md")
