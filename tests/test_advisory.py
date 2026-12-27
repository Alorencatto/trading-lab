"""Testes do Modo Consultivo para IA (geração de dossiê sem execução de ordens + consulta direta opcional)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import SYMBOLS  # noqa: E402
from crypto_lab.paper.advisory import (  # noqa: E402
    ask_ai_on_briefing,
    generate_advisory_briefing,
)
from crypto_lab.paper.runner import PaperTrader  # noqa: E402
from crypto_lab.paper.telegram import TelegramBotServer, TelegramClient  # noqa: E402
from crypto_lab.research import loop as loop_mod  # noqa: E402
from crypto_lab.research.dsl import validate_spec  # noqa: E402


def make_history(n: int = 260, trend: float = 0.015, end: str = "2026-02-15") -> dict[str, pd.DataFrame]:
    idx = pd.date_range(end=end, periods=n, freq="1D", tz="UTC")
    ripple = np.where(np.arange(n) % 2 == 0, 0.004, -0.004)
    data: dict[str, pd.DataFrame] = {}
    for k, s in enumerate(SYMBOLS):
        base = 100.0 * (1 + k) * np.exp(trend * (1 + 0.04 * k) * np.arange(n) + ripple)
        data[s] = pd.DataFrame(
            {"open": base * 0.998, "high": base * 1.012, "low": base * 0.988, "close": base, "volume": 500.0 + k * 50},
            index=idx,
        )
    return data


def write_cache(data: dict[str, pd.DataFrame], data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    for sym, df in data.items():
        out = df.reset_index().rename(columns={"index": "timestamp"})
        out["timestamp"] = out["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        out.to_csv(data_dir / f"{sym.replace('/', '')}_1d.csv", index=False)


def test_advisory_never_executes_orders_or_mutates_db(tmp_path):
    """Mesmo com sinal forte de COMPRA (REBALANCE), o modo consultivo apenas propõe as ordens no arquivo sem tocar no banco."""
    full = make_history(trend=0.015)
    prices = {s: float(full[s].iloc[-1]["close"]) for s in SYMBOLS}
    state_dir = tmp_path / "paper_state"
    out_dir = tmp_path / "advisory"

    # Inicializa banco em 100% caixa sem rodar ciclo (0 ordens, 0 velas processadas)
    spec = validate_spec(
        {
            "name": "keltner_50_20_b25_btc_sma200",
            "hypothesis": "teste",
            "signal_type": "keltner_breakout",
            "params": {"ema_window": 50, "atr_window": 20, "band_mult": 2.5, "exit_mult": 0.5},
            "regime_filter": "btc_sma",
            "regime_window": 200,
        }
    )
    trader = PaperTrader(mode="local", spec=spec, capital=100.0, state_dir=state_dir)
    trader.ensure_initialized()
    cash_before = trader.store.get_float("cash")
    orders_before = trader.store.order_count()
    last_proc_before = trader.store.last_processed()
    trader.store.close()

    res = generate_advisory_briefing(
        state_dir=state_dir,
        out_dir=out_dir,
        user_capital_usdt=15.0,
        user_question="Devo esperar pullback ou entrar já?",
        all_data_override=full,
        prices_override=prices,
    )

    # Verifica que o modelo sugeriu REBALANCE com 4 ordens de COMPRA propostas
    assert len(res["views"]) == 1
    v = res["views"][0]
    assert v.action == "REBALANCE"
    assert len(v.proposed_orders) == 4
    assert all(o.side == "BUY" for o in v.proposed_orders)

    # Verifica que o banco SQLite permaneceu 100% intocado (nenhuma ordem executada!)
    t_check = PaperTrader(mode="local", spec=spec, capital=100.0, state_dir=state_dir)
    assert t_check.store.get_float("cash") == pytest.approx(cash_before)
    assert t_check.store.order_count() == orders_before == 0
    assert t_check.store.last_processed() == last_proc_before is None
    assert all(p["qty"] == 0.0 for p in t_check.store.positions().values())
    t_check.store.close()

    # Verifica completude das seções do dossiê Markdown
    md = res["latest_path"].read_text(encoding="utf-8")
    for expected_section in (
        "MODO CONSULTIVO (SEM EXECUÇÃO)",
        "## 2. Panorama de Mercado",
        "Amplitude Interna (Market Breadth) e Correlação",
        "## 3. Mapa Técnico de Regimes",
        "## 4. Ação de Preço Recente (Últimas 10 Velas",
        "## 5. Consenso dos Modelos",
        "## 6. Diagnóstico Detalhado e Ordens Sugeridas",
        "Movimentações sugeridas por este modelo (pendentes — NÃO executadas):",
        "## 7. Tradução Prática para o Seu Capital",
        "## 8. Pedido de Análise para a IA",
        "Devo esperar pullback ou entrar já?",
    ):
        assert expected_section in md


def test_ask_ai_direct_and_missing_provider_handling(tmp_path, monkeypatch):
    for var in ("LLM_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)

    # 1) Sem chave configurada -> erro amigável orientando configuração
    with pytest.raises(RuntimeError, match="Nenhum provedor de IA configurado"):
        ask_ai_on_briefing("# Dossie teste", out_dir=tmp_path)

    # 2) Com função/provedor LLM configurado -> grava resposta e retorna orientação
    captured = {}

    def fake_llm(messages):
        captured["messages"] = messages
        return "1. **Diagnóstico:** Mercado em baixa estrutural.\n3. **Orientação:** Manter 100% em USDT."

    ai_res = ask_ai_on_briefing("# Dossie completo aqui", out_dir=tmp_path, candle_date="2026-02-15", llm_fn=fake_llm)
    assert "Manter 100% em USDT" in ai_res["answer"]
    assert captured["messages"][0]["role"] == "system"
    assert "# Dossie completo aqui" in captured["messages"][1]["content"]
    assert (tmp_path / "latest_ai_response.md").exists()
    assert (tmp_path / "ai_response_2026-02-15.md").exists()

    # 3) Via HTTP compatível com OpenAI (simulando LLM_API_KEY)
    monkeypatch.setenv("LLM_API_KEY", "SECRET_LLM_123")
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")

    def fake_post(url, headers=None, json=None, timeout=None):
        class R:
            status_code = 200
            text = "ok"

            def json(self):
                return {"choices": [{"message": {"content": "Recomendação via API HTTP: aguardar rompimento."}}]}

        assert headers["Authorization"] == "Bearer SECRET_LLM_123"
        assert json["temperature"] == pytest.approx(0.3)
        return R()

    monkeypatch.setattr(requests, "post", fake_post)
    assert loop_mod.detect_llm() is not None
    http_res = ask_ai_on_briefing("# Dossie HTTP", out_dir=tmp_path, candle_date="2026-02-15")
    assert "Recomendação via API HTTP" in http_res["answer"]


def test_cli_ai_advisor_and_telegram_briefing_document(tmp_path, monkeypatch):
    full = make_history(trend=-0.01)
    data_dir = tmp_path / "data"
    state_dir = tmp_path / "paper_state"
    out_dir = tmp_path / "advisory"
    write_cache(full, data_dir)

    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "ai_advisor.py"),
        "--state-dir",
        str(state_dir),
        "--data-dir",
        str(data_dir),
        "--out-dir",
        str(out_dir),
        "--capital",
        "15",
        "--offline",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "MODO CONSULTIVO (ADVISORY) — NENHUMA ORDEM FOI EXECUTADA" in proc.stdout
    assert (out_dir / "latest_briefing.md").exists()

    # Bot do Telegram enviando o arquivo .md via /briefing (sendDocument)
    uploaded_docs: list[tuple[str, str, bytes]] = []

    def fake_tg_req(method, url, params=None, json=None, data=None, files=None, timeout=None):
        class Resp:
            def __init__(self, payload):
                self.status_code = 200
                self.content = b"1"
                self.text = "ok"
                self._p = payload

            def json(self):
                return self._p

        if url.endswith("/getUpdates"):
            return Resp(
                {
                    "ok": True,
                    "result": [
                        {
                            "update_id": 500,
                            "message": {"chat": {"id": 777}, "text": "/briefing Vale entrar agora?"},
                        }
                    ],
                }
            )
        if url.endswith("/sendDocument"):
            uploaded_docs.append((str(data["chat_id"]), data.get("caption", ""), files["document"].read()))
            return Resp({"ok": True, "result": {"message_id": 1}})
        return Resp({"ok": True, "result": {"message_id": 1}})

    monkeypatch.setattr(requests, "request", fake_tg_req)
    client = TelegramClient(token="111:FAKE", chat_id="777")
    bot = TelegramBotServer(client=client, state_dir=state_dir, data_dir=data_dir, offline=True)
    assert bot.poll_once() == 1
    assert len(uploaded_docs) == 1
    cid, cap, raw_md = uploaded_docs[0]
    assert cid == "777"
    assert "Dossiê Consultivo IA" in cap
    decoded = raw_md.decode("utf-8")
    assert "Vale entrar agora?" in decoded
    assert "# Dossiê Quantitativo" in decoded
