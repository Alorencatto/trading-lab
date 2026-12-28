import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.research.reversal_v5 import (
    BTC,
    UNIVERSE,
    History,
    lot,
    monte_carlo,
    options,
    prepare,
    replay,
    size,
    stress_tests,
    walk_forward,
)

ETH = "ETH/USDT"


def fixture():
    dates = pd.date_range("2025-01-01", periods=6, tz="UTC")
    prices = {s: np.full(len(dates), 100.0) for s in UNIVERSE}
    risks = {
        s: [{"vol": 0.4, "es99": 0.05, "z": -1.0} for _ in dates] for s in UNIVERSE
    }
    events = {
        m: [
            {"action": a, "asset": asset}
            for a in [
                "Entrada",
                "Manter posição",
                "Saída · média",
                "Caixa",
                "Caixa",
                "Caixa",
            ]
        ]
        for m, asset in [("V3", BTC), ("V4 20d", ETH)]
    }
    return History(
        dates,
        prices,
        {s: p.copy() for s, p in prices.items()},
        risks,
        events,
        np.full(len(dates), 3),
    )


def test_rotation_consensus_and_risk():
    h = fixture()
    assert next(options(h, 0, "V5", 0.25))["asset"] == ETH
    h.breadth[0] = 2
    assert next(options(h, 0, "V5", 0.25))["asset"] == BTC
    h.events["V4 20d"][0]["asset"] = BTC
    plans = list(options(h, 0, "V5", 0.25))
    assert len(plans) == 1 and plans[0]["source"] == "Ambos"
    r = h.risks[BTC][0]
    assert size(r, 0.25) == 0.5
    assert size({**r, "z": 0}, 0.25) == 0.4
    assert size({**r, "vol": 1.0}, 0.25) == 0.25
    assert size({**r, "es99": 0.2}, 0.25) == pytest.approx(0.3)
    assert lot(15, 0.25, 100, BTC, 0.0005) == 0


def test_sizing_fallback_and_no_late_entry():
    h = fixture()
    h.risks[ETH][0]["vol"] = 1.0
    p = replay(h, "2025-01-02", "2025-01-06")
    assert len(p.skips) == 1 and p.trades.asset.tolist() == [BTC]
    assert replay(h, "2025-01-03", "2025-01-06").trades.empty
    assert replay(h, "2025-01-02", "2025-01-06", capital=7).trades.empty


def test_delayed_exit_costs_and_mark():
    h = fixture()
    h.opens[ETH][3] = 50.0
    h.opens[ETH][4] = 110.0
    p = replay(h, "2025-01-02", "2025-01-06")
    t = p.trades.iloc[0]
    assert t.entry == h.dates[1] and t.exit == h.dates[4]
    assert t.reason == "saída adiada" and t.gross == pytest.approx(0.75)
    assert t.net == pytest.approx(p.metrics["final"] - 15)
    assert t.net == pytest.approx(t.gross - t.fees - t.slippage)
    assert replay(h, "2025-01-02", "2025-01-04").metrics["open"] == 1


def test_shocks_and_bootstrap():
    assert stress_tests(15, {BTC: 0.5})["Queda de 20%"] == pytest.approx(-1.5)
    assert stress_tests(15, {ETH: 0.5})[
        "BTC −10%, ETH −20%, BNB −25%"
    ] == pytest.approx(-1.5)
    with pytest.raises(ValueError):
        stress_tests(15, {BTC: 0.7, ETH: 0.5})
    flat = monte_carlo(pd.Series([15.0] * 80), paths=20)
    assert flat["loss_pct"] == flat["dd05_pct"] == 0
    equity = pd.Series([15.0, 14.0, 15.0] * 80)
    assert monte_carlo(equity, paths=50) == monte_carlo(equity, paths=50)


def test_no_lookahead_in_calibration_or_signals():
    dates = pd.date_range("2021-01-01", "2023-06-01", tz="UTC")
    rng = np.random.default_rng(34)
    data = {}
    for s in UNIVERSE:
        c = pd.Series(
            100 * np.exp(rng.normal(0.001, 0.025, len(dates)).cumsum()), index=dates
        )
        data[s] = pd.DataFrame(
            {"open": c, "close": c, "high": c * 1.01, "low": c * 0.99, "volume": 1.0}
        )
    h = prepare(data)
    prefix = prepare({s: d.iloc[:-90] for s, d in data.items()})
    assert walk_forward(h) == walk_forward(prefix)
    assert walk_forward(h)[1][0]["train_end"] == "2022-12-31"
    pd.testing.assert_frame_equal(
        replay(h, "2022-01-01", "2023-02-01").daily,
        replay(prefix, "2022-01-01", "2023-02-01").daily,
    )
