#!/usr/bin/env python3
"""Compara o pullback BTC/USDT em 15m vs 1h com sensibilidade a taxas maker e taker."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from btc_pullback_15m import market_bars, utc_day  # noqa: E402
from crypto_lab.btc_pullback import SETUP_15M, SETUP_1H, simulate  # noqa: E402

OUT_DIR = ROOT / "results" / "btc_pullback_comparison"
CACHE_DIR = ROOT / "results" / "btc_pullback_15m" / "cache"

COST_SCENARIOS = [
    ("maker_zero", 0.0000, 0.0000, "Maker zero-fee (referência teórica)"),
    ("maker_realista", 0.0002, 0.0001, "Maker VIP/rebate + slippage baixo"),
    ("taker_bnb", 0.00075, 0.0002, "Taker com desconto BNB"),
    ("taker_padrao", 0.0010, 0.0002, "Taker padrão Binance Spot VIP0"),
    ("estresse_2x", 0.0020, 0.0004, "Estresse 2x de taxa e slippage"),
]


def fmt(x, nd=2):
    if x is None or pd.isna(x):
        return "—"
    return f"{x:.{nd}f}".replace(".", ",")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default="2025-01-01")
    ap.add_argument("--end", default="2026-12-27")
    ap.add_argument("--capital", type=float, default=1000.0)
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()

    start = utc_day(args.start)
    cutoff = utc_day(args.end) + pd.Timedelta(days=1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    rows = []
    for label, setup in [("15m", SETUP_15M), ("1h", SETUP_1H)]:
        bars = market_bars(start, cutoff, CACHE_DIR, setup=setup, offline=args.offline)
        split = len(bars) * 7 // 10
        samples = [("total", bars), ("primeiros_70", bars.iloc[:split]), ("ultimos_30", bars.iloc[split:])]
        for sc_name, fee, slip, desc in COST_SCENARIOS:
            for sample_name, sub in samples:
                m, _, _ = simulate(sub, args.capital, setup=setup, fee=fee, slippage=slip)
                pf = m["profit_factor"]
                rows.append({
                    "setup": label,
                    "cenario_custo": sc_name,
                    "descricao_custo": desc,
                    "fee_pct": round(fee * 100, 3),
                    "slippage_pct": round(slip * 100, 3),
                    "round_trip_pct": round(2 * (fee + slip) * 100, 3),
                    "amostra": sample_name,
                    "trades": m["trades"],
                    "return_pct": round(m["return_pct"], 2),
                    "max_drawdown_pct": round(-abs(m["max_drawdown_pct"]), 2),
                    "profit_factor": round(pf, 3) if (pf is not None and pf != float("inf")) else None,
                    "win_rate_pct": m["win_rate_pct"],
                    "expectancy_r": m["expectancy_r"],
                    "expectancy_usdt": m["expectancy_usdt"],
                    "skipped_minimum": m["skipped_minimum"],
                })

    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "summary.csv", index=False)

    tot = df[df["amostra"] == "total"]
    u30 = df[df["amostra"] == "ultimos_30"]
    lines = [
        "# Comparativo BTC Pullback: 15m vs 1h (Sensibilidade Maker / Taker)",
        "",
        f"Período avaliado: **{args.start}** a **{args.end}** (UTC) · Capital simulado: **{args.capital:.0f} USDT** · Ativo: BTC/USDT Spot.",
        "",
        "> Nota de decisão de curtíssimo prazo: o rompimento taker em 15m (`results/donchian_15m_btc/`) **não é promovido** (retorno -88,44% a -98,28%).",
        "> Este relatório avalia se o pullback estruturado em 15m ou 1h sobrevive aos custos reais de Spot (maker vs taker e estresse 2x).",
        "",
        "## Período Total (2025-01-01 a 2026-12-27)",
        "",
        "| Setup | Cenário | Custo ida+volta | Trades | Retorno | DD máx. | Profit factor | Acerto | Expectativa (R) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for _, r in tot.iterrows():
        lines.append(
            f"| {r['setup']} | {r['cenario_custo']} | {fmt(r['round_trip_pct'], 3)}% | {int(r['trades'])} | "
            f"{fmt(r['return_pct'])}% | {fmt(r['max_drawdown_pct'])}% | {fmt(r['profit_factor'], 3)} | "
            f"{fmt(r['win_rate_pct'])}% | {fmt(r['expectancy_r'], 3)}R |"
        )
    lines += [
        "",
        "## Últimos 30% da Amostra (fora da primeira janela)",
        "",
        "| Setup | Cenário | Trades | Retorno | DD máx. | Profit factor | Acerto | Expectativa (R) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for _, r in u30.iterrows():
        lines.append(
            f"| {r['setup']} | {r['cenario_custo']} | {int(r['trades'])} | "
            f"{fmt(r['return_pct'])}% | {fmt(r['max_drawdown_pct'])}% | {fmt(r['profit_factor'], 3)} | "
            f"{fmt(r['win_rate_pct'])}% | {fmt(r['expectancy_r'], 3)}R |"
        )
    lines += [
        "",
        "## Critério mínimo de promoção",
        "",
        "- Lucro líquido positivo após custos padrão e sob estresse 2x;",
        "- Profit factor >= 1,25 e expectativa positiva em pelo menos 100 trades fora da amostra;",
        "- Ressalva de execução maker: ordem limitada pode não ser preenchida e tende a sofrer seleção adversa quando o mercado vai contra.",
        "",
    ]
    (OUT_DIR / "report.md").write_text("\n".join(lines))
    print(f"Salvo: {OUT_DIR / 'summary.csv'} e {OUT_DIR / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
