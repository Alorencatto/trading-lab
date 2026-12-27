#!/usr/bin/env python3
"""Research Loop: avalia hipóteses de estratégia com validação anti-overfitting."""
from __future__ import annotations

import argparse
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

from crypto_lab.paper.runner import load_dotenv  # noqa: E402
from crypto_lab.research.dsl import save_spec, validate_spec  # noqa: E402
from crypto_lab.research.evaluator import btc_reference, cross_universe_eval, evaluate_baseline_donchian, evaluate_spec  # noqa: E402
from crypto_lab.research.loop import (  # noqa: E402
    RESEARCH_DIR,
    RESULTS_DIR,
    choose_auto_mode,
    detect_llm,
    load_data,
    run_evolution,
    load_extended_data,
    read_experiments,
    run_llm_rounds,
    run_systematic,
)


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


def build_outputs(data, ext_data=None) -> None:
    records = dedupe_latest(read_experiments(RESEARCH_DIR / "experiments.jsonl"))
    records.sort(key=lambda r: r["research_score"], reverse=True)
    # Validação cruzada em 8 pares: todas as aprovadas + top 5 do ranking.
    if ext_data is not None:
        approved_names = {r["name"] for r in records if r["status"] == "APROVADA"}
        top_names = {r["name"] for r in records[:5]}
        for r in records:
            if r["name"] in approved_names | top_names:
                r["cross_universe"] = cross_universe_eval(validate_spec(r["spec"]), ext_data)
            else:
                r.pop("cross_universe", None)
    rows = []
    for rank, r in enumerate(records, 1):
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
            "oos_return_pct": r["oos"]["total_return_pct"],
            "oos_sharpe": r["oos"]["sharpe"],
            "oos_max_dd_pct": r["oos"]["max_drawdown_pct"],
            "full_return_pct": r["full"]["total_return_pct"],
            "full_max_dd_pct": r["full"]["max_drawdown_pct"],
            "full_trades": r["full"]["trades"],
            "oos_trades": r["oos"]["trades"],
            "ex_sol_train_cagr_pct": r["ex_sol"]["train"]["cagr_pct"],
            "ex_sol_oos_return_pct": r["ex_sol"]["oos"]["total_return_pct"],
            "stress2x_oos_return_pct": r["stress_2x"]["oos"]["total_return_pct"],
            "stress2x_full_cagr_pct": r["stress_2x"]["full"]["cagr_pct"],
            "wf_windows": r["walk_forward"]["windows"],
            "wf_median_sharpe": r["walk_forward"]["median_sharpe"],
            "wf_pct_positive": r["walk_forward"]["pct_positive"],
            "wf_pct_beat_btc": r["walk_forward"]["pct_beat_btc"],
            "wf_worst_dd_pct": r["walk_forward"]["worst_dd_pct"],
            "failed_gates": " | ".join(r["failed_gates"]),
            "ext8_train_return": r.get("cross_universe", {}).get("ext8_train_return"),
            "ext8_oos_return": r.get("cross_universe", {}).get("ext8_oos_return"),
            "ext8_oos_sharpe": r.get("cross_universe", {}).get("ext8_oos_sharpe"),
            "ext8_oos_dd": r.get("cross_universe", {}).get("ext8_oos_dd"),
        })
    pd.DataFrame(rows).to_csv(RESEARCH_DIR / "leaderboard.csv", index=False)

    specs_dir = RESEARCH_DIR / "specs"
    specs_dir.mkdir(parents=True, exist_ok=True)
    for r in records:
        save_spec(validate_spec(r["spec"]), specs_dir / f"{validate_spec(r['spec']).slug}.json")

    approved = [r for r in records if r["status"] == "APROVADA"]
    rejected = [r for r in records if r["status"] == "REJEITADA"]
    best = approved[0] if approved else None
    if best is None and (RESEARCH_DIR / "best_spec.json").exists():
        (RESEARCH_DIR / "best_spec.json").unlink()
    if best:
        save_spec(validate_spec(best["spec"]), RESEARCH_DIR / "best_spec.json")

    base = evaluate_baseline_donchian(data)
    btc = btc_reference(data)
    base_ext = cross_universe_eval_baseline(ext_data) if ext_data is not None else None
    write_report(records, approved, rejected, base, btc, best, base_ext)
    plot(records, approved, base, btc, data)


def _row(name, status, r, score=None):
    wf = r.get("walk_forward", {})
    ex = r.get("ex_sol", {}).get("oos", {}).get("total_return_pct")
    st = r.get("stress_2x", {}).get("oos", {}).get("total_return_pct")
    return (
        f"| {name} | {status} | {fmt(score, 3) if score is not None else '—'} | "
        f"{fmt(r['train']['total_return_pct'])}% | {fmt(r['train']['sharpe'])} | {fmt(r['train']['max_drawdown_pct'])}% | "
        f"{fmt(r['oos']['total_return_pct'])}% | {fmt(r['oos']['sharpe'])} | {fmt(r['oos']['max_drawdown_pct'])}% | "
        f"{fmt(ex) + '%' if ex is not None else '—'} | {fmt(st) + '%' if st is not None else '—'} | "
        f"{fmt(wf.get('pct_beat_btc'), 0) + '%' if wf else '—'} |"
    )


def cross_universe_eval_baseline(ext_data):
    from crypto_lab.engine import run_backtest
    from crypto_lab.strategies import donchian_targets
    t = donchian_targets(ext_data)
    tr = run_backtest(ext_data, t, start="2021-01-01", end="2024-12-31 23:59:59").metrics
    oos = run_backtest(ext_data, t, start="2025-01-01").metrics
    return {"ext8_train_return": tr["total_return_pct"], "ext8_oos_return": oos["total_return_pct"],
            "ext8_oos_sharpe": oos["sharpe"], "ext8_oos_dd": oos["max_drawdown_pct"]}


def _ext(r):
    cu = r.get("cross_universe") if "cross_universe" in r else r
    if not cu or cu.get("ext8_oos_return") is None:
        return "— | — | —"
    return f"{fmt(cu['ext8_oos_return'])}% | {fmt(cu['ext8_oos_sharpe'])} | {fmt(cu['ext8_oos_dd'])}%"


def write_report(records, approved, rejected, base, btc, best, base_ext=None) -> None:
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
        "## Como as estratégias são avaliadas",
        "",
        "- Dados: Binance Spot 1d, BTC/ETH/SOL/BNB. Sinal no fechamento de `t`, execução na abertura de `t+1`.",
        "- Custos: 0,10% de taxa + 0,05% de slippage por lado.",
        "- Treino fixo: 2021-01-01 a 2024-12-31. OOS fixo: 2025-01-01 até a última vela fechada.",
        "- Walk-forward: janelas sequenciais de 6 meses a partir de 2022-01-01, parâmetros congelados, cada janela começa em USDT.",
        "- Stress de custos 2×: 0,20% de taxa + 0,10% de slippage.",
        "- Ex-SOL: reavaliação só com BTC, ETH e BNB.",
        "",
        "### Gates de promoção (todos obrigatórios)",
        "",
        "1. Pelo menos 25 trades no período completo e 8 no OOS.",
        "2. OOS supera Buy & Hold BTC em retorno **e** em drawdown máximo.",
        "3. Sharpe no treino ≥ 0,7.",
        "4. Drawdown máximo do período completo mais raso que -45%.",
        "5. CAGR no treino sem SOL > 10%.",
        "6. OOS sem SOL supera Buy & Hold BTC em retorno.",
        "7. OOS com custos 2× supera Buy & Hold BTC, e CAGR do período completo com custos 2× > 0.",
        "8. Retorno no OOS (2025–2026) estritamente positivo (> 0%).",
        "9. Retorno no OOS com custos 2× estritamente positivo (> 0%).",
        "10. Retorno no OOS sem SOL estritamente positivo (> 0%).",
        "",
        "Os gates são decididos no universo core de 4 pares (BTC, ETH, SOL, BNB). A validação cruzada "
        "em 8 pares (core + LINK, AVAX, ADA, XRP) é informativa e aparece para todas as aprovadas e o top 5.",
        "",
        "O `research_score` combina Sharpe e retorno excedente no OOS, vantagem de drawdown, "
        "resultado sem SOL, stress de custos e walk-forward. Ele **não** usa o retorno do treino.",
        "",
        "## Ranking",
        "",
        "| Estratégia | Status | Score | Treino ret. | Treino Sharpe | Treino DD | OOS ret. | OOS Sharpe | OOS DD | Ex-SOL OOS | Custos 2× OOS | WF % supera BTC | 8 pares OOS ret. | 8 pares OOS Sharpe | 8 pares OOS DD |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in records:
        lines.append(_row(r["name"], r["status"], r, r["research_score"]) + " " + _ext(r) + " |")
    lines.append(_row(base["name"], "referência", base) + " " + (_ext(base_ext) if base_ext else "— | — | —") + " |")
    lines.append(_row(btc["name"], "referência", btc) + " — | — | — |")
    lines += ["", "## Aprovadas", ""]
    if approved:
        for r in approved:
            lines.append(f"- **{r['name']}** (score {fmt(r['research_score'], 3)}): {r['spec']['hypothesis']}")
    else:
        lines.append("Nenhuma estratégia passou em todos os gates.")
    lines += ["", "## Rejeitadas e motivos", ""]
    for r in rejected:
        lines.append(f"- **{r['name']}**: " + "; ".join(r["failed_gates"]))
    lines += ["", "### Motivos mais frequentes", ""]
    for reason, n in reasons.most_common():
        lines.append(f"- {reason}: {n}")
    if best is None:
        lines += ["", "## Melhor spec para paper trading", "",
                  "Nenhuma estratégia aprovada nesta rodada; `research/best_spec.json` não foi gerado."]
    if best:
        lines += ["", "## Melhor spec para paper trading", "",
                  f"`research/best_spec.json` → **{best['name']}** ({best['status']}).",
                  "",
                  "```bash",
                  "python scripts/paper_trade.py --strategy research_best --once",
                  "```"]
    lines += ["", "Gráfico: `results/research_top_vs_baseline.png`.", "",
              "Aviso: aprovação nos gates não garante resultado futuro. Continue em paper trading antes de qualquer capital real.", ""]
    (RESEARCH_DIR / "report.md").write_text("\n".join(lines))


def plot(records, approved, base, btc, data) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    pool = approved[:3] if approved else records[:3]
    fig, ax = plt.subplots(figsize=(14, 8), dpi=160)
    colors = ["#1f77b4", "#2ca02c", "#9467bd"]
    for i, r in enumerate(pool):
        spec = validate_spec(r["spec"])
        eq = evaluate_spec(spec, data, keep_equity=True)["_equity_full"]
        label = f"Research: {r['name']} ({r['status']})"
        ax.plot(eq.index, eq / eq.iloc[0] * 100 / (eq.iloc[0] / eq.iloc[0]), label=label, lw=1.8, color=colors[i % 3])
    # normaliza pelo capital inicial para incluir custos de entrada
    # (refeito abaixo de forma explícita)
    ax.cla()
    for i, r in enumerate(pool):
        spec = validate_spec(r["spec"])
        eq = evaluate_spec(spec, data, keep_equity=True)["_equity_full"]
        ax.plot(eq.index, eq / 10_000 * 100, label=f"Research: {r['name']} ({r['status']})", lw=1.8, color=colors[i % 3])
    beq = base["_equity_full"]
    ax.plot(beq.index, beq / 10_000 * 100, label="Baseline Donchian 20/10 1d (portfólio)", lw=1.6, color="#ff7f0e", ls="-.")
    keq = btc["_equity_full"]
    ax.plot(keq.index, keq / 10_000 * 100, label="Buy & Hold BTC", lw=1.6, color="#7f7f7f")
    split = pd.Timestamp("2025-01-01", tz="UTC")
    ax.axvline(split, color="black", ls="--", lw=1.2)
    ax.set_yscale("log")
    ax.text(split, ax.get_ylim()[1] * 0.95, "  Início do OOS (01/01/2025)", va="top", fontsize=10)
    last = keq.index[-1]
    ax.set_title("Research Loop — melhores estratégias vs baseline Donchian 20/10 e Buy & Hold BTC\n"
                 f"01/01/2021 a {last:%d/%m/%Y} (1d, Spot, custos 0,10% + 0,05% por lado)", fontsize=13)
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


def main() -> None:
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
    mode = args.mode
    cfg = detect_llm()
    if mode == "auto":
        mode = choose_auto_mode(cfg)
        if mode == "llm":
            print(f"LLM detectado ({cfg['provider']}, modelo {cfg['model']}) — rodando {args.rounds} rodadas guiadas por LLM.")
        else:
            print("Nenhuma chave de LLM configurada — rodando evolução local sem API")
    if mode == "systematic":
        run_systematic(data)
    elif mode == "evolve":
        run_evolution(data, args.candidates, seed=args.seed)
    else:
        if cfg is None:
            print("Erro: --mode llm exige um provedor de LLM. Configure LLM_API_KEY (ou OPENROUTER_API_KEY / "
                  "OPENAI_API_KEY) no .env, ou LLM_BASE_URL=http://localhost:11434/v1 para Ollama local. "
                  "Sem chave, use --mode auto (cai para evolução local) ou --mode evolve.")
            return 2
        run_llm_rounds(data, args.rounds)
    build_outputs(data, load_extended_data())
    print(f"Leaderboard: {RESEARCH_DIR / 'leaderboard.csv'}")
    print(f"Relatório:   {RESEARCH_DIR / 'report.md'}")
    print(f"Gráfico:     {RESULTS_DIR / 'research_top_vs_baseline.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
