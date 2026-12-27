"""Testnet com ledger próprio: a estratégia só mexe no capital e nas posições das próprias ordens."""
from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.paper import runner as runner_mod  # noqa: E402
from crypto_lab.paper.audit import audit_db  # noqa: E402
from crypto_lab.paper.runner import PaperTrader  # noqa: E402

SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"]
FEE = 0.001


def make_data(n=260, trend=0.02, end="2026-01-10"):
    idx = pd.date_range(end=end, periods=n, freq="1D", tz="UTC")
    data = {}
    for k, s in enumerate(SYMBOLS):
        close = 100.0 * (1 + k) * np.exp(trend * np.arange(n))
        data[s] = pd.DataFrame(
            {"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1.0}, index=idx
        )
    return data


def prices_from(data):
    return {s: float(df["close"].iloc[-1]) for s, df in data.items()}


def crash_next_day(data):
    out = {s: df.copy() for s, df in data.items()}
    nxt = data[SYMBOLS[0]].index[-1] + pd.Timedelta(days=1)
    for s in SYMBOLS:
        last = out[s].iloc[-1]
        px = last.close * 0.5
        row = pd.DataFrame({"open": [px], "high": [px], "low": [px], "close": [px], "volume": [1.0]}, index=[nxt])
        out[s] = pd.concat([out[s], row])
    return out


class FakeTestnet:
    """Conta Testnet simulada: saldos pré-existentes (airdrop), filtros e execução a mercado."""

    def __init__(self, balances, prices, fee_in_base=False):
        self.bal = dict(balances)
        self.px = dict(prices)
        self.fee_in_base = fee_in_base
        self.orders = []

    def balances(self):
        return {k: v for k, v in self.bal.items() if v > 0}

    def prices(self, symbols):
        return {s: self.px[s] for s in symbols}

    def adjust_qty(self, symbol, qty, price):
        q = float(Decimal(str(qty)).quantize(Decimal("0.00001"), rounding="ROUND_DOWN"))
        if q <= 0 or q * price < 5.0:
            return 0.0, "abaixo de MIN_NOTIONAL"
        return q, None

    def market_order(self, symbol, side, qty, client_order_id=None):
        base = symbol.split("/")[0]
        px = self.px[symbol]
        quote = qty * px
        commission = quote * FEE
        if side == "BUY":
            if self.fee_in_base:
                fee, asset = qty * FEE, base
                self.bal["USDT"] -= quote
                self.bal[base] = self.bal.get(base, 0.0) + qty - fee
            else:
                fee, asset = commission, "USDT"
                self.bal["USDT"] -= quote + fee
                self.bal[base] = self.bal.get(base, 0.0) + qty
            assert self.bal["USDT"] >= -1e-6, "saldo USDT insuficiente"
        else:
            assert self.bal.get(base, 0.0) >= qty - 1e-9, "saldo do ativo insuficiente"
            fee, asset = commission, "USDT"
            self.bal[base] -= qty
            self.bal["USDT"] += quote - fee
        self.orders.append((symbol, side, qty))
        return {
            "orderId": len(self.orders), "status": "FILLED", "executedQty": str(qty),
            "cummulativeQuoteQty": str(quote),
            "fills": [{"price": str(px), "qty": str(qty), "commission": str(fee), "commissionAsset": asset}],
        }


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("teste tentou acessar a rede")
    monkeypatch.setattr(runner_mod, "fetch_live_prices", boom)
    monkeypatch.setattr(runner_mod, "refresh_data", boom)


AIRDROP = {"USDT": 60_000.0, "BTC": 5.0, "ETH": 20.0, "DOGE": 1000.0}


def make_trader(tmp_path, fake, **kw):
    return PaperTrader(mode="testnet", testnet=fake, state_dir=tmp_path / "state", **kw)


def test_ledger_ignores_preexisting_airdrop(tmp_path):
    data = make_data()
    prices = prices_from(data)
    fake = FakeTestnet(AIRDROP, prices)
    t = make_trader(tmp_path, fake)
    rep = t.run_cycle(data=data, prices=prices)

    # Patrimônio e retorno medem só o capital da estratégia, não os 60 mil + airdrop.
    assert rep.equity == pytest.approx(10_000.0, rel=0.01)
    assert rep.initial_capital == 10_000.0
    assert rep.drawdown > -0.01 and not rep.kill_switch
    pos = t.store.positions()
    for s in SYMBOLS:
        base = s.split("/")[0]
        bought = fake.bal[base] - AIRDROP.get(base, 0.0)
        assert pos[s]["qty"] == pytest.approx(bought, rel=1e-9)  # ledger = só o que a estratégia comprou
        assert rep.positions[s]["qty"] == pytest.approx(bought, rel=1e-9)
    # O caixa do ledger é o capital menos o que a estratégia gastou (o USDT da conta é outro assunto).
    spent = sum(o["gross"] + o["fee"] for o in t.store.orders())
    assert t.store.get_float("cash") == pytest.approx(10_000.0 - spent, rel=1e-9)
    assert fake.bal["USDT"] == pytest.approx(AIRDROP["USDT"] - spent, rel=1e-9)
    assert any(e["kind"] == "testnet_scope" and "DOGE" in e["message"] for e in t.store.events(10))


def test_sell_only_touches_strategy_quantity(tmp_path):
    data = make_data()
    prices = prices_from(data)
    fake = FakeTestnet(AIRDROP, prices)
    t = make_trader(tmp_path, fake)
    t.run_cycle(data=data, prices=prices)

    data2 = crash_next_day(data)
    fake.px = prices_from(data2)
    rep = t.run_cycle(data=data2, prices=prices_from(data2))
    assert rep.orders and all(o["side"] == "SELL" for o in rep.orders)
    # Os saldos pré-existentes da conta continuam intactos.
    assert fake.bal["BTC"] == pytest.approx(5.0, rel=1e-9)
    assert fake.bal["ETH"] == pytest.approx(20.0, rel=1e-9)
    assert fake.bal["DOGE"] == 1000.0
    assert all(p["qty"] == 0 for p in t.store.positions().values())
    assert t.store.get_float("cash") == pytest.approx(rep.equity)


def test_fee_paid_in_base_asset_keeps_ledger_in_sync(tmp_path):
    data = make_data()
    prices = prices_from(data)
    fake = FakeTestnet(AIRDROP, prices, fee_in_base=True)
    t = make_trader(tmp_path, fake)
    rep = t.run_cycle(data=data, prices=prices)
    assert rep.orders
    pos = t.store.positions()
    for s in SYMBOLS:
        base = s.split("/")[0]
        assert pos[s]["qty"] == pytest.approx(fake.bal[base] - AIRDROP.get(base, 0.0), rel=1e-9)
    ex = t.exchange_reconciliation()
    assert ex["warnings"] == []
    assert ex["foreign_assets"]["BTC"] == pytest.approx(5.0)
    assert ex["foreign_assets"]["DOGE"] == 1000.0


def test_status_reports_exchange_scope(tmp_path):
    data = make_data()
    prices = prices_from(data)
    fake = FakeTestnet(AIRDROP, prices)
    t = make_trader(tmp_path, fake)
    t.run_cycle(data=data, prices=prices)
    s = t.status(prices=prices)
    assert s["equity"] == pytest.approx(10_000.0, rel=0.01)
    assert s["exchange"]["warnings"] == []
    assert "DOGE" in s["exchange"]["foreign_assets"]


def test_requires_enough_free_usdt(tmp_path):
    data = make_data()
    prices = prices_from(data)
    fake = FakeTestnet({"USDT": 100.0}, prices)
    t = make_trader(tmp_path, fake)
    with pytest.raises(RuntimeError, match="USDT livres"):
        t.run_cycle(data=data, prices=prices)


def test_buy_capped_by_exchange_free_usdt(tmp_path):
    data = make_data()
    prices = prices_from(data)
    fake = FakeTestnet({"USDT": 10_000.0}, prices)
    t = make_trader(tmp_path, fake)
    t.run_cycle(data=data, prices=prices)
    # Alguém gasta o USDT da conta fora da estratégia: a próxima compra nunca excede o saldo real.
    assert fake.bal["USDT"] >= -1e-6


def test_migrates_legacy_testnet_db_without_orders(tmp_path):
    data = make_data(trend=-0.004)  # sem sinal: sem ordens
    prices = prices_from(data)
    fake = FakeTestnet(AIRDROP, prices)
    t = make_trader(tmp_path, fake)
    t.run_cycle(data=data, prices=prices)
    # Simula o estado deixado pela contabilidade antiga: pico e kill switch contaminados pelo saldo total.
    st = t.store
    st.conn.execute("DELETE FROM meta WHERE key = 'ledger_version'")
    st.set("peak_equity", 62_000.0)
    st.set("kill_switch", "1")
    st.commit()
    t.store.close()

    t2 = make_trader(tmp_path, fake)
    s = t2.status(prices=prices)
    assert s["peak_equity"] == pytest.approx(10_000.0)
    assert s["drawdown_pct"] == pytest.approx(0.0)
    assert not s["kill_switch"]
    assert t2.store.get("ledger_version") == "2"
    assert any(e["kind"] == "migration" for e in t2.store.events(10))


def test_legacy_db_with_orders_requires_reset(tmp_path):
    data = make_data()
    prices = prices_from(data)
    fake = FakeTestnet(AIRDROP, prices)
    t = make_trader(tmp_path, fake)
    t.run_cycle(data=data, prices=prices)
    t.store.conn.execute("DELETE FROM meta WHERE key = 'ledger_version'")
    t.store.commit()
    t.store.close()
    t2 = make_trader(tmp_path, fake)
    with pytest.raises(RuntimeError, match="--reset"):
        t2.ensure_initialized()


def test_auditor_reconciles_testnet_ledger(tmp_path):
    data = make_data()
    prices = prices_from(data)
    fake = FakeTestnet(AIRDROP, prices)
    t = make_trader(tmp_path, fake)
    t.run_cycle(data=data, prices=prices)
    db = t.store.path
    t.store.close()

    rep = audit_db(db, data_by_tf={"1d": data}, live_prices=prices)
    assert rep.mode == "testnet"
    assert "reconciliacao_contabil" in rep.checks_passed
    assert "alinhamento_posicoes" in rep.checks_passed
    assert not [i for i in rep.issues if i.severity == "FAIL"]
    assert "testnet_preexisting_balances" not in {i.code for i in rep.issues}
    assert rep.equity == pytest.approx(10_000.0, rel=0.01)
