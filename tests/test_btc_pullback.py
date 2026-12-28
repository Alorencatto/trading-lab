from types import SimpleNamespace

import pandas as pd
import pytest

from crypto_lab.btc_pullback import Account, Position, SETUP_1H, STEP, known_at_close, require_coverage, simulate

START = pd.Timestamp("2025-01-01", tz="UTC")


def test_hourly_filter_changes_only_as_hour_closes():
    hourly = pd.Series([False, True], index=pd.date_range(START, periods=2, freq="h"))
    fast = pd.date_range(START, periods=9, freq=STEP)

    known = known_at_close(hourly, pd.Timedelta(hours=1), fast)

    assert known.tolist() == [False] * 7 + [True, True]


def test_enters_at_next_open_and_stop_wins_ambiguous_bar():
    bars = pd.DataFrame(
        {
            "open": [100, 105],
            "high": [101, 110],
            "low": [99, 98],
            "close": [100, 106],
            "stop_distance": [1, 1],
            "signal": [True, False],
        },
        index=pd.date_range(START, periods=2, freq=STEP),
    )

    metrics, trades, curve = simulate(bars, 10_000)

    trade = trades.iloc[0]
    assert trade.entry_at == (START + STEP).isoformat()
    assert trade.entry == pytest.approx(105 * 1.0002)
    assert trade.exit_reason == "stop"
    assert trade.exit_reference == pytest.approx(trade.entry - 1)
    assert trade.position_usdt == pytest.approx(50 / (1 / trade.entry + 0.0024))
    assert trade.pnl_usdt < 0
    assert metrics["trades"] == 1
    assert curve.index.tolist() == list(pd.date_range(START, periods=3, freq=STEP))


def test_position_times_out_on_close_of_32nd_bar_and_gap_stop_uses_open():
    position = Position.at_open(START, 100, 1, 1000)
    bar = SimpleNamespace(Index=START + 30 * STEP, open=100, high=100.5, low=99.5, close=100)
    assert position.exit_on(bar) is None

    bar.Index += STEP
    assert position.exit_on(bar) == ("tempo", 100, START + 32 * STEP)

    bar.open, bar.low = 98, 97
    assert position.exit_on(bar) == ("stop", 98, bar.Index)


def test_daily_loss_latches_and_entry_cap_resets_at_utc_midnight():
    account = Account(1000)
    for n in range(2):
        timestamp = START + n * STEP
        account.pending_distance = 1
        bar = SimpleNamespace(Index=timestamp, open=100, high=101, low=96, close=97)
        account.process(bar)
    account.position = Position.at_open(START + 2 * STEP, 100, 1, account.capital)
    gap = SimpleNamespace(Index=START + 3 * STEP, open=97, high=101, low=96, close=97)
    account.process(gap)
    assert account.realized_r <= -3
    assert not account.can_enter(START + 10 * STEP)
    assert account.can_enter(START + pd.Timedelta(days=1))
    assert account.realized_r == 0
    account.entries = 4
    assert not account.can_enter(START + pd.Timedelta(days=1) + STEP)


def test_live_restart_recovers_pending_entry_and_emits_exit_once(tmp_path, monkeypatch, capsys):
    from scripts import btc_pullback_15m as app

    cutoff = (pd.Timestamp.now(tz="UTC") - app.PUBLICATION_DELAY).floor(STEP)
    entry_bar = cutoff - 3 * STEP
    path = tmp_path / "state.json"
    state = Account(100, pending_distance=1)
    app.save_state(path, state, (entry_bar - STEP).isoformat(), [])

    def synthetic_market(start, end):
        index = pd.date_range(start, end - STEP, freq=STEP)
        return pd.DataFrame(
            {
                "open": 100, "high": 101, "low": 98, "close": 100,
                "signal": False, "stop_distance": 1,
            },
            index=index,
        )

    monkeypatch.setattr(app, "market_bars", synthetic_market)
    args = SimpleNamespace(state=path, capital=100, min_notional=5)

    app.live_cycle(args, telegram=None)
    assert "SAÍDA POR STOP" in capsys.readouterr().out
    app.live_cycle(args, telegram=None)
    assert capsys.readouterr().out == ""


def test_entry_is_rejected_when_stop_notional_is_below_minimum():
    candidate = Position.at_open(START, 100, 1.25, 15)
    assert candidate.quantity * candidate.entry >= 5
    assert not candidate.meets_minimum(5)

    account = Account(15, pending_distance=1.25)
    bar = SimpleNamespace(Index=START, open=100, high=101, low=99, close=100)
    assert account.process(bar) is None
    assert account.position is None
    assert account.entries == 0
    assert account.skipped_minimum == 1


def test_hourly_setup_times_out_after_24_hours():
    position = Position.at_open(START, 100, 1, 1000)
    bar = SimpleNamespace(Index=START + 22 * SETUP_1H.step, open=100, high=100.5, low=99.5, close=100)
    assert position.exit_on(bar, SETUP_1H) is None
    bar.Index += SETUP_1H.step
    assert position.exit_on(bar, SETUP_1H) == ("tempo", 100, START + pd.Timedelta(days=1))


def test_confirmed_halt_allows_only_documented_missing_bar():
    step = SETUP_1H.step
    halt = START + step
    bars = pd.DataFrame(100.0, index=[START, START + 2 * step], columns=["open", "high", "low", "close"])
    assert require_coverage(bars, START, START + 3 * step, step, known_halt=halt).equals(bars)
    with pytest.raises(ValueError, match="Cobertura irregular"):
        require_coverage(bars, START, START + 3 * step, step)


def test_live_buy_shows_maximum_price_relative_to_signal_close(tmp_path, monkeypatch, capsys):
    from scripts import btc_pullback_15m as app

    def synthetic_market(start, end):
        return pd.DataFrame(
            {"open": 100, "high": 101, "low": 99, "close": 100, "signal": True, "stop_distance": 1},
            index=[start],
        )

    monkeypatch.setattr(app, "market_bars", synthetic_market)
    app.live_cycle(SimpleNamespace(state=tmp_path / "state.json", capital=15, min_notional=5), telegram=None)
    output = capsys.readouterr().out
    assert "mais de 0,15%" in output
    assert "acima de 100.15 USDT" in output
