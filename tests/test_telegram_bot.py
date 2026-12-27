"""Testes do cliente, alertas e bot interativo do Telegram."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import SYMBOLS  # noqa: E402
from crypto_lab.paper.audit import audit_all  # noqa: E402
from crypto_lab.paper.runner import PaperTrader  # noqa: E402
from crypto_lab.paper.telegram import (  # noqa: E402
    TelegramBotServer,
    TelegramClient,
    TelegramError,
    format_audit_digest,
    format_cycle_notification,
    format_error_notification,
    split_message,
)


def make_history(n: int = 250, trend: float = 0.015, end: str = "2026-02-10") -> dict[str, pd.DataFrame]:
    idx = pd.date_range(end=end, periods=n, freq="1D", tz="UTC")
    data: dict[str, pd.DataFrame] = {}
    for k, s in enumerate(SYMBOLS):
        base = 100.0 * (1 + k) * np.exp(trend * (1 + 0.04 * k) * np.arange(n))
        data[s] = pd.DataFrame(
            {"open": base * 0.998, "high": base * 1.01, "low": base * 0.99, "close": base, "volume": 100.0},
            index=idx,
        )
    return data


def write_cache(data: dict[str, pd.DataFrame], data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    for sym, df in data.items():
        out = df.reset_index().rename(columns={"index": "timestamp"})
        out["timestamp"] = out["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        out.to_csv(data_dir / f"{sym.replace('/', '')}_1d.csv", index=False)


class FakeTelegramTransport:
    """Simula a Bot API do Telegram em memória para validar requests, fotos e offsets."""

    def __init__(self):
        self.updates: list[dict] = []
        self.sent_messages: list[tuple[str, str]] = []
        self.sent_photos: list[tuple[str, str, bytes]] = []
        self.last_offset_seen: int | None = None

    def add_update(self, update_id: int, chat_id: str | int, text: str, username: str = "augusto"):
        self.updates.append(
            {
                "update_id": update_id,
                "message": {
                    "message_id": update_id * 10,
                    "chat": {"id": int(chat_id), "type": "private", "username": username, "first_name": "Augusto"},
                    "text": text,
                },
            }
        )

    def handle_request(self, method: str, url: str, params=None, json=None, data=None, files=None, timeout=None):
        class Resp:
            def __init__(self, code: int, payload: dict):
                self.status_code = code
                self._payload = payload
                self.content = b"1"
                self.text = str(payload)

            def json(self):
                return self._payload

        if url.endswith("/getMe"):
            return Resp(200, {"ok": True, "result": {"id": 999, "is_bot": True, "username": "cryptolab_test_bot"}})
        if url.endswith("/getUpdates"):
            offset = (params or {}).get("offset")
            self.last_offset_seen = offset
            items = [u for u in self.updates if offset is None or u["update_id"] >= int(offset)]
            return Resp(200, {"ok": True, "result": items})
        if url.endswith("/sendMessage"):
            cid = str(json["chat_id"])
            txt = json["text"]
            self.sent_messages.append((cid, txt))
            return Resp(200, {"ok": True, "result": {"message_id": len(self.sent_messages)}})
        if url.endswith("/sendPhoto"):
            cid = str(data["chat_id"])
            cap = data.get("caption", "")
            raw_bytes = files["photo"].read()
            self.sent_photos.append((cid, cap, raw_bytes))
            return Resp(200, {"ok": True, "result": {"message_id": len(self.sent_photos)}})
        return Resp(404, {"ok": False, "description": "método desconhecido"})


def test_split_message_and_token_redaction(monkeypatch):
    long_msg = "\n".join(f"linha {i}: " + ("x" * 60) for i in range(120))
    chunks = split_message(long_msg, max_len=1000)
    assert len(chunks) > 1
    assert all(len(c) <= 1000 for c in chunks)
    assert "linha 0:" in chunks[0] and "linha 119:" in chunks[-1]

    secret_token = "123456:SECRET_BOT_TOKEN_XYZ"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", secret_token)
    err_txt = format_error_notification("paper_trade", f"Connection error to https://api.telegram.org/bot{secret_token}/sendMessage")
    assert secret_token not in err_txt
    assert "<REDACTED>" in err_txt

    def broken_request(*a, **k):
        raise requests.ConnectionError(f"Failed URL https://api.telegram.org/bot{secret_token}/getMe")

    monkeypatch.setattr(requests, "request", broken_request)
    client = TelegramClient(token=secret_token, chat_id="777")
    with pytest.raises(TelegramError) as exc_info:
        client.get_me()
    assert secret_token not in str(exc_info.value)
    assert "<REDACTED>" in str(exc_info.value)


def test_discover_chats_and_cycle_push_notifications(tmp_path, monkeypatch):
    fake = FakeTelegramTransport()
    fake.add_update(10, 5551234, "/start", username="alorencatto")
    monkeypatch.setattr(requests, "request", fake.handle_request)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "999:TEST_TOKEN")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "5551234")

    client = TelegramClient.from_env()
    assert client is not None
    chats = client.discover_chats()
    assert len(chats) == 1
    assert chats[0]["chat_id"] == "5551234"
    assert chats[0]["username"] == "alorencatto"

    # 1) Ciclo com ordens envia push automaticamente
    up_data = make_history(trend=0.015)
    prices = {s: float(up_data[s].iloc[-1]["close"]) for s in SYMBOLS}
    trader = PaperTrader(mode="local", strategy="donchian_1d", state_dir=tmp_path / "state")
    rep = trader.run_cycle(data=up_data, prices=prices)
    assert rep.orders
    assert len(fake.sent_messages) == 1
    assert "Ordens executadas:" in fake.sent_messages[0][1]
    assert "COMPRA" in fake.sent_messages[0][1]

    # 2) Vela já processada (idempotente) não reenvia push
    rep_dup = trader.run_cycle(data=up_data, prices=prices)
    assert rep_dup.already_processed
    assert len(fake.sent_messages) == 1
    trader.store.close()

    # 3) Ciclo hold: silencioso por padrão, envia resumo se TELEGRAM_NOTIFY_HOLD=1
    down_data = make_history(trend=-0.01)
    down_prices = {s: float(down_data[s].iloc[-1]["close"]) for s in SYMBOLS}
    t_hold = PaperTrader(mode="local", strategy="donchian_1d", state_dir=tmp_path / "state_hold")
    rep_hold = t_hold.run_cycle(data=down_data, prices=down_prices)
    assert not rep_hold.orders
    assert format_cycle_notification(rep_hold, notify_hold=False) is None
    hold_msg = format_cycle_notification(rep_hold, notify_hold=True)
    assert hold_msg is not None and "100% CAIXA" in hold_msg
    t_hold.store.close()


def test_interactive_bot_whitelist_commands_chart_and_offset(tmp_path, monkeypatch):
    fake = FakeTelegramTransport()
    monkeypatch.setattr(requests, "request", fake.handle_request)

    full = make_history(trend=0.015)
    data_dir = tmp_path / "data"
    state_dir = tmp_path / "paper_state"
    write_cache(full, data_dir)
    prices = {s: float(full[s].iloc[-1]["close"]) for s in SYMBOLS}

    trader = PaperTrader(mode="local", strategy="donchian_1d", state_dir=state_dir, data_dir=data_dir)
    trader.run_cycle(data=full, prices=prices)
    trader.store.close()

    client = TelegramClient(token="999:TEST_TOKEN", chat_id="424242")
    bot = TelegramBotServer(client=client, state_dir=state_dir, data_dir=data_dir, offline=True)

    # Mensagem de invasor (chat_id diferente) deve ser ignorada sem resposta
    fake.add_update(100, 999999, "/status", username="invasor")
    # Mensagens do usuário autorizado (424242)
    fake.add_update(101, 424242, "/help")
    fake.add_update(102, 424242, "/ping")
    fake.add_update(103, 424242, "/status@cryptolab_test_bot local")
    fake.add_update(104, 424242, "/audit")
    fake.add_update(105, 424242, "/orders 5")
    fake.add_update(106, 424242, "/chart")
    fake.add_update(107, 424242, "/inexistente")

    handled = bot.poll_once()
    assert handled == 7  # os 7 comandos autorizados; o invasor foi descartado
    # Nenhuma mensagem nunca foi enviada ao chat 999999
    assert all(cid == "424242" for cid, _ in fake.sent_messages)
    assert all(cid == "424242" for cid, _, _ in fake.sent_photos)

    texts = "\n---\n".join(txt for _, txt in fake.sent_messages)
    assert "Bot de Monitoramento" in texts
    assert "pong |" in texts
    assert "Patrimônio:" in texts
    assert "Relatório Paper Trading" in texts
    assert "Últimas 4 ordens" in texts
    assert "Comando desconhecido: /inexistente" in texts

    # Gráfico PNG real enviado via sendPhoto
    assert len(fake.sent_photos) == 1
    _, caption, png_bytes = fake.sent_photos[0]
    assert "Paper Trading vs. Backtest Sombra" in caption
    assert png_bytes.startswith(b"\x89PNG")

    # Offset persistido: rodar poll_once de novo sem novos updates não reprocessa nada
    assert (state_dir / "telegram_offset.txt").read_text().strip() == "108"
    prev_msg_count = len(fake.sent_messages)
    assert bot.poll_once() == 0
    assert fake.last_offset_seen == 108
    assert len(fake.sent_messages) == prev_msg_count


def test_audit_digest_only_issues_filter(tmp_path):
    down_data = make_history(trend=-0.01)
    last_ts = down_data[SYMBOLS[0]].index[-1]
    prices = {s: float(down_data[s].loc[last_ts, "close"]) for s in SYMBOLS}
    state_dir = tmp_path / "paper_state"
    write_cache(down_data, tmp_path / "data")

    t = PaperTrader(mode="local", strategy="donchian_1d", state_dir=state_dir)
    t.run_cycle(data=down_data, prices=prices)
    prompt_ts = (last_ts + pd.Timedelta(days=1, minutes=2)).strftime("%Y-%m-%d %H:%M:%S UTC")
    t.store.conn.execute("UPDATE processed_candles SET processed_at_utc = ?", (prompt_ts,))
    t.store.commit()
    t.store.close()

    reports = audit_all(state_dir=state_dir, data_by_tf={"1d": down_data}, live_prices=prices)
    assert reports[0].audit_status == "OK"
    # Sem apontamentos -> only_issues=True retorna None (silencioso)
    assert format_audit_digest(reports, "cache", only_issues=True) is None
    # Digest normal retorna o resumo completo
    full_digest = format_audit_digest(reports, "cache", only_issues=False)
    assert full_digest is not None and "[OK] donchian_1d" in full_digest
