import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.engine import run_backtest
from crypto_lab.research.reversal_v4 import BTC, UNIVERSE, features, portfolio, snapshot


def fixture():
    index = pd.date_range("2025-01-01", periods=127, tz="UTC")
    core = {}
    for s, price in zip(UNIVERSE, [210.0, 212.0, 209.0]):
        close = pd.Series(list(range(100, 220)) + [price] * 7, index=index)
        core[s] = pd.DataFrame(
            {
                "close": close,
                "open": close,
                "low": close - 1,
                "high": close + 1,
                "volume": 10.0,
            }
        )
    return core


def test_priority_single_asset_and_delay():
    core = fixture()
    inputs = features(core)
    eth = UNIVERSE[1]
    inputs[BTC].loc[inputs[BTC].index[121], "rank"] = 1
    w, events = portfolio(dict(reversed(list(inputs.items()))))
    assert events.asset.iloc[120] == eth
    assert w[eth].iloc[120:125].eq(0.5).all()
    assert events.action.iloc[125] == "Saída · prazo"
    assert w.sum(axis=1).le(0.5).all()
    bt = run_backtest(core, w, initial_capital=15)
    assert bt.trades.entry_time.iloc[0] == w.index[121]
    assert bt.trades.exit_time.iloc[0] == w.index[126]


@pytest.mark.parametrize("ratio", [0.49, 1.51])
def test_volume_filter_and_strength(ratio):
    d = fixture()
    t = d[BTC].index[120]
    d[UNIVERSE[1]].loc[t, "volume"] = 10 * ratio
    assert portfolio(features(d))[1].at[t, "asset"] == BTC
    d[BTC].loc[t, "volume"] = 10 * ratio
    assert portfolio(features(d))[0].loc[t].sum() == 0


def test_breadth_and_dates():
    core = fixture()
    for sym in UNIVERSE[1:]:
        core[sym].loc[core[sym].index[120], "close"] = 120
    assert portfolio(features(core))[0].iloc[120].sum() == 0
    core[UNIVERSE[1]] = core[UNIVERSE[1]].iloc[:-1]
    with pytest.raises(ValueError):
        features(core)


def test_prefix_and_exit():
    core = fixture()
    eth = UNIVERSE[1]
    core[eth].loc[core[eth].index[123], "close"] = 175
    full, events = portfolio(features(core))
    assert events.action.iloc[123] == "Saída · stop"
    small = {s: d.iloc[:123] for s, d in core.items()}
    pd.testing.assert_frame_equal(portfolio(features(small))[0], full.iloc[:123])
    assert snapshot(small)["asset"] == eth
