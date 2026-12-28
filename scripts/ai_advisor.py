#!/usr/bin/env python3
"""Gera o dossiê completo de todos os modelos para análise por IA (sem executar ordens),
com opção de consultar a IA direto no fluxo (--ask-ai) e enviar ao Telegram (--telegram)."""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import DATA_DIR  # noqa: E402
from crypto_lab.paper.advisory import (  # noqa: E402
    ADVISORY_DIR,
    ask_ai_on_briefing,
    generate_advisory_briefing,
)
from crypto_lab.paper.runner import STATE_DIR, load_dotenv  # noqa: E402
from crypto_lab.paper.telegram import TelegramClient  # noqa: E402

log = logging.getLogger("advisory")


def run_once(args) -> dict:
    res = generate_advisory_briefing(
        state_dir=args.state_dir,
        data_dir=args.data_dir,
        out_dir=args.out_dir,
        explicit_out_path=args.out,
        mode_filter=args.mode,
        user_capital_usdt=args.capital,
        user_question=args.question,
        offline=args.offline,
        refresh=args.refresh,
    )
    views = res["views"]
    n_reb = sum(1 for v in views if v.action == "REBALANCE")
    n_ord = sum(len(v.proposed_orders) for v in views)

    print()
    print("=" * 94)
    print("MODO CONSULTIVO (ADVISORY) — NENHUMA ORDEM FOI EXECUTADA")
    print("=" * 94)
    print(f"Vela fechada avaliada: {res['candle']} | Preços: {res['price_source']}")
    print(f"Modelos consolidados:  {len(views)} ({n_reb} sugerindo rebalanceamento, {n_ord} ordem(ns) proposta(s))")
    for v in views:
        active = [f"{s.split('/')[0]} {w * 100:.0f}%" for s, w in v.new_targets.items() if w > 1e-9]
        alloc = ", ".join(active) if active else "100% CAIXA (USDT)"
        print(f"  • {v.label:<48} -> {v.action:<9} | Alvo: {alloc}")
    print()
    print(f"Dossiê completo salvo em:")
    print(f"  -> {res['latest_path']}")
    if res["dated_path"].resolve() != res["latest_path"].resolve():
        print(f"  -> {res['dated_path']}")
    print("  (Pronto para anexar ou colar no ChatGPT, Claude, Gemini ou outra IA de sua preferência.)")
    print()

    if res.get("radar"):
        print(f"Radar local · {res['radar']['status']} · {args.out_dir / 'latest_radar.html'}")
    ai_res = None
    if args.ask_ai:
        print("Consultando IA configurada no .env sobre o dossiê gerado...")
        try:
            ai_res = ask_ai_on_briefing(
                res["markdown"],
                out_dir=args.out_dir,
                candle_date=res["candle"],
            )
            print("-" * 94)
            print(f"ORIENTAÇÃO DA IA ({ai_res['provider']} · {ai_res['model']})")
            print("-" * 94)
            print(ai_res["answer"])
            print("-" * 94)
            print(f"Resposta da IA salva em: {ai_res['latest_path']}")
            print()
        except Exception as exc:
            print(f"Aviso ao consultar IA direta: {exc}")
            print()

    if args.telegram:
        client = TelegramClient.from_env(require_chat_id=True)
        if client is None:
            print("Aviso: TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID não configurados no .env.")
        else:
            caption = (
                f"[crypto-trading-lab] Dossiê Consultivo IA — vela {res['candle']} "
                f"({len(views)} modelos, {n_ord} ordem(ns) sugerida(s), nenhuma executada)."
            )
            client.send_document(res["dated_path"], caption=caption)
            if ai_res is not None:
                client.send_message(f"[Orientação da IA — {ai_res['model']}]\n\n{ai_res['answer']}")
            print("Dossiê enviado para o seu Telegram.")

    res["ai_result"] = ai_res
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=STATE_DIR, help="pasta com os bancos *.db (padrão: paper_state/)")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="pasta do cache OHLCV (padrão: data/)")
    parser.add_argument("--out-dir", type=Path, default=ADVISORY_DIR, help="pasta para salvar os dossiês (padrão: advisory/)")
    parser.add_argument("--out", type=Path, default=None, help="caminho explícito opcional do arquivo Markdown principal")
    parser.add_argument("--mode", choices=["all", "local", "testnet", "live", "live_dryrun"], default="all",
                        help="quais carteiras de paper_state/ incluir no dossiê (padrão: all)")
    parser.add_argument("--capital", type=float, default=None,
                        help="seu capital real em USDT para a tabela prática (padrão: LIVE_MAX_CAPITAL_USDT ou 15 USDT)")
    parser.add_argument("--question", default=None,
                        help="pergunta específica opcional para incluir no pedido de análise à IA")
    parser.add_argument("--ask-ai", action="store_true",
                        help="além de salvar o arquivo, envia o dossiê direto à IA configurada no .env e grava a resposta")
    parser.add_argument("--telegram", action="store_true",
                        help="envia o arquivo .md do dossiê (e a resposta da IA, se --ask-ai) para o Telegram")
    parser.add_argument("--refresh", action="store_true", help="atualiza o cache de velas fechadas na Binance antes de gerar")
    parser.add_argument("--offline", action="store_true", help="usa apenas o cache local em data/, sem acessar a rede")
    parser.add_argument("--loop", action="store_true",
                        help="fica monitorando e gera novo dossiê automaticamente a cada nova vela diária fechada (sem operar)")
    parser.add_argument("--interval-minutes", type=float, default=10.0, help="intervalo de checagem no modo --loop")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    try:
        if not args.loop:
            run_once(args)
            return 0

        print(f"Loop consultivo iniciado (intervalo {args.interval_minutes} min, SEM executar ordens). Ctrl+C para parar.")
        last_candle_notified: str | None = None
        while True:
            try:
                # No loop, atualiza as velas fechadas (a menos que --offline) para detectar a virada das 21:00 BRT
                from crypto_lab.data import SYMBOLS, load_ohlcv, update_cache
                from crypto_lab.paper.runner import latest_common_candle

                if not args.offline:
                    for s in SYMBOLS:
                        update_cache(s, "1d", args.data_dir)
                core = {s: load_ohlcv(s, "1d", args.data_dir) for s in SYMBOLS}
                cur_candle = latest_common_candle(core).strftime("%Y-%m-%d")
                if cur_candle != last_candle_notified:
                    res = run_once(args)
                    last_candle_notified = res["candle"]
                else:
                    log.info("Vela %s já possui dossiê gerado neste loop; aguardando próximo fechamento.", cur_candle)
            except Exception as exc:
                log.exception("Erro no ciclo consultivo: %s", exc)
            time.sleep(max(args.interval_minutes, 0.1) * 60)
    except KeyboardInterrupt:
        print("\nEncerrado pelo usuário.")
        return 0
    except Exception as exc:
        print(f"Erro: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
