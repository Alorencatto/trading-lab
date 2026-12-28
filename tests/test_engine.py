"""Testes do motor de backtest."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.engine import max_drawdown, run_backtest  # noqa: E402
from crypto_lab.strategies import donchian_signal, rsi_wilder  # noqa: E402


def make_prices(opens, closes=None, symbol="BTC/USDT", freq="1D"):
    idx = pd.date_range("2024-01-01", periods=len(opens), freq=freq, tz="UTC")
    opens = np.asarray(opens, dtype=float)
    closes = opens.copy() if closes is None else np.asarray(closes, dtype=float)
    df = pd.DataFrame(
        {
            "open": opens,
            "high": np.maximum(opens, closes) * 1.001,
            "low": np.minimum(opens, closes) * 0.999,
            "close": closes,
            "volume": 1.0,
        },
        index=idx,
    )
    return {symbol: df}


def test_no_lookahead_signal_fills_next_open():
    # Sinal no fechamento da vela 1 -> compra na abertura da vela 2.
    opens = [100, 110, 120, 130, 140]
    closes = [105, 115, 125, 135, 145]
    prices = make_prices(opens, closes)
    idx = prices["BTC/USDT"].index
    targets = pd.DataFrame({"BTC/USDT": [0, 1, 1, 0, 0]}, index=idx, dtype=float)

    res = run_backtest(prices, targets, fee=0.0, slippage=0.0, initial_capital=1000.0)

    # Vela 0 e 1: ainda em caixa (o sinal da vela 1 só vale na abertura da vela 2).
    assert res.equity.iloc[0] == pytest.approx(1000.0)
    assert res.equity.iloc[1] == pytest.approx(1000.0)
    # Compra na abertura da vela 2 a 120: 1000/120 unidades; fecha em 125.
    qty = 1000.0 / 120.0
    assert res.equity.iloc[2] == pytest.approx(qty * 125.0)
    # Sinal de saída no fechamento da vela 3 -> vende na abertura da vela 4 a 140.
    assert res.equity.iloc[3] == pytest.approx(qty * 135.0)
    assert res.equity.iloc[4] == pytest.approx(qty * 140.0)
    assert len(res.trades) == 1
    assert res.trades.iloc[0]["entry_time"] == idx[2]
    assert res.trades.iloc[0]["entry_price"] == pytest.approx(120.0)
    assert res.trades.iloc[0]["exit_time"] == idx[4]
    assert res.trades.iloc[0]["exit_price"] == pytest.approx(140.0)


def test_signal_on_same_bar_does_not_capture_same_bar_move():
    # Um salto de preço dentro da própria vela do sinal não pode ser capturado.
    opens = [100, 100, 200, 200]
    closes = [100, 200, 200, 200]
    prices = make_prices(opens, closes)
    idx = prices["BTC/USDT"].index
    # Sinal aparece no fechamento da vela 1, depois do salto 100 -> 200.
    targets = pd.DataFrame({"BTC/USDT": [0, 1, 1, 1]}, index=idx, dtype=float)
    res = run_backtest(prices, targets, fee=0.0, slippage=0.0, initial_capital=1000.0)
    # Entra na abertura da vela 2 a 200, então não ganha nada com o salto.
    assert res.equity.iloc[-1] == pytest.approx(1000.0)


def test_fees_and_slippage_deducted():
    opens = [100, 100, 100, 100]
    prices = make_prices(opens)
    idx = prices["BTC/USDT"].index
    targets = pd.DataFrame({"BTC/USDT": [1, 1, 0, 0]}, index=idx, dtype=float)
    fee, slip = 0.001, 0.0005
    res = run_backtest(prices, targets, fee=fee, slippage=slip, initial_capital=1000.0)
    # Compra na abertura da vela 1, vende na abertura da vela 3; preço constante => só custos.
    expected = 1000.0 * ((1 - slip) * (1 - fee)) / ((1 + slip) * (1 + fee))
    assert res.equity.iloc[-1] == pytest.approx(expected)
    assert res.equity.iloc[-1] < 1000.0
    # Custo de ida e volta ~0,30%.
    assert (1 - res.equity.iloc[-1] / 1000.0) == pytest.approx(0.003, abs=2e-5)


def test_buy_and_hold_pays_entry_cost():
    opens = [100, 100, 100]
    prices = make_prices(opens)
    idx = prices["BTC/USDT"].index
    targets = pd.DataFrame({"BTC/USDT": [1, 1, 1]}, index=idx, dtype=float)
    res = run_backtest(prices, targets, fee=0.001, slippage=0.0005, initial_capital=1000.0,
                       seed_weights={"BTC/USDT": 1.0})
    assert res.equity.iloc[0] == pytest.approx(1000.0 / (1.0005 * 1.001))


def test_drawdown_and_metrics():
    eq = pd.Series([100.0, 120.0, 90.0, 150.0, 75.0])
    # pico 120 -> 90 = -25%; pico 150 -> 75 = -50%
    assert max_drawdown(eq) == pytest.approx(-0.5)

    opens = [100, 100, 120, 120, 90, 90]
    closes = [100, 120, 120, 90, 90, 90]
    prices = make_prices(opens, closes)
    idx = prices["BTC/USDT"].index
    targets = pd.DataFrame({"BTC/USDT": [1, 1, 1, 1, 1, 1]}, index=idx, dtype=float)
    res = run_backtest(prices, targets, fee=0.0, slippage=0.0, initial_capital=1000.0,
                       seed_weights={"BTC/USDT": 1.0})
    # equity: compra a 100 na vela 0 -> 1000, 1200, 1200, 900, 900, 900
    assert list(np.round(res.equity.values, 6)) == [1000, 1200, 1200, 900, 900, 900]
    assert res.metrics["max_drawdown_pct"] == pytest.approx(-25.0)
    assert res.metrics["total_return_pct"] == pytest.approx(-10.0)
    assert res.metrics["exposure_pct"] == pytest.approx(100.0)


def test_portfolio_rotation_respects_weights_and_cash():
    idx = pd.date_range("2024-01-01", periods=4, freq="1D", tz="UTC")
    def df(p):
        return pd.DataFrame({"open": p, "high": p, "low": p, "close": p, "volume": 1.0}, index=idx, dtype=float)
    prices = {"BTC/USDT": df([100, 100, 100, 100]), "ETH/USDT": df([10, 10, 10, 10])}
    targets = pd.DataFrame({"BTC/USDT": [0.5, 0.0, 0.0, 0.0], "ETH/USDT": [0.5, 0.5, 0.5, 0.5]}, index=idx)
    res = run_backtest(prices, targets, fee=0.0, slippage=0.0, initial_capital=1000.0)
    # Preços constantes: patrimônio constante; após rotação, BTC sai e ETH fica com 50%.
    assert res.equity.iloc[-1] == pytest.approx(1000.0)
    assert res.weights.iloc[1]["BTC/USDT"] == pytest.approx(0.5)
    assert res.weights.iloc[-1]["BTC/USDT"] == pytest.approx(0.0)
    assert res.weights.iloc[-1]["ETH/USDT"] == pytest.approx(0.5)
    assert res.metrics["exposure_pct"] == pytest.approx((0 + 100 + 50 + 50) / 4)


def test_indicators_use_only_past_bars():
    # Donchian: canal usa as 20 velas anteriores, nunca a atual.
    n = 40
    close = np.linspace(100, 140, n)
    idx = pd.date_range("2024-01-01", periods=n, freq="1D", tz="UTC")
    df = pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1.0}, index=idx)
    sig = donchian_signal(df)
    assert sig.iloc[:20].sum() == 0  # sem histórico suficiente
    assert sig.iloc[20] == 1  # rompimento da máxima das 20 anteriores
    r = rsi_wilder(df["close"])
    assert r.iloc[:14].isna().all()
    assert (r.dropna() <= 100).all()


def test_liquidate_at_end_records_closed_trade():
    opens = [100, 100, 110, 120]
    closes = [100, 105, 115, 130]
    prices = make_prices(opens, closes)
    idx = prices["BTC/USDT"].index
    targets = pd.DataFrame({"BTC/USDT": [1, 1, 1, 1]}, index=idx, dtype=float)

    res = run_backtest(
        prices, targets, fee=0.001, slippage=0.0005, initial_capital=1000.0, liquidate_at_end=True
    )
    assert len(res.trades) == 1
    tr = res.trades.iloc[0]
    assert tr["status"] == "liquidated_at_end"
    assert tr["entry_time"] == idx[1]
    assert tr["exit_time"] == idx[3]
    assert tr["exit_price"] == pytest.approx(130.0)
    assert res.metrics["trades"] == 1
    assert res.metrics["win_rate_pct"] == pytest.approx(100.0)
    assert res.metrics["exposure_pct"] < 100.0  # última vela zerada após liquidação


def test_1h_timeframe_supported():
    from crypto_lab.engine import PERIODS_PER_YEAR

    assert "1h" in PERIODS_PER_YEAR
    assert PERIODS_PER_YEAR["1h"] == pytest.approx(365.0 * 24)
    opens = [100 + i for i in range(48)]
    prices = make_prices(opens, freq="1h")
    idx = prices["BTC/USDT"].index
    targets = pd.DataFrame({"BTC/USDT": [1.0] * 48}, index=idx)
    res = run_backtest(prices, targets, timeframe="1h", fee=0.0, slippage=0.0)
    assert res.metrics["total_return_pct"] > 0
    assert "sortino" in res.metrics
    assert "calmar" in res.metrics


def test_extended_metrics_and_regimes():
    n = 120
    # 60 barras em alta, 30 em baixa, 30 em alta
    closes = np.concatenate([
        np.linspace(100, 160, 60),
        np.linspace(158, 110, 30),
        np.linspace(112, 170, 30),
    ])
    prices = make_prices(closes, closes)
    idx = prices["BTC/USDT"].index
    sig = np.zeros(n)
    sig[10:55] = 1.0
    sig[65:80] = 1.0
    sig[95:115] = 1.0
    targets = pd.DataFrame({"BTC/USDT": sig}, index=idx)
    res = run_backtest(prices, targets, fee=0.001, slippage=0.0005, initial_capital=10_000.0)
    m = res.metrics
    for key in (
        "sortino", "calmar", "max_drawdown_duration_bars", "max_drawdown_duration_days",
        "turnover", "annual_turnover", "payoff", "expectancy_usdt", "expectancy_pct", "regime_metrics",
    ):
        assert key in m
    assert m["max_drawdown_duration_bars"] > 0
    assert m["turnover"] > 0
    assert set(m["regime_metrics"].keys()) == {"bull", "sideways", "bear"}


def test_atr_stop_starts_high_water_mark_on_entry_bar():
    from crypto_lab.research.dsl import validate_spec
    from crypto_lab.research.signals import asset_position

    # Vela de sinal tem pavio extremo (high=200, close=110); a entrada só ocorre na abertura seguinte.
    # O stop ATR não pode disparar na própria vela de sinal usando a máxima de 200.
    n = 30
    idx = pd.date_range("2024-01-01", periods=n, freq="1D", tz="UTC")
    opens = np.full(n, 100.0)
    highs = np.full(n, 102.0)
    lows = np.full(n, 98.0)
    closes = np.full(n, 100.0)
    # Na vela 22, rompimento Donchian 20 com pavio gigante (high=200, close=105)
    highs[22] = 200.0
    closes[22] = 105.0
    # Na vela 23 (entrada), abre a 105 e fecha a 106 (sem cair abaixo do stop relativo a high=107)
    opens[23] = 105.0
    highs[23] = 107.0
    lows[23] = 104.0
    closes[23] = 106.0
    df = pd.DataFrame({"open": opens, "high": highs, "low": lows, "close": closes, "volume": 1.0}, index=idx)
    spec = validate_spec({
        "name": "test_atr_entry_bar",
        "hypothesis": "stop atr inicia na vela de entrada",
        "signal_type": "donchian",
        "params": {"entry_window": 20, "exit_window": 10},
        "atr_stop_mult": 1.5,
        "atr_window": 5,
    })
    pos = asset_position(df, spec)
    assert pos.iloc[22] == 1.0
    assert pos.iloc[23] == 1.0
