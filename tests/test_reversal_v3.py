import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.engine import run_backtest
from crypto_lab.research.reversal_v3 import BTC, FAMILIES, candidate, snapshot


def history(tail):
    prices = list(range(100, 220)) + tail
    idx = pd.date_range("2025-01-01", periods=len(prices), tz="UTC")
    c = pd.Series(prices, index=idx, dtype=float)
    return {
        BTC: pd.DataFrame(
            {"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1.0}
        )
    }


@pytest.mark.parametrize("family", FAMILIES)
def test_no_future_inputs(family):
    core = history([210, 212, 220, 218, 225, 100])
    data = candidate(core, family, 100)
    prefix = candidate({BTC: core[BTC].iloc[:-3]}, family, 100)
    pd.testing.assert_frame_equal(prefix, data.iloc[:-3])


def test_trend_gate_exit_and_execution():
    assert snapshot(history([120]))["target"] == 0
    data = history([210, 212, 220, 218])
    s = candidate(data, "rsi", 100)
    assert s.iloc[120].action == "Entrada"
    assert s.iloc[122].action == "Saída · média"
    result = run_backtest(
        data, s[["target"]].rename(columns={"target": BTC}), initial_capital=15
    )
    assert result.trades.entry_time.iloc[0] == s.index[121]
    assert result.trades.exit_time.iloc[0] == s.index[123]
    assert result.trades.cost.iloc[0] == pytest.approx(7.5 * 1.001 * 1.0005)


def test_time_stop_and_loss_stop():
    s = candidate(history([210] * 6), "rsi", 100)
    assert s.stop.iloc[120:].is_monotonic_increasing
    assert s.action.iloc[-1] == "Saída · prazo"
    assert snapshot(history([210, 175]))["action"] == "Saída · stop"
