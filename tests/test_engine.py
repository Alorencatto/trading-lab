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
