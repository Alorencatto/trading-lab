import json
import sys
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.data import SYMBOLS
from crypto_lab.paper.decisions import attach_decision_sheet
from crypto_lab.paper.radar import BTC, json_safe, market, publish_radar, render_html, stats
from test_decision_sheet import NOW, history, radar_with
from test_radar import history as rising_history


def breakout_history():
    d = rising_history()
    for df in d.values():
        df.iloc[-6, df.columns.get_loc("close")] += 5
        df.iloc[-1, df.columns.get_loc("close")] += 10
    return d


def test_stack_counts_only_breakouts_with_closed_window():
    m = market(breakout_history())
    # Um rompimento maduro por ativo (índice -6). O do último dia ainda não tem t+5.
    assert m["recent"]["n"] == len(SYMBOLS) == 4
    assert m["previous"]["n"] == 0
    assert np.isfinite(m["recent"]["median_pct"])


def test_immature_breakout_does_not_count():
    base = rising_history()
    before = market(base)["recent"]["n"]
    for df in base.values():
        df.iloc[-1, df.columns.get_loc("close")] += 10
        df.iloc[-3, df.columns.get_loc("close")] += 10
    after = market(base)["recent"]["n"]
    assert after == before


def test_empty_sample_is_null_with_label():
    s = stats([np.nan, np.nan])
    assert s["n"] == 0
    assert s["median_pct"] is None and s["positive_pct"] is None
    assert s["label"] == "amostra insuficiente"
    m = market(rising_history())
    assert m["recent"]["n"] == 0
    assert m["recent"]["median_pct"] is None
    assert m["recent"]["label"] == "amostra insuficiente"


def test_json_safe_turns_non_finite_into_null():
    out = json_safe({"a": float("nan"), "b": [np.float64("inf"), 1.5], "c": {"d": np.nan}})
    assert out == {"a": None, "b": [None, 1.5], "c": {"d": None}}
    json.dumps(out, allow_nan=False)


def test_publish_radar_writes_json_without_nan(tmp_path, monkeypatch):
    data = history(end="2026-12-27")
    candle = data[BTC].index[-1]

    def fake_audit(**kwargs):
        return []

    monkeypatch.setattr("crypto_lab.paper.radar.audit_all", fake_audit)
    radar = publish_radar(tmp_path, data, candle, [], tmp_path, {}, 15)
    text = (tmp_path / "latest_radar.json").read_text(encoding="utf-8")
    assert "NaN" not in text
    loaded = json.loads(text, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    for key in ("recent", "previous"):
        sample = loaded["market"][key]
        assert sample["median_pct"] is None or np.isfinite(sample["median_pct"])
    assert (tmp_path / "latest_radar.html").exists()
    assert "decision_sheet" in radar


class _Details(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.opened_with_open_attr = 0
        self.ids = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "details":
            if "open" in attrs:
                self.opened_with_open_attr += 1
            self.stack.append(tag)


def _panel(tmp_path):
    data = history()
    r = radar_with(data, audit="WARN", delay=501.0)
    attach_decision_sheet(r, tmp_path, data=data, now=NOW)
    return r, render_html(r)


def test_simple_panel_has_main_sections_in_order(tmp_path):
    r, html = _panel(tmp_path)
    ids = ["cabecalho", "folha-decisoes", "saude", "carteiras", "gatilhos", "detalhes"]
    positions = [html.index(f'id="{i}"') for i in ids]
    assert positions == sorted(positions)
    assert "Motivos da suspensão" in html
    assert "limite 10 min" in html
    assert "Dias prospectivos" in html
    assert "<button" not in html.lower()


def test_simple_panel_details_are_collapsed_and_keep_legacy_content(tmp_path):
    r, html = _panel(tmp_path)
    parser = _Details()
    parser.feed(html)
    assert parser.opened_with_open_attr == 0
    legacy = html[html.index('id="detalhes"'):]
    for title in ("Carteiras principais", "Próximo fechamento diário", "Rompimentos sustentados"):
        assert title in legacy
        assert title not in html[: html.index('id="detalhes"')]
    # Evidência de cada decisão fica recolhida.
    assert html.count("<summary>Evidência</summary>") == len(r["decision_sheet"]["decisions"])


def test_simple_panel_absent_portfolios_have_no_numbers(tmp_path):
    r, html = _panel(tmp_path)
    table = html[html.index('id="carteiras"'): html.index('id="gatilhos"')]
    for p in r["decision_sheet"]["portfolios"]:
        if not p["present"]:
            row_start = table.index(p["name"])
            row = table[row_start: table.index("</tr>", row_start)]
            assert row.count("ausente") >= 3
            assert "0" not in row.replace(p["name"], "")
