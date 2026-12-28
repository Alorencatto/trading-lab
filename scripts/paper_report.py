#!/usr/bin/env python3
"""Comparativo lado a lado e auditoria automática dos bancos de paper trading."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import DATA_DIR, EXTENDED_SYMBOLS, load_ohlcv, update_cache  # noqa: E402
from crypto_lab.paper.audit import (  # noqa: E402
    StrategyAuditReport,
    audit_all,
    discover_paper_dbs,
    plot_comparison_chart,
)
from crypto_lab.paper.broker import fetch_live_prices  # noqa: E402
from crypto_lab.paper.runner import STATE_DIR, load_dotenv  # noqa: E402
from crypto_lab.paper.telegram import TelegramClient, format_audit_digest  # noqa: E402

RESULTS_DIR = ROOT / "results"

STATUS_LABEL = {"OK": "OK", "WARN": "AVISO", "FAIL": "FALHA"}
CHECK_LABEL = {
    "continuidade_velas": "Continuidade de velas",
    "reconciliacao_contabil": "Reconciliação contábil (caixa/posições)",
    "acoes_vs_backtest": "Ações (hold/rebalance) == backtest",
    "pesos_alvo_atuais": "Pesos-alvo == backtest",
    "alinhamento_posicoes": "Posições alinhadas aos pesos-alvo",
    "pontualidade_execucao": "Pontualidade após fechamento",
    "preco_execucao_vs_abertura": "Preço de execução vs. abertura teórica",
}


def fmt(x: float | None, nd: int = 2, signed: bool = False) -> str:
    if x is None:
        return "—"
    spec = f"{'+' if signed else ''},.{nd}f"
    return format(x, spec).replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_pct(x: float | None, nd: int = 2, signed: bool = True) -> str:
    return "—" if x is None else f"{fmt(x, nd, signed=signed)}%"


def fmt_pp(x: float | None, nd: int = 2) -> str:
    return "—" if x is None else f"{fmt(x, nd, signed=True)} pp"


def fmt_delay(minutes: float | None) -> str:
    if minutes is None:
        return "—"
    if minutes < 60:
        return f"{fmt(minutes, 1)} min"
    return f"{fmt(minutes / 60.0, 1)} h ({fmt(minutes, 0)} min)"


def short_strategy(name: str, width: int = 38) -> str:
    clean = name.replace("research:", "")
    return clean if len(clean) <= width else clean[: width - 1] + "…"


def collect_needed_symbols(db_paths: list[Path], data_dir: Path) -> list[str]:
    found = {"BTC/USDT"}
    for s in EXTENDED_SYMBOLS:
        if (data_dir / f"{s.replace('/', '')}_1d.csv").exists():
            found.add(s)
    rank = {s: i for i, s in enumerate(EXTENDED_SYMBOLS)}
    return sorted(found, key=lambda s: (rank.get(s, 999), s))


def prepare_market_data(
    symbols: list[str],
    data_dir: Path,
    refresh: bool = False,
    offline: bool = False,
) -> tuple[dict[str, dict[str, pd.DataFrame]], dict[str, float] | None, str]:
    if refresh and not offline:
        for s in symbols:
            update_cache(s, "1d", data_dir)

    d1: dict[str, pd.DataFrame] = {}
    for s in symbols:
        try:
            d1[s] = load_ohlcv(s, "1d", data_dir)
        except FileNotFoundError:
            continue
    data_by_tf: dict[str, dict[str, pd.DataFrame]] = {"1d": d1}
    d4 = {}
    for s in symbols:
        p4 = data_dir / f"{s.replace('/', '')}_4h.csv"
        if p4.exists():
            d4[s] = load_ohlcv(s, "4h", data_dir)
    if d4:
        data_by_tf["4h"] = d4

    if offline:
        return data_by_tf, None, "cache local (--offline)"

    try:
        live = fetch_live_prices(list(d1.keys()))
        return data_by_tf, live, "preço spot ao vivo (Binance)"
    except Exception as exc:
        return data_by_tf, None, f"cache local (fallback sem rede: {exc})"


def print_summary_table(reports: list[StrategyAuditReport], price_source: str) -> None:
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    print()
    print("=" * 118)
    print("COMPARATIVO E AUDITORIA DO PAPER TRADING")
    print("=" * 118)
    print(f"Gerado em: {now_str} | Marcação a mercado: {price_source} | Bancos auditados: {len(reports)}")
    print()

    header = (
        f"{'Estratégia':<34} {'Modo':<11} {'Univ':<5} {'Velas':>5} "
        f"{'Patrimônio':>12} {'Paper':>9} {'Backtest':>9} {'Desvio':>10} "
        f"{'B&H BTC':>9} {'Max DD':>8} {'Ord':>4} {'Auditoria':<9}"
    )
    print(header)
    print("-" * len(header))
    for r in reports:
        print(
            f"{short_strategy(r.strategy, 34):<34} "
            f"{r.mode:<11} "
            f"{r.universe_label:<5} "
            f"{r.processed_count:>5} "
            f"{fmt(r.equity):>12} "
            f"{fmt_pct(r.return_pct):>9} "
            f"{fmt_pct(r.shadow_return_pct):>9} "
            f"{fmt_pp(r.tracking_diff_pct):>10} "
            f"{fmt_pct(r.btc_return_pct):>9} "
            f"{fmt_pct(r.max_drawdown_pct, signed=False):>8} "
            f"{r.orders_count:>4} "
            f"{STATUS_LABEL.get(r.audit_status, r.audit_status):<9}"
        )
    print()


def print_detailed_reports(reports: list[StrategyAuditReport]) -> None:
    for r in reports:
        st_label = STATUS_LABEL.get(r.audit_status, r.audit_status)
        print("-" * 118)
        print(f"[{st_label}] {r.strategy}  ({r.db_name} | modo={r.mode} | universo={r.universe_label})")
        print("-" * 118)
        period = (
            f"{r.first_candle_utc} -> {r.last_candle_utc} ({r.processed_count} vela(s))"
            if r.processed_count
            else "nenhuma vela processada"
        )
        print(f"  Janela avaliada (abertura UTC): {period}")
        print(
            f"  Carteira atual:   Patrimônio {fmt(r.equity)} USDT ({fmt_pct(r.return_pct)}) | "
            f"Caixa {fmt(r.cash)} USDT | Posições {fmt(r.positions_value)} USDT | Exposição {fmt(r.exposure_pct, 1)}%"
        )
        print(
            f"  Backtest sombra:  Patrimônio {fmt(r.shadow_equity)} USDT ({fmt_pct(r.shadow_return_pct)}) | "
            f"Desvio Paper - Backtest: {fmt_pp(r.tracking_diff_pct)}"
        )
        print(
            f"  Buy & Hold BTC:   Patrimônio {fmt(r.btc_equity)} USDT ({fmt_pct(r.btc_return_pct)} líquido, "
            f"{fmt_pct(r.btc_gross_return_pct)} bruto) | Alpha vs BTC: {fmt_pp(r.alpha_vs_btc_pct)}"
        )
        print(
            f"  Risco e custos:   DD atual {fmt_pct(r.current_drawdown_pct, signed=False)} | "
            f"Max DD {fmt_pct(r.max_drawdown_pct, signed=False)} | "
            f"Kill switch: {'ATIVO' if r.kill_switch else 'inativo'} | "
            f"Ordens: {r.orders_count} ({r.buys_count}C/{r.sells_count}V, taxas {fmt(r.total_fees_usdt, 4)} USDT)"
        )
        print(
            f"  Execução (delay): Último {fmt_delay(r.last_delay_minutes)} | "
            f"Média {fmt_delay(r.avg_delay_minutes)} | Máx {fmt_delay(r.max_delay_minutes)} | "
            f"Desvio máx. preço vs abertura: {fmt_pct(r.max_abs_price_drift_pct, signed=False)}"
        )

        if r.readiness:
            rd = r.readiness
            rd_label = "PRONTA PARA REVISÃO" if rd.get("ready_for_promotion_review") else "EM ACÚMULO"
            print(
                f"  Acúmulo paper:    {rd_label} | {rd.get('days_accumulated', 0)}/{rd.get('min_days_required', 60)} dias mínimos "
                f"(meta 60 a 90) | atraso médio <= {rd.get('max_avg_delay_minutes', 10):.0f} min: "
                f"{'OK' if rd.get('delay_ok') else 'PENDENTE'}"
            )
        if r.checks_passed:
            passed_str = ", ".join(CHECK_LABEL.get(c, c) for c in r.checks_passed)
            print(f"  Checagens OK:     {passed_str}")
        if r.issues:
            print("  Apontamentos:")
            for iss in r.issues:
                sev = STATUS_LABEL.get(iss.severity, iss.severity)
                print(f"    - [{sev}] ({iss.code}) {iss.message}")

        if r.positions_detail:
            print()
            print(
                f"  {'Par':<10} {'Qtd':>14} {'Preço':>14} {'Valor USDT':>12} "
                f"{'Peso Efetivo':>13} {'Alvo Banco':>11} {'Alvo Backtest':>14}"
            )
            for p in r.positions_detail:
                print(
                    f"  {p['symbol']:<10} {p['qty']:>14.6f} {fmt(p['price'], 4):>14} {fmt(p['value_usdt']):>12} "
                    f"{fmt(p['effective_weight_pct'], 1) + '%':>13} "
                    f"{fmt(p['stored_target_pct'], 1) + '%':>11} "
                    f"{fmt(p['target_weight_pct'], 1) + '%':>14}"
                )
        print()


def save_outputs(reports: list[StrategyAuditReport], out_dir: Path, price_source: str) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_rows = []
    for r in reports:
        csv_rows.append(
            {
                "db_name": r.db_name,
                "strategy": r.strategy,
                "mode": r.mode,
                "universe": r.universe_label,
                "audit_status": r.audit_status,
                "processed_candles": r.processed_count,
                "first_candle_utc": r.first_candle_utc,
                "last_candle_utc": r.last_candle_utc,
                "initial_capital": round(r.initial_capital, 2),
                "equity": round(r.equity, 2),
                "return_pct": round(r.return_pct, 4),
                "shadow_equity": round(r.shadow_equity, 2) if r.shadow_equity is not None else None,
                "shadow_return_pct": round(r.shadow_return_pct, 4) if r.shadow_return_pct is not None else None,
                "tracking_diff_pct": round(r.tracking_diff_pct, 4) if r.tracking_diff_pct is not None else None,
                "btc_return_pct": round(r.btc_return_pct, 4) if r.btc_return_pct is not None else None,
                "alpha_vs_btc_pct": round(r.alpha_vs_btc_pct, 4) if r.alpha_vs_btc_pct is not None else None,
                "max_drawdown_pct": round(r.max_drawdown_pct, 4),
                "exposure_pct": round(r.exposure_pct, 2),
                "orders_count": r.orders_count,
                "total_fees_usdt": round(r.total_fees_usdt, 4),
                "avg_delay_minutes": round(r.avg_delay_minutes, 2) if r.avg_delay_minutes is not None else None,
                "max_delay_minutes": round(r.max_delay_minutes, 2) if r.max_delay_minutes is not None else None,
                "ready_for_promotion_review": bool((r.readiness or {}).get("ready_for_promotion_review", False)),
                "issues_count": len(r.issues),
            }
        )
    csv_path = out_dir / "paper_comparison.csv"
    pd.DataFrame(csv_rows).to_csv(csv_path, index=False)

    json_path = out_dir / "paper_audit_report.json"
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "price_source": price_source,
        "databases_audited": len(reports),
        "reports": [r.to_dict() for r in reports],
    }
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))

    png_path = out_dir / "paper_comparison.png"
    plot_comparison_chart(reports, png_path)
    return {"csv": csv_path, "json": json_path, "png": png_path}


def send_telegram_report(
    reports: list[StrategyAuditReport],
    price_source: str,
    only_issues: bool = False,
    send_chart: bool = False,
    saved_png: Path | None = None,
) -> bool:
    client = TelegramClient.from_env(require_chat_id=True)
    if client is None:
        print("Aviso: TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID ausentes no ambiente/.env; nada enviado ao Telegram.")
        return False
    digest = format_audit_digest(reports, price_source, only_issues=only_issues)
    if digest is None:
        return False
    client.send_message(digest)
    if send_chart and reports:
        if saved_png is not None and saved_png.exists():
            client.send_photo(saved_png, caption=f"Comparativo Paper Trading ({price_source})")
        else:
            with tempfile.TemporaryDirectory() as tmp:
                p = plot_comparison_chart(reports, Path(tmp) / "paper_comparison.png")
                client.send_photo(p, caption=f"Comparativo Paper Trading ({price_source})")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=STATE_DIR, help="pasta com os bancos *.db (padrão: paper_state/)")
    parser.add_argument("--db", type=Path, action="append", default=None, help="caminho específico de banco .db (pode repetir)")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="pasta do cache OHLCV (padrão: data/)")
    parser.add_argument("--mode", choices=["all", "local", "testnet", "live", "live_dryrun"], default="all")
    parser.add_argument("--offline", action="store_true", help="não acessa a rede; usa apenas o cache local em data/")
    parser.add_argument("--refresh", action="store_true", help="atualiza o cache OHLCV antes de auditar")
    parser.add_argument("--out-dir", type=Path, default=RESULTS_DIR, help="pasta para salvar CSV/JSON/PNG (padrão: results/)")
    parser.add_argument("--no-save", action="store_true", help="apenas exibe no terminal sem gravar arquivos em results/")
    parser.add_argument("--strict", action="store_true", help="retorna código de saída 1 se houver qualquer FALHA na auditoria")
    parser.add_argument("--telegram", action="store_true", help="envia o resumo consolidado da auditoria para o Telegram")
    parser.add_argument("--telegram-on-issue", action="store_true", help="envia ao Telegram apenas se houver AVISO ou FALHA")
    parser.add_argument("--telegram-chart", action="store_true", help="anexa o gráfico PNG comparativo ao envio no Telegram")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    db_paths = args.db if args.db else discover_paper_dbs(args.state_dir, mode=args.mode)
    if not db_paths:
        print(f"Nenhum banco de paper trading inicializado encontrado em: {args.state_dir}")
        return 0

    symbols = collect_needed_symbols(db_paths, args.data_dir)
    data_by_tf, live_prices, price_source = prepare_market_data(
        symbols, args.data_dir, refresh=args.refresh, offline=args.offline
    )

    reports = audit_all(
        state_dir=args.state_dir,
        db_paths=db_paths,
        mode=args.mode,
        data_by_tf=data_by_tf,
        live_prices=live_prices,
        data_dir=args.data_dir,
    )

    print_summary_table(reports, price_source)
    print_detailed_reports(reports)

    saved_png: Path | None = None
    if not args.no_save:
        saved = save_outputs(reports, args.out_dir, price_source)
        saved_png = saved["png"]
        print(
            f"Arquivos salvos: {saved['csv'].relative_to(ROOT) if ROOT in saved['csv'].parents else saved['csv']} | "
            f"{saved['json'].relative_to(ROOT) if ROOT in saved['json'].parents else saved['json']} | "
            f"{saved['png'].relative_to(ROOT) if ROOT in saved['png'].parents else saved['png']}"
        )

    if args.telegram or args.telegram_on_issue:
        only_issues = bool(args.telegram_on_issue and not args.telegram)
        if send_telegram_report(
            reports,
            price_source,
            only_issues=only_issues,
            send_chart=args.telegram_chart,
            saved_png=saved_png,
        ):
            print("Resumo enviado ao Telegram.")

    if args.strict and any(r.audit_status == "FAIL" for r in reports):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
