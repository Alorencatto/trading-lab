"""Testes do módulo de paper trading."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.paper import runner as runner_mod  # noqa: E402
from crypto_lab.paper.broker import (  # noqa: E402
    LocalSimulator,
    TestnetClient as BinanceTestnetClient,
    UnsafeEndpointError,
    assert_testnet_url,
    floor_to_step,
)
from crypto_lab.paper.runner import PaperTrader  # noqa: E402

SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"]


def make_data(n=260, trend=0.02, end="2026-01-10"):
    idx = pd.date_range(end=end, periods=n, freq="1D", tz="UTC")
    data = {}
    for k, s in enumerate(SYMBOLS):
        close = 100.0 * (1 + k) * np.exp(trend * np.arange(n))
        data[s] = pd.DataFrame(
            {"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1.0},
            index=idx,
        )
    return data


def prices_from(data):
    return {s: float(df["close"].iloc[-1]) for s, df in data.items()}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("teste tentou acessar a rede")
    monkeypatch.setattr(runner_mod, "fetch_live_prices", boom)
    monkeypatch.setattr(runner_mod, "refresh_data", boom)


def make_trader(tmp_path, **kw):
    return PaperTrader(mode="local", state_dir=tmp_path / "state", **kw)


def test_idempotent_same_candle(tmp_path):
    data = make_data()
    prices = prices_from(data)
    t = make_trader(tmp_path)
    r1 = t.run_cycle(data=data, prices=prices)
    n1 = t.store.order_count()
    cash1 = t.store.get_float("cash")
    pos1 = t.store.positions()
    assert not r1.already_processed
    assert n1 > 0  # tendência de alta -> Donchian comprado

    r2 = t.run_cycle(data=data, prices=prices)
    assert r2.already_processed
    assert t.store.order_count() == n1
    assert t.store.get_float("cash") == pytest.approx(cash1)
    assert t.store.positions() == pos1

    # Nova instância (novo processo) lendo o mesmo banco também não duplica.
    t.store.close()
    t2 = make_trader(tmp_path)
    r3 = t2.run_cycle(data=data, prices=prices)
    assert r3.already_processed
    assert t2.store.order_count() == n1


def test_new_candle_is_processed(tmp_path):
    data = make_data()
    t = make_trader(tmp_path)
    t.run_cycle(data=data, prices=prices_from(data))
    data2 = make_data(n=261, end="2026-01-11")
    r = t.run_cycle(data=data2, prices=prices_from(data2))
    assert not r.already_processed
    assert t.store.last_processed() == "2026-01-11 00:00:00"


def test_fee_slippage_and_reconciliation(tmp_path):
    data = make_data()
    prices = prices_from(data)
    t = make_trader(tmp_path)
    rep = t.run_cycle(data=data, prices=prices)
    orders = t.store.orders()
    assert orders and all(o["side"] == "BUY" for o in orders)

    cash = 10_000.0
    for o in sorted(orders, key=lambda o: o["id"]):
        assert o["fill_price"] == pytest.approx(o["ref_price"] * 1.0005)
        assert o["gross"] == pytest.approx(o["qty"] * o["fill_price"])
        assert o["fee"] == pytest.approx(o["gross"] * 0.001)
        cash -= o["gross"] + o["fee"]
        assert o["cash_after"] == pytest.approx(cash)
    assert t.store.get_float("cash") == pytest.approx(cash)

    pos = t.store.positions()
    for s in SYMBOLS:
        assert rep.targets[s] == pytest.approx(0.25)
        assert pos[s]["qty"] * prices[s] * 1.0005 * 1.001 == pytest.approx(2_500.0, rel=1e-9)
        assert pos[s]["cost_basis"] == pytest.approx(pos[s]["qty"] * prices[s] * 1.0005 * 1.001)
    equity = cash + sum(pos[s]["qty"] * prices[s] for s in SYMBOLS)
    assert rep.equity == pytest.approx(equity)
    # Custo de entrada ~0,15% do valor comprado.
    assert 10_000.0 - equity == pytest.approx(10_000.0 * (1 - 1 / (1.0005 * 1.001)), rel=1e-6)


def test_sell_fee_slippage():
    sim = LocalSimulator(0.001, 0.0005)
    f = sim.sell("BTC/USDT", 2.0, 100.0)
    assert f.fill_price == pytest.approx(99.95)
    assert f.cash_delta == pytest.approx(2 * 99.95 * 0.999)
    b = sim.buy("BTC/USDT", 2.0, 100.0)
    assert b.cash_delta == pytest.approx(-2 * 100.05 * 1.001)


def test_exit_sells_position(tmp_path):
    data = make_data()
    t = make_trader(tmp_path)
    t.run_cycle(data=data, prices=prices_from(data))
    # Queda forte no dia seguinte: fecha abaixo da mínima de 10 velas -> sai.
    data2 = {s: df.copy() for s, df in data.items()}
    nxt = data[SYMBOLS[0]].index[-1] + pd.Timedelta(days=1)
    for s in SYMBOLS:
        last = data2[s].iloc[-1]
        row = pd.DataFrame({"open": [last.close * 0.5], "high": [last.close * 0.5], "low": [last.close * 0.5],
                            "close": [last.close * 0.5], "volume": [1.0]}, index=[nxt])
        data2[s] = pd.concat([data2[s], row])
    prices2 = prices_from(data2)
    rep = t.run_cycle(data=data2, prices=prices2)
    assert all(v == 0 for v in rep.targets.values())
    assert rep.orders and all(o["side"] == "SELL" for o in rep.orders)
    for o in rep.orders:
        assert o["fill_price"] == pytest.approx(o["ref_price"] * 0.9995)
        assert o["fee"] == pytest.approx(o["qty"] * o["fill_price"] * 0.001)
    assert all(p["qty"] == 0 for p in t.store.positions().values())
    assert t.store.get_float("cash") == pytest.approx(rep.equity)


def test_kill_switch_blocks_new_buys(tmp_path):
    # Começa em caixa (tendência de baixa não gera sinal Donchian de compra? usar mean reversion sem sinal)
    data = make_data(trend=-0.004)
    t = make_trader(tmp_path, max_drawdown=0.25)
    rep = t.run_cycle(data=data, prices=prices_from(data))
    assert t.store.order_count() == 0

    # Simula perda: pico 10.000, patrimônio cai para 7.000 (> 25%).
    t.store.set("cash", 7_000.0)
    t.store.set("peak_equity", 10_000.0)
    t.store.commit()

    up = make_data(trend=0.02, end="2026-01-11", n=261)
    rep = t.run_cycle(data=up, prices=prices_from(up))
    assert any(v > 0 for v in rep.targets.values())
    assert rep.kill_switch
    assert rep.kill_triggered_now
    assert t.store.get("kill_switch") == "1"
    assert t.store.order_count() == 0
    assert rep.skipped
    assert t.store.get_float("cash") == pytest.approx(7_000.0)

    # Continua bloqueado em velas seguintes.
    up2 = make_data(trend=0.02, end="2026-01-12", n=262)
    rep2 = t.run_cycle(data=up2, prices=prices_from(up2))
    assert rep2.kill_switch
    assert t.store.order_count() == 0


def test_kill_switch_allows_sells(tmp_path):
    data = make_data()
    t = make_trader(tmp_path)
    t.run_cycle(data=data, prices=prices_from(data))
    n = t.store.order_count()
    t.store.set("kill_switch", "1")
    t.store.commit()
    data2 = {s: df.copy() for s, df in data.items()}
    nxt = data[SYMBOLS[0]].index[-1] + pd.Timedelta(days=1)
    for s in SYMBOLS:
        last = data2[s].iloc[-1]
        row = pd.DataFrame({"open": [last.close * 0.5], "high": [last.close * 0.5], "low": [last.close * 0.5],
                            "close": [last.close * 0.5], "volume": [1.0]}, index=[nxt])
        data2[s] = pd.concat([data2[s], row])
    rep = t.run_cycle(data=data2, prices=prices_from(data2))
    assert t.store.order_count() > n
    assert all(o["side"] == "SELL" for o in rep.orders)


def test_reset(tmp_path):
    data = make_data()
    t = make_trader(tmp_path)
    t.run_cycle(data=data, prices=prices_from(data))
    t.reset()
    assert t.store.order_count() == 0
    assert t.store.get_float("cash") == pytest.approx(10_000.0)
    assert t.store.last_processed() is None


@pytest.mark.parametrize("url", [
    "https://api.binance.com",
    "https://api.binance.com/",
    "https://data-api.binance.vision",
    "http://testnet.binance.vision",
    "https://testnet.binance.vision.evil.com",
    "https://api1.binance.com",
])
def test_testnet_guard_rejects_production(url):
    with pytest.raises(UnsafeEndpointError):
        assert_testnet_url(url)
    with pytest.raises(UnsafeEndpointError):
        BinanceTestnetClient("k", "s", base_url=url)


def test_testnet_guard_accepts_testnet():
    assert assert_testnet_url("https://testnet.binance.vision") == "https://testnet.binance.vision"
    c = BinanceTestnetClient("k", "s")
    assert c.base_url == "https://testnet.binance.vision"
    c.base_url = "https://api.binance.com"
    with pytest.raises(UnsafeEndpointError):
        c.ping()


def test_testnet_requires_keys():
    with pytest.raises(RuntimeError):
        BinanceTestnetClient("", "")


def test_floor_to_step():
    assert floor_to_step(0.123456789, 0.00001) == pytest.approx(0.12345)
    assert floor_to_step(1.9999, 0.001) == pytest.approx(1.999)


def test_momentum_and_mean_reversion_run(tmp_path):
    data = make_data()
    for strat in ("momentum_weekly_1d", "mean_reversion_1d"):
        t = PaperTrader(mode="local", strategy=strat, state_dir=tmp_path / strat)
        rep = t.run_cycle(data=data, prices=prices_from(data))
        assert sum(rep.targets.values()) <= 1 + 1e-9
        assert t.store.get_float("cash") >= 0
