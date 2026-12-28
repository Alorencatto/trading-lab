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
from crypto_lab.research.evaluator import btc_reference, cross_universe_eval, evaluate_blind_test, evaluate_spec  # noqa: E402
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
    r = evaluate_spec(ens, data, keep_equity=True, target_fn=fn, ext_data=ext)
    r["blind_test"] = evaluate_blind_test(ens, data, ext_data=ext, target_fn=fn)
    return r


def row(name, r):
    bt = r.get("blind_test") or {}
    c4 = bt.get("core4") or r.get("val", {})
    ex = bt.get("ex_sol") or r.get("ex_sol", {}).get("val", {})
    st = bt.get("stress_2x") or r.get("stress_2x", {}).get("val", {})
    e8 = bt.get("ext8") or {}
    return {
        "estrategia": name,
        "status_gates_core4": r.get("status"),
        "train_return_pct": r["train"]["total_return_pct"],
        "train_sharpe": r["train"]["sharpe"],
        "train_max_dd_pct": r["train"]["max_drawdown_pct"],
        "val_return_pct": r["val"]["total_return_pct"],
        "val_sharpe": r["val"]["sharpe"],
        "oos_return_pct": c4.get("total_return_pct"),
        "oos_sharpe": c4.get("sharpe"),
        "oos_max_dd_pct": c4.get("max_drawdown_pct"),
        "ex_sol_oos_return_pct": ex.get("total_return_pct"),
        "stress2x_oos_return_pct": st.get("total_return_pct"),
        "ext8_oos_return_pct": e8.get("total_return_pct"),
        "ext8_oos_sharpe": e8.get("sharpe"),
        "ext8_oos_dd_pct": e8.get("max_drawdown_pct"),
        "full_max_dd_pct": r["full"]["max_drawdown_pct"],
    }


def build_diversified_ensemble() -> dict | None:
    """Monta automaticamente um ensemble diversificado pegando a melhor estratégia APROVADA
    de cada família distinta de sinal (até 3 famílias), com pesos iguais."""
    from crypto_lab.research.loop import read_experiments

    by_name: dict[str, dict] = {}
    for rec in read_experiments(RESEARCH_DIR / "experiments.jsonl"):
        if rec.get("status") == "APROVADA" and "spec" in rec and "name" in rec:
            by_name[rec["name"]] = rec
    approved = sorted(by_name.values(), key=lambda r: r.get("research_score", -1e9), reverse=True)

    picked: list[dict] = []
    seen_families: set[str] = set()
    for r in approved:
        fam = r["spec"]["signal_type"]
        # Trata dual_momentum e risk_adj_momentum como a mesma macro-família de rotação semanal
        macro_fam = "momentum_rotation" if fam in ("dual_momentum", "risk_adj_momentum") else fam
        if macro_fam in seen_families:
            continue
        seen_families.add(macro_fam)
        picked.append(r)
        if len(picked) == 3:
            break
    if len(picked) < 2:
        return None
    n = len(picked)
    base_w = round(1.0 / n, 2)
    weights = [base_w] * (n - 1)
    weights.append(round(1.0 - sum(weights), 2))
    desc = " + ".join(f"{int(round(w * 100))}% {r['name']}" for r, w in zip(picked, weights))
    return {
        "name": "ensemble_diversified",
        "description": desc,
        "components": [{"spec": r["name"], "weight": w} for r, w in zip(picked, weights)],
    }


def main() -> None:
    data = load_data()
    ext = load_extended_data()
    results = {}
    curves = {}

    raw_ensembles = list(ENSEMBLES)
    div = build_diversified_ensemble()
    if div is not None:
        raw_ensembles.append(div)

    ensembles = [validate_ensemble(e) for e in raw_ensembles]
    ens_names = [e.name for e in ensembles]
    for ens in ensembles:
        r = evaluate_ensemble(ens, data, ext)
        results[ens.name] = r
        curves[ens.name] = r["_equity_dev"]
        save_ensemble(ens, RESEARCH_DIR / "ensembles" / f"{ens.name}.json")

    comp_names = list(dict.fromkeys([KELTNER, DUAL, EMA] + [s.name for e in ensembles for s, _ in e.components]))
    for name in comp_names:
        spec = resolve_component(name)
        r = evaluate_spec(spec, data, keep_equity=True, ext_data=ext)
        r["blind_test"] = evaluate_blind_test(spec, data, ext_data=ext)
        results[name] = r
        curves[name] = r["_equity_dev"]

    btc = btc_reference(data)
    curves["Buy & Hold BTC"] = btc["_equity_dev"]

    ordered_names = ens_names + [n for n in comp_names if n not in ens_names]
    rows = [row(n, results[n]) for n in ordered_names]
    b = btc
    rows.append({
        "estrategia": "Buy & Hold BTC", "status_gates_core4": "referência",
        "train_return_pct": b["train"]["total_return_pct"], "train_sharpe": b["train"]["sharpe"],
        "train_max_dd_pct": b["train"]["max_drawdown_pct"],
        "oos_return_pct": b["blind_test"]["core4"]["total_return_pct"], "oos_sharpe": b["blind_test"]["core4"]["sharpe"],
        "oos_max_dd_pct": b["blind_test"]["core4"]["max_drawdown_pct"],
    })
    df = pd.DataFrame(rows)
    df.to_csv(RESEARCH_DIR / "ensemble_summary.csv", index=False)

    # Escolha do ensemble padrão: maior Sharpe na validação (2023-07-01 a 2024-12-31) entre os aprovados nos gates; desempate pelo DD mais raso na validação.
    def key(n):
        r = results[n]
        return (1 if r.get("status") == "APROVADA" else 0, r["val"]["sharpe"], r["val"]["max_drawdown_pct"])
    best = max(ens_names, key=key)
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
              "(critério: maior Sharpe na validação de 2023-07-01 a 2024-12-31 entre os aprovados nos gates; desempate pelo drawdown mais raso na validação).", "",
              "Paper trading: `python scripts/paper_trade.py --strategy ensemble --once`.", "",
              "Gráfico: `results/ensemble_vs_components.png`."]
    (RESEARCH_DIR / "ensemble_report.md").write_text("\n".join(lines) + "\n")

    fig, ax = plt.subplots(figsize=(14, 8), dpi=160)
    styles = {
        "ensemble_diversified": ("#17becf", "-", 2.6),
        "ensemble_2way": ("#d62728", "-", 2.4),
        "ensemble_3way": ("#9467bd", "-", 2.4),
        KELTNER: ("#1f77b4", "--", 1.4),
        DUAL: ("#2ca02c", "--", 1.4),
        EMA: ("#ff7f0e", "--", 1.4),
        "Buy & Hold BTC": ("#7f7f7f", "-", 1.4),
    }
    fallback_colors = ["#8c564b", "#e377c2", "#bcbd22"]
    extra_idx = 0
    for name, eq in curves.items():
        if name in styles:
            c, ls, lw = styles[name]
        else:
            c, ls, lw = fallback_colors[extra_idx % len(fallback_colors)], "--", 1.3
            extra_idx += 1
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
