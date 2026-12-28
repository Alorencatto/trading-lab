#!/usr/bin/env python3
"""Research Loop: avalia hipóteses com separação estrita treino / validação / teste cego."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.engine import run_backtest  # noqa: E402
from crypto_lab.paper.runner import load_dotenv  # noqa: E402
from crypto_lab.research.dsl import save_spec, validate_spec  # noqa: E402
from crypto_lab.research.evaluator import (  # noqa: E402
    BLIND_TEST_START,
    TRAIN_END,
    TRAIN_START,
    VAL_END,
    VAL_START,
    btc_reference,
    cross_universe_eval,
    evaluate_baseline_donchian,
    evaluate_blind_test,
    evaluate_spec,
    walk_forward_reselection,
)
from crypto_lab.research.loop import (  # noqa: E402
    RESEARCH_DIR,
    RESULTS_DIR,
    choose_auto_mode,
    detect_llm,
    load_data,
    load_extended_data,
    read_experiments,
    run_evolution,
    run_llm_rounds,
    run_systematic,
)
from crypto_lab.research.signals import generate_targets  # noqa: E402
from crypto_lab.strategies import buy_and_hold_targets, donchian_targets  # noqa: E402


def dedupe_latest(records: list[dict]) -> list[dict]:
    by_name: dict[str, dict] = {}
    for r in records:
        if r.get("status") in ("APROVADA", "REJEITADA") and "name" in r:
            by_name[r["name"]] = r
    return list(by_name.values())


def fmt(x, nd=2):
    if x is None:
        return "—"
    return f"{x:.{nd}f}".replace(".", ",")


def cross_universe_eval_baseline(ext_data) -> dict:
    targets = donchian_targets(ext_data)
    tr = run_backtest(ext_data, targets, timeframe="1d", start=TRAIN_START, end=TRAIN_END).metrics
    val = run_backtest(ext_data, targets, timeframe="1d", start=VAL_START, end=VAL_END).metrics
    blind = run_backtest(ext_data, targets, timeframe="1d", start=BLIND_TEST_START, end=None).metrics
    return {
        "ext8_train_return": tr["total_return_pct"],
        "ext8_val_return": val["total_return_pct"],
        "ext8_val_sharpe": val["sharpe"],
        "ext8_val_dd": val["max_drawdown_pct"],
        "ext8_blind_return": blind["total_return_pct"],
        "ext8_blind_sharpe": blind["sharpe"],
        "ext8_blind_dd": blind["max_drawdown_pct"],
    }


def build_outputs(data, ext_data=None) -> None:
    records = dedupe_latest(read_experiments(RESEARCH_DIR / "experiments.jsonl"))
    records.sort(key=lambda r: r["research_score"], reverse=True)

    if ext_data is not None:
        approved_names = {r["name"] for r in records if r["status"] == "APROVADA"}
        top_names = {r["name"] for r in records[:5]}
        for r in records:
            if r["name"] in approved_names | top_names and "cross_universe" not in r:
                r["cross_universe"] = cross_universe_eval(
                    validate_spec(r["spec"]), ext_data, include_blind_test=False
                )

    approved = [r for r in records if r["status"] == "APROVADA"]
    rejected = [r for r in records if r["status"] == "REJEITADA"]

    best = approved[0] if approved else None
    if best is None and (RESEARCH_DIR / "best_spec.json").exists():
        (RESEARCH_DIR / "best_spec.json").unlink()
    if best:
        save_spec(validate_spec(best["spec"]), RESEARCH_DIR / "best_spec.json")

    # Teste cego (2025-01-01 em diante): rodado uma única vez após congelar candidatos.
    frozen_names = {r["name"] for r in approved} | {r["name"] for r in records[:5]}
    blind_map: dict[str, dict] = {}
    for r in records:
        if r["name"] in frozen_names:
            sp = validate_spec(r["spec"])
            bt = evaluate_blind_test(sp, data, ext_data=ext_data)
            blind_map[r["name"]] = bt
            if ext_data is not None and "ext8" in bt:
                cu = dict(r.get("cross_universe") or {})
                cu["ext8_blind_return"] = bt["ext8"]["total_return_pct"]
                cu["ext8_blind_sharpe"] = bt["ext8"]["sharpe"]
                cu["ext8_blind_dd"] = bt["ext8"]["max_drawdown_pct"]
                r["cross_universe"] = cu

    # Walk-forward com nova seleção em cada janela (sem vazamento futuro)
    wf_pool_recs = approved if len(approved) >= 3 else records[: min(10, len(records))]
    wf_resel = None
    if wf_pool_recs:
        wf_specs = [validate_spec(r["spec"]) for r in wf_pool_recs]
        wf_resel = walk_forward_reselection(wf_specs, data, start=VAL_START, months=6, selection_months=12)
        (RESEARCH_DIR / "walk_forward_reselection.json").write_text(
            json.dumps(wf_resel, indent=2, ensure_ascii=False)
        )

    rows = []
    for rank, r in enumerate(records, 1):
        bt = blind_map.get(r["name"])
        bt_c4 = bt["core4"] if bt else {}
        bt_st = bt["stress_2x"] if bt else {}
        bt_ex = bt["ex_sol"] if bt else {}
        cu = r.get("cross_universe") or {}
        val = r["val"]
        dev = r.get("dev", r["full"])
        val_reg = val.get("regime_metrics") or {}
        dev_reg = dev.get("regime_metrics") or {}
        oos_reg = bt_c4.get("regime_metrics") or {}
        rows.append({
            "rank": rank,
            "name": r["name"],
            "status": r["status"],
            "research_score": r["research_score"],
            "source": r.get("source"),
            "signal_type": r["spec"]["signal_type"],
            "train_return_pct": r["train"]["total_return_pct"],
            "train_sharpe": r["train"]["sharpe"],
            "train_max_dd_pct": r["train"]["max_drawdown_pct"],
            "val_return_pct": val["total_return_pct"],
            "val_sharpe": val["sharpe"],
            "val_sortino": val.get("sortino"),
            "val_calmar": val.get("calmar"),
            "val_max_dd_pct": val["max_drawdown_pct"],
            "val_dd_days": val.get("max_drawdown_duration_days"),
            "val_turnover": val.get("turnover"),
            "val_payoff": val.get("payoff"),
            "val_expectancy_pct": val.get("expectancy_pct"),
            "val_trades": val["trades"],
            "ex_sol_val_return_pct": r["ex_sol"]["val"]["total_return_pct"],
            "stress2x_val_return_pct": r["stress_2x"]["val"]["total_return_pct"],
            "ext8_val_return": cu.get("ext8_val_return"),
            "ext8_val_sharpe": cu.get("ext8_val_sharpe"),
            "ext8_val_dd": cu.get("ext8_val_dd"),
            "oos_return_pct": bt_c4.get("total_return_pct"),
            "oos_sharpe": bt_c4.get("sharpe"),
            "oos_max_dd_pct": bt_c4.get("max_drawdown_pct"),
            "oos_trades": bt_c4.get("trades"),
            "ex_sol_oos_return_pct": bt_ex.get("total_return_pct"),
            "stress2x_oos_return_pct": bt_st.get("total_return_pct"),
            "ext8_oos_return": cu.get("ext8_blind_return"),
            "ext8_oos_sharpe": cu.get("ext8_blind_sharpe"),
            "ext8_oos_dd": cu.get("ext8_blind_dd"),
            "dev_return_pct": dev["total_return_pct"],
            "dev_max_dd_pct": dev["max_drawdown_pct"],
            "dev_trades": dev["trades"],
            "wf_windows": r["walk_forward"]["windows"],
            "wf_median_sharpe": r["walk_forward"]["median_sharpe"],
            "wf_pct_positive": r["walk_forward"]["pct_positive"],
            "wf_pct_beat_btc": r["walk_forward"]["pct_beat_btc"],
            "wf_worst_dd_pct": r["walk_forward"]["worst_dd_pct"],
            "dev_bull_ret_pct": (dev_reg.get("bull") or {}).get("return_pct"),
            "dev_bull_sharpe": (dev_reg.get("bull") or {}).get("sharpe"),
            "dev_sideways_ret_pct": (dev_reg.get("sideways") or {}).get("return_pct"),
            "dev_sideways_sharpe": (dev_reg.get("sideways") or {}).get("sharpe"),
            "dev_bear_ret_pct": (dev_reg.get("bear") or {}).get("return_pct"),
            "dev_bear_sharpe": (dev_reg.get("bear") or {}).get("sharpe"),
            "val_bull_ret_pct": (val_reg.get("bull") or {}).get("return_pct"),
            "val_bull_sharpe": (val_reg.get("bull") or {}).get("sharpe"),
            "val_sideways_ret_pct": (val_reg.get("sideways") or {}).get("return_pct"),
            "val_sideways_sharpe": (val_reg.get("sideways") or {}).get("sharpe"),
            "val_bear_ret_pct": (val_reg.get("bear") or {}).get("return_pct"),
            "val_bear_sharpe": (val_reg.get("bear") or {}).get("sharpe"),
            "oos_bull_ret_pct": (oos_reg.get("bull") or {}).get("return_pct"),
            "oos_bull_sharpe": (oos_reg.get("bull") or {}).get("sharpe"),
            "oos_sideways_ret_pct": (oos_reg.get("sideways") or {}).get("return_pct"),
            "oos_sideways_sharpe": (oos_reg.get("sideways") or {}).get("sharpe"),
            "oos_bear_ret_pct": (oos_reg.get("bear") or {}).get("return_pct"),
            "oos_bear_sharpe": (oos_reg.get("bear") or {}).get("sharpe"),
            "failed_gates": " | ".join(r["failed_gates"]),
        })
    pd.DataFrame(rows).to_csv(RESEARCH_DIR / "leaderboard.csv", index=False)

    specs_dir = RESEARCH_DIR / "specs"
    specs_dir.mkdir(parents=True, exist_ok=True)
    for r in records:
        save_spec(validate_spec(r["spec"]), specs_dir / f"{validate_spec(r['spec']).slug}.json")

    base = evaluate_baseline_donchian(data)
    btc = btc_reference(data)
    base_ext = cross_universe_eval_baseline(ext_data) if ext_data is not None else None
    write_report(records, approved, rejected, base, btc, best, blind_map, wf_resel, base_ext)
    plot(records, approved, base, btc, data)


def _row_dev(name, status, r, score=None):
    wf = r.get("walk_forward", {})
    val = r["val"]
    ex = r.get("ex_sol", {}).get("val", {}).get("total_return_pct")
    st = r.get("stress_2x", {}).get("val", {}).get("total_return_pct")
    cu = r.get("cross_universe") or {}
    ext_str = (
        f"{fmt(cu['ext8_val_return'])}% | {fmt(cu['ext8_val_sharpe'])} | {fmt(cu['ext8_val_dd'])}%"
        if cu.get("ext8_val_return") is not None
        else "— | — | —"
    )
    return (
        f"| {name} | {status} | {fmt(score, 3) if score is not None else '—'} | "
        f"{fmt(r['train']['total_return_pct'])}% | {fmt(r['train']['sharpe'])} | "
        f"{fmt(val['total_return_pct'])}% | {fmt(val['sharpe'])} | {fmt(val['max_drawdown_pct'])}% | "
        f"{fmt(ex) + '%' if ex is not None else '—'} | {fmt(st) + '%' if st is not None else '—'} | "
        f"{fmt(wf.get('pct_positive'), 0) + '%' if wf else '—'} | {ext_str} |"
    )


def write_report(records, approved, rejected, base, btc, best, blind_map, wf_resel, base_ext=None) -> None:
    reasons = Counter()
    for r in rejected:
        for f in r["failed_gates"]:
            reasons[f.split(":")[0]] += 1
    lines = [
        "# Relatório do Research Loop",
        "",
        f"Experimentos avaliados (únicos por nome): **{len(records)}** · "
        f"Aprovadas: **{len(approved)}** · Rejeitadas: **{len(rejected)}**",
        "",
        "## Separação temporal anti-overfitting",
        "",
        "- **Treino:** 2021-01-01 a 2023-06-30 (2,5 anos: bull 2021, bear 2022 e recuperação H1 2023).",
        "- **Validação:** 2023-07-01 a 2024-12-31 (1,5 ano: lateralização H2 2023 e bull 2024). Usada para gates, pontuação (`research_score`), evolução e rodadas com LLM.",
        "- **Teste cego:** 2025-01-01 até a última vela fechada (~2 anos, incluindo drawdown severo do BTC). Tocado uma única vez depois de congelar os candidatos.",
        "- **Gate de 8 pares:** o universo estendido (BTC, ETH, SOL, BNB, LINK, AVAX, ADA, XRP) é verificado na validação antes de aprovar qualquer candidato e antes de promover `best_spec.json`.",
        "- Custos padrão: 0,10% de taxa + 0,05% de slippage por lado. Stress 2x: 0,20% + 0,10%.",
        "",
        "## Ranking na Validação (2023-07-01 a 2024-12-31)",
        "",
        "| Estratégia | Status | Score | Treino ret. | Treino Sharpe | Val ret. | Val Sharpe | Val DD | Ex-SOL Val | Custos 2x Val | WF % pos. | 8p Val ret. | 8p Val Sharpe | 8p Val DD |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in records:
        lines.append(_row_dev(r["name"], r["status"], r, r["research_score"]))
    if base_ext:
        base = dict(base, cross_universe=base_ext)
    lines.append(_row_dev(base["name"], "referência", base))
    lines.append(_row_dev(btc["name"], "referência", btc))

    lines += [
        "",
        "## Teste Cego (2025-01-01 em diante, candidatos congelados)",
        "",
        "| Estratégia | Status | 4p Ret. | 4p Sharpe | 4p Sortino | 4p Calmar | 4p DD | 4p DD dias | 4p Custos 2x | 4p Ex-SOL | 8p Ret. | 8p Sharpe | 8p DD |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in records:
        bt = blind_map.get(r["name"])
        if not bt:
            continue
        c4 = bt["core4"]
        st = bt["stress_2x"]
        ex = bt["ex_sol"]
        e8 = bt.get("ext8") or {}
        lines.append(
            f"| {r['name']} | {r['status']} | {fmt(c4['total_return_pct'])}% | {fmt(c4['sharpe'])} | "
            f"{fmt(c4.get('sortino'))} | {fmt(c4.get('calmar'))} | {fmt(c4['max_drawdown_pct'])}% | "
            f"{fmt(c4.get('max_drawdown_duration_days'), 0)} | {fmt(st['total_return_pct'])}% | "
            f"{fmt(ex['total_return_pct'])}% | {fmt(e8.get('total_return_pct'))}% | "
            f"{fmt(e8.get('sharpe'))} | {fmt(e8.get('max_drawdown_pct'))}% |"
        )
    bc4 = base["blind_test"]["core4"]
    bst = base["blind_test"]["stress_2x"]
    bex = base["blind_test"]["ex_sol"]
    lines.append(
        f"| {base['name']} | referência | {fmt(bc4['total_return_pct'])}% | {fmt(bc4['sharpe'])} | "
        f"{fmt(bc4.get('sortino'))} | {fmt(bc4.get('calmar'))} | {fmt(bc4['max_drawdown_pct'])}% | "
        f"{fmt(bc4.get('max_drawdown_duration_days'), 0)} | {fmt(bst['total_return_pct'])}% | "
        f"{fmt(bex['total_return_pct'])}% | {fmt(base_ext['ext8_blind_return']) if base_ext else '—'}% | "
        f"{fmt(base_ext['ext8_blind_sharpe']) if base_ext else '—'} | {fmt(base_ext['ext8_blind_dd']) if base_ext else '—'}% |"
    )
    kc4 = btc["blind_test"]["core4"]
    lines.append(
        f"| {btc['name']} | referência | {fmt(kc4['total_return_pct'])}% | {fmt(kc4['sharpe'])} | "
        f"{fmt(kc4.get('sortino'))} | {fmt(kc4.get('calmar'))} | {fmt(kc4['max_drawdown_pct'])}% | "
        f"{fmt(kc4.get('max_drawdown_duration_days'), 0)} | — | — | — | — | — |"
    )

    # Desempenho por regime (alta, lateral, baixa) para best_spec, família Keltner 30, aprovadas e referências
    regime_candidates: list[tuple[str, str, dict, dict]] = []
    seen_reg: set[str] = set()
    for r in records:
        nm = r["name"]
        is_best = best is not None and nm == best["name"]
        is_k30 = nm.startswith("keltner_30")
        is_app = r["status"] == "APROVADA"
        if (is_best or is_k30 or is_app) and nm not in seen_reg:
            seen_reg.add(nm)
            bt = blind_map.get(nm) or {}
            regime_candidates.append((nm, r["status"], r.get("dev", r["full"]), bt.get("core4") or {}))
    regime_candidates.append((base["name"], "referência", base.get("dev", base["full"]), base["blind_test"]["core4"]))
    regime_candidates.append((btc["name"], "referência", btc.get("dev", btc["full"]), btc["blind_test"]["core4"]))

    def _fmt_reg(metrics_dict: dict, reg_key: str) -> str:
        rm = (metrics_dict.get("regime_metrics") or {}).get(reg_key)
        if not rm or rm.get("bars", 0) == 0:
            return "—"
        return f"{fmt(rm['return_pct'])}% ({fmt(rm['sharpe'])})"

    lines += [
        "",
        "## Desempenho por Regime (Alta, Lateral, Baixa)",
        "",
        "Regimes classificados pela relação fechamento(t-1) do BTC vs SMA200 com faixa de +/-2% (`bull` = alta, `sideways` = lateral, `bear` = baixa). Formato: `retorno% (Sharpe)`.",
        "",
        "| Estratégia | Status | Dev Alta | Dev Lateral | Dev Baixa | Teste Cego Alta | Teste Cego Lateral | Teste Cego Baixa |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for nm, st_lbl, dev_m, oos_m in regime_candidates:
        lines.append(
            f"| {nm} | {st_lbl} | {_fmt_reg(dev_m, 'bull')} | {_fmt_reg(dev_m, 'sideways')} | {_fmt_reg(dev_m, 'bear')} | "
            f"{_fmt_reg(oos_m, 'bull')} | {_fmt_reg(oos_m, 'sideways')} | {_fmt_reg(oos_m, 'bear')} |"
        )

    if wf_resel and wf_resel["windows"] > 0:
        lines += [
            "",
            "## Walk-Forward com Nova Seleção por Janela",
            "",
            f"Janelas de {wf_resel['test_months']} meses com seleção nos {wf_resel['selection_months']} meses anteriores (sem vazamento futuro): "
            f"**retorno composto {fmt(wf_resel['compounded_return_pct'])}%** (BTC: {fmt(wf_resel['btc_compounded_return_pct'])}%), "
            f"Sharpe mediano **{fmt(wf_resel['median_sharpe'], 3)}**, "
            f"janelas positivas **{fmt(wf_resel['pct_positive'], 1)}%**, "
            f"superou BTC em **{fmt(wf_resel['pct_beat_btc'], 1)}%**, "
            f"pior drawdown **{fmt(wf_resel['worst_dd_pct'])}%**.",
            "",
            "| Janela teste | Seleção usada | Estratégia escolhida | Retorno teste | Sharpe teste | DD teste | BTC teste |",
            "|---|---|---|---:|---:|---:|---:|",
        ]
        for w in wf_resel["detail"]:
            lines.append(
                f"| {w['test_start']} a {w['test_end']} | {w['selection_start']} a {w['selection_end']} | "
                f"{w['selected_spec']} | {fmt(w['test_return_pct'])}% | {fmt(w['test_sharpe'], 3)} | "
                f"{fmt(w['test_max_dd_pct'])}% | {fmt(w['btc_return_pct'])}% |"
            )

    lines += ["", "## Aprovadas", ""]
    if approved:
        for r in approved:
            lines.append(f"- **{r['name']}** (score {fmt(r['research_score'], 3)}): {r['spec']['hypothesis']}")
    else:
        lines.append("Nenhuma estratégia aprovada nesta rodada.")

    if reasons:
        lines += ["", "## Principais motivos de rejeição", ""]
        for reason, cnt in reasons.most_common():
            lines.append(f"- {reason}: {cnt}")

    if best:
        lines += [
            "",
            "## Melhor spec para paper trading",
            "",
            f"`research/best_spec.json` -> **{best['name']}** ({best['status']}, aprovada em 4 e 8 pares na validação).",
            "",
            "```bash",
            "python scripts/paper_trade.py --strategy research_best --once",
            "```",
        ]
    else:
        lines += [
            "",
            "## Melhor spec para paper trading",
            "",
            "Nenhuma estratégia aprovada nesta rodada; `research/best_spec.json` não foi gerado.",
        ]

    lines += [
        "",
        "Gráfico: `results/research_top_vs_baseline.png`.",
        "",
        "Aviso: aprovação nos gates não garante resultado futuro. Continue em paper trading antes de qualquer capital real.",
        "",
    ]
    (RESEARCH_DIR / "report.md").write_text("\n".join(lines))


def plot(records, approved, base, btc, data) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    pool = approved[:3] if approved else records[:3]
    fig, ax = plt.subplots(figsize=(14, 8), dpi=160)
    colors = ["#1f77b4", "#2ca02c", "#9467bd"]
    for i, r in enumerate(pool):
        spec = validate_spec(r["spec"])
        targets = generate_targets(spec, data)
        eq = run_backtest(data, targets, timeframe="1d", start=TRAIN_START, end=None).equity
        ax.plot(eq.index, eq / 10_000 * 100, label=f"Research: {r['name']} ({r['status']})", lw=1.8, color=colors[i % 3])
    beq = run_backtest(data, donchian_targets(data), timeframe="1d", start=TRAIN_START, end=None).equity
    ax.plot(beq.index, beq / 10_000 * 100, label="Baseline Donchian 20/10 1d (portfólio)", lw=1.6, color="#ff7f0e", ls="-.")
    btc_df = data["BTC/USDT"]
    keq = run_backtest({"BTC/USDT": btc_df}, buy_and_hold_targets(btc_df, "BTC/USDT"), timeframe="1d", start=TRAIN_START, end=None, seed_weights={"BTC/USDT": 1.0}).equity
    ax.plot(keq.index, keq / 10_000 * 100, label="Buy & Hold BTC", lw=1.6, color="#7f7f7f")
    val_split = pd.Timestamp(VAL_START, tz="UTC")
    blind_split = pd.Timestamp(BLIND_TEST_START, tz="UTC")
    ax.axvline(val_split, color="#555555", ls=":", lw=1.2)
    ax.axvline(blind_split, color="black", ls="--", lw=1.2)
    ax.set_yscale("log")
    ymax = ax.get_ylim()[1]
    ax.text(val_split, ymax * 0.95, "  Validação (07/2023)", va="top", fontsize=9)
    ax.text(blind_split, ymax * 0.80, "  Teste cego (01/2025)", va="top", fontsize=10)
    last = keq.index[-1]
    ax.set_title(
        "Research Loop: melhores estratégias vs baseline Donchian 20/10 e Buy & Hold BTC\n"
        f"01/01/2021 a {last:%d/%m/%Y} (1d, Spot, custos 0,10% + 0,05% por lado)",
        fontsize=13,
    )
    ax.set_xlabel("Data (UTC)")
    ax.set_ylabel("Patrimônio normalizado (início = 100, escala log)")
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%Y"))
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="upper left")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "research_top_vs_baseline.png")
    plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=["auto", "systematic", "evolve", "llm"], default="auto")
    ap.add_argument("--candidates", type=int, default=12, help="número de mutações no modo evolve")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--fresh", action="store_true", help="apaga research/experiments.jsonl antes de rodar")
    args = ap.parse_args()
    load_dotenv(ROOT / ".env")
    RESEARCH_DIR.mkdir(parents=True, exist_ok=True)
    if args.fresh and (RESEARCH_DIR / "experiments.jsonl").exists():
        (RESEARCH_DIR / "experiments.jsonl").unlink()
    data = load_data()
    ext_data = load_extended_data()
    mode = args.mode
    cfg = detect_llm()
    if mode == "auto":
        mode = choose_auto_mode(cfg)
        if mode == "llm":
            print(f"LLM detectado ({cfg['provider']}, modelo {cfg['model']}): rodando {args.rounds} rodadas guiadas por LLM.")
        else:
            print("Nenhuma chave de LLM configurada — rodando evolução local sem API")
    if mode == "systematic":
        run_systematic(data, ext_data=ext_data)
    elif mode == "evolve":
        run_evolution(data, args.candidates, seed=args.seed, ext_data=ext_data)
    else:
        if cfg is None:
            print(
                "Erro: --mode llm exige um provedor de LLM. Configure LLM_API_KEY (ou OPENROUTER_API_KEY / "
                "OPENAI_API_KEY) no .env, ou LLM_BASE_URL=http://localhost:11434/v1 para Ollama local. "
                "Sem chave, use --mode auto (cai para evolução local) ou --mode evolve."
            )
            return 2
        run_llm_rounds(data, args.rounds, ext_data=ext_data)
    build_outputs(data, ext_data)
    print(f"Leaderboard: {RESEARCH_DIR / 'leaderboard.csv'}")
    print(f"Relatório:   {RESEARCH_DIR / 'report.md'}")
    print(f"Gráfico:     {RESULTS_DIR / 'research_top_vs_baseline.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
