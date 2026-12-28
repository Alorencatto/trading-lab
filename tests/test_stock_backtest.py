import numpy as np
import pandas as pd
import pytest

from bot.research import backtest


def frame(index, close):
    close = np.asarray(close, dtype=float)
    return pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99,
                         "close": close, "volume": 100000.0}, index=index)


def instrument(daily, intraday=None, **kwargs):
    item = {"1d": daily, "15m": intraday, "funding": pd.Series(dtype=float),
            "step": 0.001, "min_qty": 0.001, "max_qty": 1000,
            "min_notional": 1.0, "spread_bps": 10}
    item.update(kwargs)
    return item


def test_next_open_fills_and_cost_scenarios():
    idx = pd.date_range("2025-01-01", periods=4, freq="1D", tz="UTC")
    market, _ = backtest._prepare({"X": instrument(frame(idx, [100, 110, 90, 90]))}, "1d")
    # Enter at 110, not at the signal candle's close of 100; exit at 90.
    signals = np.array([[1], [0], [0], [0]], dtype=float)
    base = backtest._simulate(market, signals, 0, 4, 10000)
    doubled = backtest._simulate(market, signals, 0, 4, 10000, multiplier=2)
    stressed = backtest._simulate(market, signals, 0, 4, 10000, stress_bps=50)
    assert base["returns"][0] == 0
    assert base["end_value"] < 8300
    assert base["end_value"] > doubled["end_value"]
    assert base["end_value"] > stressed["end_value"]
    assert len(base["pnl"]) == 1
    assert base["durations"] == [24.0]


def test_previous_volume_and_quantity_filters_limit_fills():
    idx = pd.date_range("2025-01-01", periods=3, freq="1D", tz="UTC")
    candles = frame(idx, [100, 100, 100])
    candles.iloc[0, candles.columns.get_loc("volume")] = 200
    # With previous volume 200 and max order quantity 1, at most 1 unit enters.
    market, _ = backtest._prepare({"X": instrument(candles, step=1, min_qty=1, max_qty=1)}, "1d")
    signals = np.ones((3, 1))
    sim = backtest._simulate(market, signals, 0, 3, 10000)
    assert sim["cost"] < 1.0
    assert len(sim["pnl"]) == 1
    market, _ = backtest._prepare({"X": instrument(candles, step=1, min_qty=3)}, "1d")
    sim = backtest._simulate(market, signals, 0, 3, 10000)
    assert sim["end_value"] == 10000
    assert sim["pnl"] == []


def test_gaps_prevent_execution_at_next_observed_candle():
    idx = pd.date_range("2025-01-01", periods=4, freq="1D", tz="UTC")
    candles = frame(idx.delete(1), [100, 100, 100])
    market, warnings = backtest._prepare({"X": instrument(candles)}, "1d")
    assert any("intervalos sem candle" in message for message in warnings)
    signals = np.array([[1], [np.nan], [0], [0]], dtype=float)
    sim = backtest._simulate(market, signals, 0, 4, 10000)
    assert sim["pnl"] == []
    assert sim["end_value"] == 10000


def test_vwap_is_new_york_session_and_spread_locked():
    idx = pd.date_range("2025-03-10 13:00", periods=32, freq="15min", tz="UTC")  # DST: 09:00 NY
    prices = 100 - np.arange(len(idx)) * 0.2
    candles = frame(idx, prices)
    market, _ = backtest._prepare({"X": instrument(None, candles)}, "15m")
    signal = backtest._signals(market, "vwap", {"band_bps": 10, "max_spread_bps": 20})[:, 0]
    assert (signal[:2] == 0).all()  # before 09:30 local
    assert signal[3:27].max() == 1
    assert (signal[27:] == 0).all()  # at/after 15:45, exit at 16:00
    locked, _ = backtest._prepare({"X": instrument(None, candles, spread_bps=21)}, "15m")
    assert not backtest._signals(locked, "vwap", {"band_bps": 10, "max_spread_bps": 20}).any()


def test_walk_forward_outputs_nonoverlapping_folds_and_unknown_short_history():
    daily_idx = pd.date_range("2025-01-01", periods=120, freq="1D", tz="UTC")
    intra_idx = pd.date_range("2025-01-01", periods=120 * 96, freq="15min", tz="UTC")
    daily = frame(daily_idx, 100 * np.exp(np.linspace(0, 0.3, len(daily_idx))))
    intra = frame(intra_idx, 100 * np.exp(np.linspace(0, 0.3, len(intra_idx))))
    results = backtest.run({"X": instrument(daily, intra),
                            "Y": instrument(daily * [1.05, 1.05, 1.05, 1.05, 1],
                                            intra * [1.05, 1.05, 1.05, 1.05, 1])}, 10000)
    assert len(results) == 4
    for result in results:
        assert len(result["folds"]) == 3
        assert all(pd.Timestamp(fold["is_end"]) < pd.Timestamp(fold["oos_start"]) for fold in result["folds"])
        assert all(pd.Timestamp(a["oos_end"]) < pd.Timestamp(b["oos_start"])
                   for a, b in zip(result["folds"], result["folds"][1:]))
        assert result["oos"]["return_pct"] is not None
        assert result["oos"]["drawdown_pct"] >= 0
        assert result["oos"]["trades"] >= 0
    small = backtest.run({"X": instrument(daily.iloc[:20])}, 10000)
    assert all(r["oos"]["return_pct"] is None for r in small)
    assert all(r["gaps"] for r in small)
    one_symbol = backtest.run({"X": instrument(daily)}, 10000)
    assert one_symbol[-1]["oos"]["return_pct"] is None
    assert any("pelo menos dois ativos" in gap for gap in one_symbol[-1]["gaps"])
    with pytest.raises(ValueError):
        backtest.run({}, 0)


def test_gap_stress_applies_at_session_boundaries_only():
    def simulated(start, stress):
        idx = pd.date_range(start, periods=4, freq="15min", tz="UTC")
        market, _ = backtest._prepare({"X": instrument(None, frame(idx, [100] * 4))}, "15m")
        return backtest._simulate(market, np.array([[1], [0], [0], [0]], dtype=float),
                                  0, 4, 10000, stress_bps=stress)
    at_open = simulated("2025-03-10 13:15", 50)  # entry at 09:30 NY
    at_open_baseline = simulated("2025-03-10 13:15", 0)
    later = simulated("2025-03-10 13:45", 50)  # entry at 10:00 NY
    later_baseline = simulated("2025-03-10 13:45", 0)
    assert at_open["end_value"] < at_open_baseline["end_value"]
    assert later["end_value"] == later_baseline["end_value"]
