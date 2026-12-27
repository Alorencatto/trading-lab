#!/usr/bin/env python3
"""Compara portfólios combinados (ensembles) com seus componentes e Buy & Hold BTC."""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.research.dsl import validate_spec  # noqa: E402
from crypto_lab.research.ensemble import (  # noqa: E402
    generate_ensemble_targets,
    resolve_component,
    save_ensemble,
    validate_ensemble,
)
from crypto_lab.research.evaluator import btc_reference, cross_universe_eval, evaluate_spec  # noqa: E402
from crypto_lab.research.loop import RESEARCH_DIR, RESULTS_DIR, load_data, load_extended_data  # noqa: E402

KELTNER = "keltner_50_20_b25_btc_sma200"
DUAL = "dual_momentum_30_top2_asset_sma200_atr3"
EMA = "ema_10_50_btc_sma200"

ENSEMBLES = [
    {
        "name": "ensemble_2way",
        "description": "50% keltner_50_20_b25_btc_sma200 + 50% dual_momentum_30_top2_asset_sma200_atr3",
        "components": [{"spec": KELTNER, "weight": 0.5}, {"spec": DUAL, "weight": 0.5}],
    },
    {
        "name": "ensemble_3way",
        "description": "34% keltner_50_20_b25_btc_sma200 + 33% dual_momentum_30_top2_asset_sma200_atr3 + 33% ema_10_50_btc_sma200",
        "components": [{"spec": KELTNER, "weight": 0.34}, {"spec": DUAL, "weight": 0.33}, {"spec": EMA, "weight": 0.33}],
    },
]


def fmt(x, nd=2):
    if x is None:
        return "—"
    return f"{x:.{nd}f}".replace(".", ",")


def evaluate_ensemble(ens, data, ext):
    fn = lambda _spec, d: generate_ensemble_targets(ens, d)  # noqa: E731
    r = evaluate_spec(ens, data, keep_equity=True, target_fn=fn)
    r["cross_universe"] = cross_universe_eval(ens, ext, target_fn=fn)
    return r


def row(name, r):
    cu = r.get("cross_universe", {})
    return {
        "estrategia": name,
        "status_gates_core4": r.get("status"),
        "train_return_pct": r["train"]["total_return_pct"],
        "train_sharpe": r["train"]["sharpe"],
        "train_max_dd_pct": r["train"]["max_drawdown_pct"],
        "oos_return_pct": r["oos"]["total_return_pct"],
        "oos_sharpe": r["oos"]["sharpe"],
        "oos_max_dd_pct": r["oos"]["max_drawdown_pct"],
        "ex_sol_oos_return_pct": r["ex_sol"]["oos"]["total_return_pct"],
        "stress2x_oos_return_pct": r["stress_2x"]["oos"]["total_return_pct"],
        "ext8_oos_return_pct": cu.get("ext8_oos_return"),
        "ext8_oos_sharpe": cu.get("ext8_oos_sharpe"),
        "ext8_oos_dd_pct": cu.get("ext8_oos_dd"),
        "full_max_dd_pct": r["full"]["max_drawdown_pct"],
    }


def main() -> None:
    data = load_data()
    ext = load_extended_data()
    results = {}
    curves = {}

    ensembles = [validate_ensemble(e) for e in ENSEMBLES]
    for ens in ensembles:
        r = evaluate_ensemble(ens, data, ext)
        results[ens.name] = r
        curves[ens.name] = r["_equity_full"]
        save_ensemble(ens, RESEARCH_DIR / "ensembles" / f"{ens.name}.json")

    for name in (KELTNER, DUAL, EMA):
        spec = resolve_component(name)
        r = evaluate_spec(spec, data, keep_equity=True)
        r["cross_universe"] = cross_universe_eval(spec, ext)
        results[name] = r
        curves[name] = r["_equity_full"]

    btc = btc_reference(data)
    curves["Buy & Hold BTC"] = btc["_equity_full"]

    rows = [row(n, results[n]) for n in ("ensemble_2way", "ensemble_3way", KELTNER, DUAL, EMA)]
    b = btc
    rows.append({
        "estrategia": "Buy & Hold BTC", "status_gates_core4": "referência",
        "train_return_pct": b["train"]["total_return_pct"], "train_sharpe": b["train"]["sharpe"],
        "train_max_dd_pct": b["train"]["max_drawdown_pct"],
        "oos_return_pct": b["oos"]["total_return_pct"], "oos_sharpe": b["oos"]["sharpe"],
        "oos_max_dd_pct": b["oos"]["max_drawdown_pct"],
    })
    df = pd.DataFrame(rows)
    df.to_csv(RESEARCH_DIR / "ensemble_summary.csv", index=False)

    # Escolha do ensemble padrão: maior Sharpe no OOS; desempate pelo drawdown OOS mais raso.
    def key(n):
        r = results[n]
        return (r["oos"]["sharpe"], r["oos"]["max_drawdown_pct"])
    best = max(("ensemble_2way", "ensemble_3way"), key=key)
    chosen = next(e for e in ensembles if e.name == best)
    save_ensemble(chosen, RESEARCH_DIR / "ensemble_spec.json")

    lines = [
        "# Portfólio combinado (ensemble)", "",
        "Pesos-alvo combinados = média ponderada dos pesos-alvo dos componentes, calculada no fechamento de t "
        "e executada na abertura de t+1. Custos de 0,10% + 0,05% por lado incidem só sobre o rebalanceamento "
        "líquido do portfólio.", "",
        "| Estratégia | Gates core4 | Treino ret. | Treino Sharpe | Treino DD | OOS ret. | OOS Sharpe | OOS DD | Ex-SOL OOS | Custos 2× OOS | 8 pares OOS ret. | 8 pares OOS Sharpe | 8 pares OOS DD |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for x in rows:
        pct = lambda k: (fmt(x.get(k)) + "%") if x.get(k) is not None and not pd.isna(x.get(k)) else "—"  # noqa: E731
        num = lambda k: fmt(x.get(k)) if x.get(k) is not None and not pd.isna(x.get(k)) else "—"  # noqa: E731
        lines.append(
            f"| {x['estrategia']} | {x['status_gates_core4']} | {pct('train_return_pct')} | {num('train_sharpe')} | {pct('train_max_dd_pct')} | "
            f"{pct('oos_return_pct')} | {num('oos_sharpe')} | {pct('oos_max_dd_pct')} | {pct('ex_sol_oos_return_pct')} | "
            f"{pct('stress2x_oos_return_pct')} | {pct('ext8_oos_return_pct')} | {num('ext8_oos_sharpe')} | {pct('ext8_oos_dd_pct')} |"
        )
    lines += ["", f"Ensemble padrão salvo em `research/ensemble_spec.json`: **{best}** "
              "(critério: maior Sharpe no OOS; desempate pelo drawdown OOS mais raso).", "",
              "Paper trading: `python scripts/paper_trade.py --strategy ensemble --once`.", "",
              "Gráfico: `results/ensemble_vs_components.png`."]
    (RESEARCH_DIR / "ensemble_report.md").write_text("\n".join(lines) + "\n")

    fig, ax = plt.subplots(figsize=(14, 8), dpi=160)
    styles = {
        "ensemble_2way": ("#d62728", "-", 2.4),
        "ensemble_3way": ("#9467bd", "-", 2.4),
        KELTNER: ("#1f77b4", "--", 1.4),
        DUAL: ("#2ca02c", "--", 1.4),
        EMA: ("#ff7f0e", "--", 1.4),
        "Buy & Hold BTC": ("#7f7f7f", "-", 1.4),
    }
    for name, eq in curves.items():
        c, ls, lw = styles[name]
        ax.plot(eq.index, eq / 10_000 * 100, label=name, color=c, ls=ls, lw=lw)
    split = pd.Timestamp("2025-01-01", tz="UTC")
    ax.axvline(split, color="black", ls="--", lw=1.2)
    ax.set_yscale("log")
    ax.text(split, ax.get_ylim()[1] * 0.95, "  Início do OOS (01/01/2025)", va="top", fontsize=10)
    last = curves["Buy & Hold BTC"].index[-1]
    ax.set_title("Portfólios combinados vs componentes vs Buy & Hold BTC\n"
                 f"01/01/2021 a {last:%d/%m/%Y} (1d, Spot, 4 pares, custos 0,10% + 0,05% por lado)", fontsize=13)
    ax.set_xlabel("Data (UTC)")
    ax.set_ylabel("Patrimônio normalizado (início = 100, escala log)")
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%Y"))
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="upper left")
    fig.autofmt_xdate()
    fig.tight_layout()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(RESULTS_DIR / "ensemble_vs_components.png")
    plt.close(fig)

    pd.set_option("display.width", 250)
    print(df.to_string(index=False))
    print(f"Ensemble padrão: {best}")


if __name__ == "__main__":
    main()
