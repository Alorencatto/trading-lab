import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.data import SYMBOLS
from crypto_lab.engine import run_backtest
from crypto_lab.paper.reversal import BTC, evaluate, read_paper, record_paper, signals


def scenario():
    c = pd.Series(
        [100.0] * 75 + [75.0] * 8 + [88.0] + list(range(89, 110)),
        index=pd.date_range("2024-11-01", periods=105, tz="UTC"),
    )
    d = pd.DataFrame(
        {"open": c - 0.5, "close": c, "high": c + 1, "low": c - 1, "volume": 100.0}
    )
    return {s: d.copy() for s in SYMBOLS}


def test_entry_is_causal_and_executed_next_open():
    data = scenario()
    s = signals(data)
    assert s.target.iloc[:83].eq(0).all()
    assert s.action.iloc[83] == "Entrada"
    assert s.target.iloc[83] == 0.5
    assert s.stop.iloc[83:98].is_monotonic_increasing
    assert s.action.iloc[98] == "Saída · prazo de 15 dias"
    short = signals({k: v.iloc[:84] for k, v in data.items()})
    pd.testing.assert_frame_equal(short, s.iloc[:84])
    bt = run_backtest({BTC: data[BTC]}, s[["target"]].rename(columns={"target": BTC}))
    assert bt.trades.entry_time.iloc[0] == s.index[84]
    assert bt.trades.exit_time.iloc[0] == s.index[99]
    summary = evaluate(data, 15)
    assert summary["periods"][0]["closed"] == 1


@pytest.mark.parametrize("condition", ["volume", "breadth", "high", "drawdown"])
def test_requires_confirmation(condition):
    data = scenario()
    d = data[BTC]
    t = d.index[83]
    if condition == "volume":
        d.loc[t, "volume"] = 99
    if condition == "breadth":
        for sym in SYMBOLS[2:]:
            data[sym].loc[t, "close"] = 75
    if condition == "high":
        d.loc[d.index[82], "high"] = 88
    if condition == "drawdown":
        d.loc[d.index[:75], "close"] = 80
    assert signals(data).loc[t, "target"] == 0


def test_stop_exit():
    data = scenario()
    data[BTC].loc[data[BTC].index[84], "close"] = 70
    assert signals(data).action.iloc[84] == "Saída · stop móvel"


def test_forward_only_idempotent_and_costs(tmp_path):
    path = tmp_path / "reversal.jsonl"

    def cycle(day, price, action, target):
        t = pd.Timestamp(day, tz="UTC")
        return record_paper(
            path,
            {"candle": day, "action": action, "target": target},
            price,
            t + pd.Timedelta(days=1),
        )

    assert cycle("2026-01-01", 100, "Manter posição", 0.5)["qty"] == 0
    cycle("2026-01-02", 100, "Saída", 0.0)
    buy = cycle("2026-01-03", 100, "Entrada", 0.5)
    assert buy["cash"] == 7.5 and buy["qty"] < 0.075
    assert cycle("2026-01-03", 110, "Entrada", 0.5) == buy
    assert cycle("2026-01-04", 50, "Saída", 0.0)["side"] == "SKIP_MIN"
    sold = cycle("2026-01-05", 100, "Caixa", 0.0)
    assert sold["qty"] == 0 and sold["cash"] == pytest.approx(14.97753, abs=0.0001)
    assert read_paper(path) == sold
    assert len(path.read_text().splitlines()) == 5
    with pytest.raises(ValueError):
        cycle("2026-01-04", 100, "Caixa", 0.0)
    with pytest.raises(ValueError):
        record_paper(
            path,
            {"candle": "2026-01-01", "target": 0.0},
            100,
            pd.Timestamp("2026-01-10", tz="UTC"),
        )


def test_v2_rejects_crash_without_modifying_v1():
    data = scenario()
    for d in data.values():
        d.loc[d.index[75:83], ["open", "high", "low", "close"]] -= 10
    assert signals(data).target.iloc[83] == 0.5
    assert signals(data, "combinada").target.iloc[83] == 0


def test_v2_fails_breakout_before_ema():
    data = scenario()
    for d in data.values():
        d.loc[d.index[82], "high"] = 86
        d.loc[d.index[84], "close"] = 85
    assert signals(data).target.iloc[84] == 0.5
    assert signals(data, "combinada").action.iloc[84] == "Saída · rompimento perdido"


def test_v2_patience_and_prefix_invariance():
    data = scenario()
    for d in data.values():
        d.loc[d.index[84:87], "close"] = 88
    s = signals(data, "combinada")
    assert s.target.iloc[83:86].eq(0.5).all()
    assert s.action.iloc[86] == "Saída · sem progresso"
    for i in (83, 84, 86):
        prefix = signals({k: v.iloc[: i + 1] for k, v in data.items()}, "combinada")
        pd.testing.assert_frame_equal(prefix, s.iloc[: i + 1])
