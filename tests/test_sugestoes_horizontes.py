"""Testes das 9 sugestões por horizonte (paper, best_spec, ensemble, 15 USDT, V3/V4 20d, docs)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import SYMBOLS
from crypto_lab.paper.audit import audit_db
from crypto_lab.paper.reversal import (
    PROSPECTIVE_START,
    record_paper_v3,
    record_paper_v4_20d,
    snapshot_v3_prospective,
    snapshot_v4_20d_prospective,
)
from crypto_lab.paper.runner import (
    MIN_SPOT_NOTIONAL_USDT,
    PaperTrader,
    filter_small_capital_weights,
    resolve_research_spec,
)
from crypto_lab.research.ensemble import validate_ensemble


def _synthetic_data(days: int = 240, trending_up: bool = True) -> dict[str, pd.DataFrame]:
    idx = pd.date_range("2026-05-01", periods=days, freq="1D", tz="UTC")
    out = {}
    for i, sym in enumerate(SYMBOLS):
        t = np.arange(days, dtype=float)
        base = 100.0 * (i + 1)
        if trending_up:
            close = base * (1.0 + 0.002 * t + 0.01 * np.sin(t / 7.0))
        else:
            close = base * (1.0 - 0.001 * t + 0.01 * np.sin(t / 7.0))
        out[sym] = pd.DataFrame(
            {
                "open": close * 0.999,
                "high": close * 1.015,
                "low": close * 0.985,
                "close": close,
                "volume": np.full(days, 1000.0),
            },
            index=idx,
        )
    return out


def test_ensemble_ledgers_do_not_collide(tmp_path):
    """Item 3: ensembles distintos usam bancos isolados pelo slug e não colidem."""
    spec_a = {
        "name": "a_donchian",
        "hypothesis": "teste",
        "signal_type": "donchian",
        "params": {"entry_window": 20, "exit_window": 10},
    }
    spec_b = {
        "name": "b_ema",
        "hypothesis": "teste",
        "signal_type": "ema_cross",
        "params": {"fast": 10, "slow": 30},
    }
    ens_2way = validate_ensemble({"name": "ensemble_2way", "components": [{"spec": spec_a, "weight": 0.5}, {"spec": spec_b, "weight": 0.5}]})
    ens_div = validate_ensemble({"name": "ensemble_diversified", "components": [{"spec": spec_a, "weight": 0.6}, {"spec": spec_b, "weight": 0.4}]})

    data = _synthetic_data(120)
    prices = {s: float(df["close"].iloc[-1]) for s, df in data.items()}

    t1 = PaperTrader(mode="local", spec=ens_2way, state_dir=tmp_path)
    t2 = PaperTrader(mode="local", spec=ens_div, state_dir=tmp_path)
    try:
        assert t1.store.path.name == "paper_trading_ensemble_2way.db"
        assert t2.store.path.name == "paper_trading_ensemble_diversified.db"
        assert t1.store.path != t2.store.path
        r1 = t1.run_cycle(data=data, prices=prices)
        r2 = t2.run_cycle(data=data, prices=prices)
        assert not r1.already_processed
        assert not r2.already_processed
        assert r1.delay_minutes is not None and r1.delay_minutes >= 0.0
    finally:
        t1.store.close()
        t2.store.close()


def test_research_best_has_dedicated_ledger_and_cap15_is_isolated(tmp_path):
    """Itens 2 e 4: best_spec tem ledger próprio e versão 15 USDT respeita mínimo de 5 USDT e passa na auditoria."""
    best = resolve_research_spec("research_best")
    data = _synthetic_data(120, trending_up=True)
    prices = {s: float(df["close"].iloc[-1]) for s, df in data.items()}

    t_std = PaperTrader(mode="local", spec=best, state_dir=tmp_path)
    t_15 = PaperTrader(mode="local", spec=best, capital=15.0, ledger_tag="cap15", state_dir=tmp_path)
    try:
        assert t_std.store.path.name == f"paper_trading_{best.slug}.db"
        assert t_15.store.path.name == f"paper_trading_{best.slug}_cap15.db"
        rep_std = t_std.run_cycle(data=data, prices=prices)
        rep_15 = t_15.run_cycle(data=data, prices=prices)
        # Nenhuma ordem abaixo de 5 USDT no ledger de 15 USDT
        for o in rep_15.orders:
            if o["side"] == "BUY":
                assert o["gross"] >= MIN_SPOT_NOTIONAL_USDT - 1e-6
        # Auditoria do ledger de 15 USDT não gera FAIL de peso ou ação
        aud = audit_db(t_15.store.path, data_by_tf={"1d": data}, live_prices=prices)
        fail_codes = [i.code for i in aud.issues if i.severity == "FAIL"]
        assert fail_codes == []
        # Item 1: readiness report presente e em acúmulo (apenas 1 dia < 60)
        assert aud.readiness["days_accumulated"] == 1
        assert aud.readiness["min_days_required"] == 60
        assert aud.readiness["ready_for_promotion_review"] is False
        assert rep_std.strategy == f"research:{best.slug}"
    finally:
        t_std.store.close()
        t_15.store.close()


def test_small_capital_concentration_rule_15_usdt():
    """Item 4: 4 ativos com 25% em 15 USDT (3,75 USDT cada) concentram em até 2 ativos >= 5 USDT."""
    raw = {s: 0.25 for s in SYMBOLS}
    filtered, warns = filter_small_capital_weights(raw, 15.0)
    active = {s: w for s, w in filtered.items() if w > 0}
    assert 1 <= len(active) <= 2
    assert all(w * 15.0 >= MIN_SPOT_NOTIONAL_USDT for w in active.values())
    assert len(warns) == 1


def test_prospective_reversal_v3_and_v4_20d_ledgers(tmp_path):
    """Item 5: ledgers prospectivos V3 e V4 20d registram marcações a partir de 28/12/2026 com idempotência."""
    data = _synthetic_data(240, trending_up=True)
    now = pd.Timestamp("2026-12-29 00:05:00", tz="UTC")
    expected_candle = "2026-12-28"
    # Ajusta última vela do índice sintético para 2026-12-28
    new_idx = pd.date_range(end=expected_candle, periods=240, freq="1D", tz="UTC")
    data = {s: df.set_index(new_idx) for s, df in data.items()}
    prices = {s: float(df["close"].iloc[-1]) for s, df in data.items()}

    snap_v3 = snapshot_v3_prospective(data)
    snap_v4 = snapshot_v4_20d_prospective(data)
    assert snap_v3["candle"] == expected_candle
    assert snap_v4["candle"] == expected_candle
    assert snap_v3["prospective_start"] == PROSPECTIVE_START
    assert snap_v4["prospective_start"] == PROSPECTIVE_START

    p_v3 = tmp_path / "reversal_v3.jsonl"
    p_v4 = tmp_path / "reversal_v4_20d.jsonl"
    row_v3 = record_paper_v3(p_v3, snap_v3, prices["BTC/USDT"], now, initial_capital=15.0)
    row_v3_dup = record_paper_v3(p_v3, snap_v3, prices["BTC/USDT"], now, initial_capital=15.0)
    assert row_v3 == row_v3_dup
    assert row_v3["is_prospective"] is True
    assert row_v3["delay_minutes"] == pytest.approx(5.0, abs=0.1)

    row_v4 = record_paper_v4_20d(p_v4, snap_v4, prices, now, initial_capital=15.0)
    row_v4_dup = record_paper_v4_20d(p_v4, snap_v4, prices, now, initial_capital=15.0)
    assert row_v4 == row_v4_dup
    assert row_v4["is_prospective"] is True
    assert row_v4["delay_minutes"] == pytest.approx(5.0, abs=0.1)

    # Simula sinal de Entrada na V3 e valida lote mínimo >= 5 USDT
    sig_buy = {"candle": expected_candle, "target": 0.5, "action": "Entrada"}
    p_v3_buy = tmp_path / "reversal_v3_buy.jsonl"
    r_buy = record_paper_v3(p_v3_buy, sig_buy, 50000.0, now, initial_capital=15.0)
    assert r_buy["side"] == "BUY"
    assert r_buy["qty"] * 50000.0 >= MIN_SPOT_NOTIONAL_USDT


def test_frozen_docs_and_readme_alignment():
    """Itens 6, 8 e 9: regra de promoção, decisão de curtíssimo prazo, README e ensemble_report alinhados."""
    regra = (ROOT / "docs/regra_promocao.md").read_text(encoding="utf-8")
    curto = (ROOT / "docs/decisao_curtissimo_prazo.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    ens_rep = (ROOT / "research/ensemble_report.md").read_text(encoding="utf-8")

    assert "28/12/2026" in regra
    assert "60 a 90 dias" in regra
    assert "NÃO PROMOVER" in curto
    assert "2023-06-30" in readme
    assert "2023-07-01 a 2024-12-31" in readme
    assert "60 a 90 dias" in readme
    assert "maior Sharpe na validação" in ens_rep
    assert "maior Sharpe no OOS" not in ens_rep
