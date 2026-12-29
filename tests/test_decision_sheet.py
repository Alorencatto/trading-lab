import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.data import SYMBOLS
from crypto_lab.paper.audit import audit_db
from crypto_lab.paper.decisions import (
    attach_decision_sheet,
    build_decision_sheet,
    collect_portfolios,
    decision_sheet_html,
    decision_sheet_markdown,
    prospective_days,
)
from crypto_lab.paper.radar import PRIMARY, build_radar, radar_markdown, render_html
from crypto_lab.paper.runner import PaperTrader, resolve_research_spec
from crypto_lab.research.signals import generate_targets

NOW = pd.Timestamp("2026-12-29 12:00", tz="UTC")


def history(end="2026-12-28", n=420):
    idx = pd.date_range(end=end, periods=n, tz="UTC")
    close = pd.Series(range(100, n + 100), index=idx, dtype=float)
    return {
        s: pd.DataFrame(
            {"open": close, "close": close, "high": close + 1, "low": close - 1, "volume": 10.0}
        )
        for s in SYMBOLS
    }


def radar_with(data, audit="OK", delay=1.0, now=NOW):
    t = data["BTC/USDT"].index[-1]
    views, audits = [], []
    for slug in PRIMARY:
        key = "research:" + slug
        targets = generate_targets(resolve_research_spec(slug), data).iloc[-1].to_dict()
        views.append(SimpleNamespace(
            strategy_id=key, mode="local", last_processed_candle=t, new_targets=targets,
            universe_symbols=SYMBOLS, kill_switch=False,
        ))
        audits.append(SimpleNamespace(
            strategy=key, mode="local", last_candle_utc=t, audit_status=audit, kill_switch=False,
            last_delay_minutes=delay, issues=[], processed_count=2,
        ))
    return build_radar(data, t, views, audits, 15, now)


def by_key(sheet):
    return {d["key"]: d for d in sheet["decisions"]}


def test_prospective_days_counts_only_window():
    assert prospective_days(["2026-12-26 00:00:00", "2026-12-27 00:00:00"]) == 0
    assert prospective_days(["2026-12-27", "2026-12-28", "2026-12-28", "2026-12-29"]) == 2


def test_audit_readiness_adds_prospective_days(tmp_path):
    data = history()
    trader = PaperTrader(mode="local", state_dir=tmp_path, spec=resolve_research_spec("keltner_50_20_b25_btc_sma200"))
    try:
        for day in data["BTC/USDT"].index[-3:]:
            cut = {s: d.loc[:day] for s, d in data.items()}
            trader.run_cycle(data=cut, prices={s: float(cut[s]["close"].iloc[-1]) for s in SYMBOLS})
    finally:
        trader.store.close()
    rep = audit_db(tmp_path / "paper_trading_keltner_50_20_b25_btc_sma200.db", data_by_tf={"1d": data})
    rd = rep.readiness
    assert rd["days_accumulated"] == 3
    assert rd["prospective_days"] == 1
    assert rd["prospective_start"] == "2026-12-28"
    assert "não ativa o modo live" in rd["prospective_note"]


def test_released_when_quality_ok(tmp_path):
    r = radar_with(history())
    assert not r["errors"]
    sheet = attach_decision_sheet(r, tmp_path, data=history(), now=NOW)
    assert sheet["state"] == "liberada"
    rows = by_key(sheet)
    assert set(rows) == {
        "alocacao", "reversoes", "promocao", "estrategia_congelada",
        "pendencia_operacional", "curtissimo_prazo", "live", "proximo_fechamento",
    }
    for d in sheet["decisions"]:
        assert d["state"] == "liberada"
        assert d["candle"] == "2026-12-28"
        assert d["action"] and d["reason"] and d["evidence"]
    assert rows["promocao"]["action"] == "Não promover nenhuma estratégia."
    assert "keltner_20_14_b2_x0" in rows["estrategia_congelada"]["action"]
    assert rows["live"]["action"] == "Não ligar o modo live."
    assert "não ativa o modo live" in " ".join(rows["promocao"]["evidence"])
    assert any("Donchian" in e for e in rows["proximo_fechamento"]["evidence"])
    assert any("Keltner" in e for e in rows["proximo_fechamento"]["evidence"])
    assert any("SMA150" in e for e in rows["proximo_fechamento"]["evidence"])


def test_suspended_on_audit_warn_and_stale_candle(tmp_path):
    r = radar_with(history(), audit="WARN", delay=501.0)
    sheet = attach_decision_sheet(r, tmp_path, data=history(), now=NOW)
    assert sheet["state"] == "suspensa"
    assert any("auditoria WARN" in m for m in sheet["quality_lock"]["reasons"])
    rows = by_key(sheet)
    assert rows["alocacao"]["state"] == "suspensa"
    assert rows["alocacao"]["action"].startswith("Conclusão suspensa")
    assert rows["promocao"]["state"] == "suspensa"
    # Regras fixas e a pendência operacional continuam visíveis.
    assert rows["live"]["state"] == "liberada"
    assert rows["pendencia_operacional"]["action"].startswith("Rodar o ciclo diário logo após 21:00 BRT")
    html = render_html(r)
    assert "Conclusão suspensa" in html and "Motivos da suspensão" in html
    assert "Folha de decisões" in radar_markdown(r)

    stale = radar_with(history(end="2026-12-27"))
    sheet2 = attach_decision_sheet(stale, tmp_path, data=history(end="2026-12-27"), now=NOW)
    assert sheet2["state"] == "suspensa"
    assert any("diferente da última diária fechada" in m for m in sheet2["quality_lock"]["reasons"])


def test_missing_components_suspend(tmp_path):
    r = radar_with(history())
    r.pop("reversal_v3")
    sheet = attach_decision_sheet(r, tmp_path, now=NOW)
    assert sheet["state"] == "suspensa"
    assert any("reversal_v3 ausente" in m for m in sheet["quality_lock"]["reasons"])


def test_absent_portfolios_are_reported_without_numbers(tmp_path):
    r = radar_with(history())
    sheet = attach_decision_sheet(r, tmp_path, data=history(), now=NOW)
    ports = {p["key"]: p for p in sheet["portfolios"]}
    for key in ("best_spec", "cap15", "ensemble_diversified", "reversal_v1", "reversal_v3", "reversal_v4_20d"):
        assert ports[key]["status"] == "ausente"
        assert "rule_target" not in ports[key] and "ledger" not in ports[key]
        assert ports[key]["name"] in sheet["absent"]
        assert ports[key]["name"] not in sheet["included"]
    md = decision_sheet_markdown(sheet)
    assert "ausente" in md


def test_labels_separate_ledger_and_historical_simulation(tmp_path):
    r = radar_with(history())
    r["reversal"] = {"action": "Manter posição", "target": 0.5}
    (tmp_path / "reversal_v1.jsonl").write_text(
        json.dumps({"candle": "2026-12-28", "side": "WAIT_NEW_ENTRY", "target": 0.5, "qty": 0.0, "cash": 15.0, "equity": 15.0}) + "\n",
        encoding="utf-8",
    )
    sheet = attach_decision_sheet(r, tmp_path, data=history(), now=NOW)
    v1 = next(p for p in sheet["portfolios"] if p["key"] == "reversal_v1")
    assert v1["ledger"]["label"] == "ledger prospectivo"
    assert v1["ledger"]["state"] == "em caixa"
    assert v1["historical_simulation"]["label"] == "simulação histórica"
    assert v1["historical_simulation"]["target"] == 0.5
    text = " ".join(by_key(sheet)["reversoes"]["evidence"])
    assert "ledger prospectivo: em caixa" in text
    assert "simulação histórica: Manter posição · alvo 50%" in text
    html = decision_sheet_html(sheet)
    assert "ledger prospectivo" in html and "simulação histórica" in html


def test_live_price_is_context_only(tmp_path):
    data = history()
    r = radar_with(data)
    prices = {s: float(data[s]["close"].iloc[-1]) * 1.05 for s in SYMBOLS}
    sheet = attach_decision_sheet(r, tmp_path, data=data, prices=prices, now=NOW)
    assert sheet["live_context"]["label"] == "contexto"
    assert "não entra em nenhuma decisão" in decision_sheet_markdown(sheet)
    dumped = json.dumps(sheet, ensure_ascii=False)
    assert "—" not in dumped


def test_existing_radar_fields_preserved(tmp_path):
    r = radar_with(history())
    before = set(r)
    attach_decision_sheet(r, tmp_path, now=NOW)
    assert set(r) == before | {"decision_sheet"}
    json.dumps(r["decision_sheet"], allow_nan=False)
