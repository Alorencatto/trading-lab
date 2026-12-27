#!/usr/bin/env python3
"""Bot e utilitário de Telegram do Crypto Trading Lab (somente leitura + setup de chat_id)."""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import DATA_DIR  # noqa: E402
from crypto_lab.paper.runner import STATE_DIR, load_dotenv  # noqa: E402
from crypto_lab.paper.telegram import (  # noqa: E402
    TelegramBotServer,
    TelegramClient,
    TelegramError,
)


def cmd_discover() -> int:
    client = TelegramClient.from_env(require_chat_id=False)
    if client is None:
        print("Erro: defina TELEGRAM_BOT_TOKEN no arquivo .env primeiro (crie o bot com @BotFather).")
        return 2
    me = client.get_me()
    username = me.get("username", "seu_bot")
    print(f"Bot autenticado: @{username} (id={me.get('id')})")
    chats = client.discover_chats()
    if not chats:
        print()
        print(f"Nenhuma mensagem encontrada ainda. Abra https://t.me/{username} no Telegram,")
        print("clique em Começar (/start) ou envie 'oi' e rode este comando novamente.")
        return 0
    print()
    print("Chats encontrados nas mensagens recentes:")
    for c in chats:
        handle = f" (@{c['username']})" if c["username"] else ""
        print(f"  • TELEGRAM_CHAT_ID={c['chat_id']}  | tipo={c['type']} | nome={c['name']}{handle} | última={c['last_text']!r}")
    print()
    print("Copie o TELEGRAM_CHAT_ID acima para o seu arquivo .env e teste com:")
    print("  python scripts/telegram_bot.py --test")
    return 0


def cmd_test(custom_msg: str | None = None) -> int:
    client = TelegramClient.from_env(require_chat_id=True)
    if client is None:
        print("Erro: defina TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID no arquivo .env.")
        print("Dica: se já tem o token, descubra seu chat_id com: python scripts/telegram_bot.py --discover-chat-id")
        return 2
    me = client.get_me()
    msg = custom_msg or (
        f"[crypto-trading-lab] Bot @{me.get('username', 'bot')} conectado com sucesso!\n"
        "Se deixar `python scripts/telegram_bot.py --serve` ativo, envie /help para consultar /status, /audit e /chart."
    )
    client.send_message(msg)
    print(f"Mensagem enviada com sucesso para TELEGRAM_CHAT_ID={client.chat_id} via @{me.get('username')}.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--discover-chat-id", action="store_true", help="descobre seu TELEGRAM_CHAT_ID após enviar /start ao bot")
    action.add_argument("--test", action="store_true", help="envia uma mensagem de teste para TELEGRAM_CHAT_ID")
    action.add_argument("--send", default=None, metavar="MENSAGEM", help="envia uma mensagem avulsa e encerra")
    action.add_argument("--poll-once", action="store_true", help="processa comandos pendentes uma vez e encerra")
    action.add_argument("--serve", action="store_true", help="fica rodando em long-polling respondendo a /status, /audit, /chart, /orders, /ping")
    parser.add_argument("--state-dir", type=Path, default=STATE_DIR, help="pasta com os bancos *.db (padrão: paper_state/)")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="pasta do cache OHLCV (padrão: data/)")
    parser.add_argument("--offline", action="store_true", help="usa apenas preços do cache local em data/")
    parser.add_argument("--poll-timeout", type=int, default=25, help="timeout (s) de long-polling no modo --serve")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    args.state_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(args.state_dir / "telegram_bot.log")],
    )

    if not (args.discover_chat_id or args.test or args.send or args.poll_once or args.serve):
        parser.print_help()
        return 0

    try:
        if args.discover_chat_id:
            return cmd_discover()
        if args.test:
            return cmd_test()
        if args.send:
            return cmd_test(args.send)

        client = TelegramClient.from_env(require_chat_id=True)
        if client is None:
            print("Erro: defina TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID no arquivo .env.")
            return 2
        server = TelegramBotServer(
            client=client,
            state_dir=args.state_dir,
            data_dir=args.data_dir,
            offline=args.offline,
        )
        if args.poll_once:
            n = server.poll_once(poll_timeout=0)
            print(f"Comandos autorizados processados: {n}")
            return 0
        if args.serve:
            me = client.get_me()
            print(f"Bot @{me.get('username')} escutando comandos do chat {client.chat_id}. Ctrl+C para encerrar.")
            server.serve_forever(poll_timeout=args.poll_timeout)
            return 0
    except KeyboardInterrupt:
        print("\nBot encerrado pelo usuário.")
        return 0
    except (TelegramError, ValueError) as exc:
        print(f"Erro: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
