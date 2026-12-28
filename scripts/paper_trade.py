#!/usr/bin/env python3
"""Execução Spot na Binance: simulação local, Testnet ou Produção (live com travas e dry-run)."""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.paper.broker import TestnetClient  # noqa: E402
from crypto_lab.paper.runner import STATE_DIR, STRATEGIES, PaperTrader, load_dotenv, notify_error  # noqa: E402

log = logging.getLogger("paper")


def fmt(x, nd=2):
    return "—" if x is None else f"{x:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def print_cycle(rep) -> None:
    print()
    print("=" * 78)
    print(f"PAPER TRADING — modo {rep.mode} — estratégia {rep.strategy}")
    print("=" * 78)
    print(f"Última vela fechada: abertura {rep.candle_open_utc} | fechamento {rep.candle_close_utc}")
    if rep.already_processed:
        print("Esta vela JÁ FOI PROCESSADA antes. Nenhuma ordem nova foi enviada (idempotente).")
    print()
    print(f"{'Par':<10} {'Sinal':<10} {'Peso-alvo':>10} {'Fechamento':>14} {'Preço atual':>14} {'Qtd':>14} {'Valor USDT':>12}")
    for s, p in rep.positions.items():
        print(
            f"{s:<10} {rep.signals.get(s, ''):<10} {rep.targets.get(s, 0) * 100:>9.1f}% "
            f"{fmt(rep.closes.get(s), 4):>14} {fmt(rep.prices.get(s), 4):>14} {p['qty']:>14.6f} {fmt(p['value']):>12}"
        )
    print()
    if rep.orders:
        print("Ordens executadas neste ciclo:")
        for o in rep.orders:
            lado = "COMPRA" if o["side"] == "BUY" else "VENDA"
            print(f"  {lado:<6} {o['qty']:.6f} {o['symbol']} | ref {fmt(o['ref_price'], 4)} | "
                  f"execução {fmt(o['fill_price'], 4)} | taxa {fmt(o['fee'], 4)} USDT")
    elif not rep.already_processed:
        print("Nenhuma ordem neste ciclo.")
    for s in rep.skipped:
        print(f"  Aviso: {s}")
    print()
    print(f"Caixa USDT:        {fmt(rep.cash)}")
    print(f"Patrimônio:        {fmt(rep.equity)} USDT  (inicial {fmt(rep.initial_capital)})")
    print(f"Pico:              {fmt(rep.peak)} USDT")
    print(f"Drawdown atual:    {fmt(rep.drawdown * 100)}%")
    if rep.kill_triggered_now:
        print("*** KILL SWITCH ACIONADO AGORA: novas compras bloqueadas. ***")
    elif rep.kill_switch:
        print("*** KILL SWITCH ATIVO: novas compras bloqueadas (use --reset para liberar). ***")
    else:
        print("Kill switch:       inativo")
    print()


def print_status(s: dict) -> None:
    if not s.get("initialized"):
        print("Nenhum estado de paper trading ainda. Rode: python scripts/paper_trade.py --once")
        return
    print()
    print("=" * 78)
    print(f"STATUS DO PAPER TRADING — modo {s['mode']} — estratégia {s['strategy']}")
    print("=" * 78)
    print(f"Iniciado em:                 {s['created_at_utc']}")
    print(f"Última vela processada (abertura UTC): {s['last_processed_candle_open_utc']}")
    print(f"Capital inicial:             {fmt(s['initial_capital'])} USDT")
    print(f"Caixa:                       {fmt(s['cash'])} USDT")
    print(f"Valor das posições:          {fmt(s['positions_value'])} USDT")
    print(f"Patrimônio (marcado a mercado): {fmt(s['equity'])} USDT")
    print(f"PnL:                         {fmt(s['pnl'])} USDT ({fmt(s['pnl_pct'])}%)")
    print(f"Pico:                        {fmt(s['peak_equity'])} USDT")
    print(f"Drawdown atual:              {fmt(s['drawdown_pct'])}%  (limite {fmt(s['max_drawdown_limit_pct'])}%)")
    print(f"Kill switch:                 {'ATIVO — novas compras bloqueadas' if s['kill_switch'] else 'inativo'}")
    print()
    print(f"{'Par':<10} {'Qtd':>14} {'Preço':>14} {'Valor USDT':>12} {'Custo':>12} {'PnL aberto':>12} {'Peso-alvo':>10}")
    for sym, p in s["positions"].items():
        print(f"{sym:<10} {p['qty']:>14.6f} {fmt(p['price'], 4):>14} {fmt(p['value']):>12} "
              f"{fmt(p['cost_basis']):>12} {fmt(p['pnl']):>12} {s['targets'].get(sym, 0) * 100:>9.1f}%")
    print()
    print("Ordens recentes:")
    if not s["orders"]:
        print("  (nenhuma)")
    for o in s["orders"]:
        lado = "COMPRA" if o["side"] == "BUY" else "VENDA"
        print(f"  #{o['id']} {o['ts_utc']} | vela {o['candle_open_utc']} | {lado} {o['qty']:.6f} {o['symbol']} "
              f"@ {fmt(o['fill_price'], 4)} | taxa {fmt(o['fee'], 4)}")
    ex = s.get("exchange")
    if ex:
        label = "Conta Testnet" if s["mode"] == "testnet" else "Conta Binance Spot"
        print()
        print(f"{label} (fora do controle da estratégia):")
        print(f"  USDT livre na conta: {fmt(ex['usdt_free'])} (a estratégia só usa o caixa do próprio ledger)")
        if ex["foreign_assets"]:
            print("  Saldos ignorados: " + ", ".join(f"{q:g} {a}" for a, q in sorted(ex["foreign_assets"].items())))
        for w in ex["warnings"]:
            print(f"  ATENÇÃO: {w}")
    if s["events"]:
        print()
        print("Eventos recentes:")
        for e in s["events"]:
            print(f"  {e['ts_utc']} [{e['kind']}] {e['message']}")
    print()


def build_trader(args) -> PaperTrader:
    spec = None
    if args.ensemble or args.strategy == "ensemble":
        from crypto_lab.research.ensemble import load_ensemble
        epath = Path(args.ensemble) if args.ensemble else ROOT / "research" / "ensemble_spec.json"
        if not epath.is_absolute() and not epath.exists():
            epath = ROOT / epath
        spec = load_ensemble(epath)
        print(f"Usando ensemble: {spec.name} (" + ", ".join(f"{w:.0%} {s.name}" for s, w in spec.components) + ")")
    ref = None if spec is not None else (args.spec or ("research_best" if args.strategy == "research_best" else None))
    if spec is None:
      ref = args.spec or ("research_best" if args.strategy == "research_best" else None)
    if ref:
        from crypto_lab.paper.runner import resolve_research_spec
        spec = resolve_research_spec(ref)
        print(f"Usando spec do Research Loop: {spec.name}")
    testnet = None
    live = None
    if args.mode == "testnet":
        testnet = TestnetClient(
            os.environ.get("BINANCE_TESTNET_API_KEY", ""),
            os.environ.get("BINANCE_TESTNET_API_SECRET", ""),
            base_url=os.environ.get("BINANCE_TESTNET_BASE_URL", "https://testnet.binance.vision"),
        )
    elif args.mode == "live":
        from crypto_lab.paper.live import LIVE_BASE_URL, LiveClient, LiveSafetyConfig

        safety = LiveSafetyConfig.from_env(
            dry_run=args.dry_run,
            confirm_live=args.confirm_live,
            state_dir=STATE_DIR,
        )
        live = LiveClient(
            os.environ.get("BINANCE_LIVE_API_KEY", ""),
            os.environ.get("BINANCE_LIVE_API_SECRET", ""),
            safety=safety,
            base_url=os.environ.get("BINANCE_LIVE_BASE_URL", LIVE_BASE_URL),
        )
    capital = args.capital
    if capital is None:
        capital = live.safety.max_capital_usdt if live is not None else 10_000.0
    max_dd = args.max_drawdown
    if max_dd is None:
        max_dd = 0.15 if args.mode == "live" else 0.25

    return PaperTrader(
        mode=args.mode,
        strategy=args.strategy,
        capital=capital,
        max_drawdown=max_dd,
        testnet=testnet,
        live=live,
        spec=spec,
        universe=args.universe,
        ledger_tag=getattr(args, "tag", None),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["local", "testnet", "live"], default="local")
    parser.add_argument("--dry-run", action="store_true",
                        help="no --mode live, valida ordens em POST /api/v3/order/test sem executar dinheiro real")
    parser.add_argument("--confirm-live", action="store_true",
                        help="confirmação explícita obrigatória (junto com LIVE_ENABLED=1) para enviar ordens reais")
    parser.add_argument("--strategy", choices=sorted(STRATEGIES) + ["research_best", "ensemble"], default="donchian_1d")
    parser.add_argument("--ensemble", default=None, nargs="?", const="research/ensemble_spec.json",
                        help="portfólio combinado: caminho do JSON (padrão research/ensemble_spec.json)")
    parser.add_argument("--spec", default=None,
                        help="estratégia do Research Loop: caminho .json, nome salvo em research/specs/ ou research_best")
    parser.add_argument("--capital", type=float, default=None,
                        help="capital inicial em USDT (padrão: 10000 em local/testnet; LIVE_MAX_CAPITAL_USDT em live)")
    parser.add_argument("--max-drawdown", type=float, default=None,
                        help="fração do kill switch (padrão: 0.25 em local/testnet; 0.15 em live)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--once", action="store_true", help="processa a última vela fechada uma vez")
    action.add_argument("--status", action="store_true", help="mostra o estado atual")
    action.add_argument("--loop", action="store_true", help="roda continuamente")
    action.add_argument("--reset", action="store_true", help="zera o estado local do ledger")
    action.add_argument("--halt", nargs="?", const="Parada manual via CLI", default=None, metavar="MOTIVO",
                        help="aciona parada de emergência do modo live (cria paper_state/LIVE_HALT)")
    action.add_argument("--unhalt", action="store_true",
                        help="remove a parada de emergência (paper_state/LIVE_HALT)")
    parser.add_argument("--universe", choices=["core4", "ext8"], default="core4",
                        help="core4 = BTC/ETH/SOL/BNB (padrão); ext8 = + LINK/AVAX/ADA/XRP (banco separado)")
    parser.add_argument("--tag", default=None,
                        help="sufixo opcional para isolar o banco de paper (ex.: cap15 para simulação de 15 USDT)")
    parser.add_argument("--interval-minutes", type=float, default=60.0)
    parser.add_argument("--advisory", action="store_true",
                        help="MODO CONSULTIVO: não executa compras/vendas; gera dossiê Markdown detalhado para IA em advisory/")
    parser.add_argument("--ask-ai", action="store_true",
                        help="junto com --advisory, consulta a IA configurada no .env diretamente e salva a orientação")
    parser.add_argument("--advisory-out", type=Path, default=None,
                        help="caminho customizado do arquivo Markdown gerado pelo --advisory")
    parser.add_argument("--question", default=None,
                        help="pergunta específica opcional para incluir no final do dossiê para a IA")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(STATE_DIR / "paper_trading.log")],
    )

    halt_path = STATE_DIR / "LIVE_HALT"
    if args.halt is not None:
        from crypto_lab.paper.runner import notify
        from crypto_lab.paper.store import utc_now_str

        msg = f"{utc_now_str()} — {args.halt}"
        halt_path.write_text(msg + "\n")
        print(f"*** PARADA DE EMERGÊNCIA ATIVADA ({halt_path}): {msg} ***")
        notify(f"[crypto-trading-lab] *** PARADA DE EMERGÊNCIA LIVE ATIVADA ***: {msg}")
        return 0
    if args.unhalt:
        if halt_path.exists():
            halt_path.unlink()
            print("Parada de emergência removida (LIVE_HALT apagado).")
        else:
            print("Nenhuma parada de emergência estava ativa.")
        return 0

    if not (args.once or args.status or args.loop or args.reset):
        args.once = True

    if args.ask_ai and not args.advisory:
        args.advisory = True

    if args.advisory:
        from crypto_lab.paper.advisory import ADVISORY_DIR, ask_ai_on_briefing, generate_advisory_briefing

        # No modo consultivo não precisamos de credenciais live/testnet para simular os sinais
        orig_mode = args.mode
        if args.mode in ("live", "testnet"):
            args.mode = "local"
        trader = build_trader(args)
        db_existed = trader.store.path.exists() and trader.store.initialized
        try:
            res = generate_advisory_briefing(
                state_dir=STATE_DIR,
                out_dir=ADVISORY_DIR,
                explicit_out_path=args.advisory_out,
                single_trader=trader,
                user_capital_usdt=args.capital,
                user_question=args.question,
                refresh=True,
            )
            v = res["views"][0]
            print()
            print("=" * 86)
            print(f"MODO CONSULTIVO (SEM EXECUÇÃO) — {v.label} (origem solicitada: {orig_mode})")
            print("=" * 86)
            print(f"Vela fechada: {res['candle']} | Ação sugerida: {v.action} | Ordens propostas: {len(v.proposed_orders)}")
            print(f"Dossiê completo salvo em: {res['latest_path']}")
            print()
            if args.ask_ai:
                ai_res = ask_ai_on_briefing(res["markdown"], out_dir=ADVISORY_DIR, candle_date=res["candle"])
                print("-" * 86)
                print(f"ORIENTAÇÃO DA IA ({ai_res['provider']} · {ai_res['model']})")
                print("-" * 86)
                print(ai_res["answer"])
                print("-" * 86)
                print(f"Orientação salva em: {ai_res['latest_path']}")
        finally:
            p_db = trader.store.path
            trader.store.close()
            if not db_existed and p_db.exists():
                p_db.unlink()
        return 0

    ctx_label = f"paper_trade ({args.mode}/{args.spec or args.ensemble or args.strategy})"
    try:
        trader = build_trader(args)
    except Exception as exc:
        print(f"Erro: {exc}")
        if args.once or args.loop:
            notify_error(ctx_label, exc)
        return 2

    try:
        if args.reset:
            trader.reset()
            print(f"Estado ({trader.mode}) zerado. Capital inicial: {fmt(trader.capital)} USDT. "
                  f"Estratégia: {trader.strategy}.")
            if trader.mode in ("testnet", "live", "live_dryrun"):
                print("Obs.: o --reset limpa apenas o ledger local; os saldos na Binance não são alterados.")
            return 0
        if args.status:
            print_status(trader.status())
            return 0
        if args.once:
            print_cycle(trader.run_cycle())
            return 0
        if args.loop:
            print(f"Loop iniciado (intervalo {args.interval_minutes} min). Ctrl+C para parar.")
            last_err_alert = 0.0
            while True:
                try:
                    print_cycle(trader.run_cycle())
                except Exception as exc:  # rede, API etc.: registra e tenta no próximo ciclo
                    log.exception("Erro no ciclo de paper trading: %s", exc)
                    now_t = time.time()
                    if now_t - last_err_alert >= 1800:
                        notify_error(ctx_label, exc)
                        last_err_alert = now_t
                time.sleep(max(args.interval_minutes, 0.1) * 60)
    except KeyboardInterrupt:
        print("\nEncerrado pelo usuário.")
        return 0
    except Exception as exc:
        log.exception("Falha: %s", exc)
        print(f"Erro: {exc}")
        if args.once or args.loop:
            notify_error(ctx_label, exc)
        return 1
    finally:
        trader.store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
