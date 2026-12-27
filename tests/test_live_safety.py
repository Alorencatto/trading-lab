"""Testes das travas de segurança do modo de produção (Fase 3: LiveClient, dry-run, halt, MIN_NOTIONAL e recuperação)."""
from __future__ import annotations

import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import SYMBOLS  # noqa: E402
from crypto_lab.paper import runner as runner_mod  # noqa: E402
from crypto_lab.paper.audit import audit_db  # noqa: E402
from crypto_lab.paper.broker import UnsafeEndpointError  # noqa: E402
from crypto_lab.paper.live import (  # noqa: E402
    LiveClient,
    LiveSafetyConfig,
    LiveSafetyError,
    assert_live_url,
    check_capital_feasibility,
    min_active_slot_weight,
)
from crypto_lab.paper.runner import PaperTrader  # noqa: E402
from crypto_lab.research.dsl import validate_spec  # noqa: E402


def make_data(n: int = 260, trend: float = 0.02, end: str = "2026-02-10") -> dict[str, pd.DataFrame]:
    idx = pd.date_range(end=end, periods=n, freq="1D", tz="UTC")
    data: dict[str, pd.DataFrame] = {}
    ripple = np.where(np.arange(n) % 2 == 0, 0.004, -0.004)
    for k, s in enumerate(SYMBOLS):
        base = 100.0 * (1 + k) * np.exp(trend * (1 + 0.03 * k) * np.arange(n) + ripple)
        data[s] = pd.DataFrame(
            {"open": base, "high": base * 1.01, "low": base * 0.99, "close": base, "volume": 100.0},
            index=idx,
        )
    return data


def prices_from(data: dict[str, pd.DataFrame]) -> dict[str, float]:
    return {s: float(df["close"].iloc[-1]) for s, df in data.items()}


class FakeLiveHttp:
    """Simula a API REST oficial da Binance Spot (`api.binance.com`)."""

    def __init__(
        self,
        free_balances: dict[str, float],
        prices: dict[str, float],
        enable_withdrawals: bool = False,
        can_trade: bool = True,
        drop_first_post: bool = False,
    ):
        self.free = dict(free_balances)
        self.px = dict(prices)
        self.enable_withdrawals = enable_withdrawals
        self.can_trade = can_trade
        self.drop_first_post = drop_first_post
        self.test_orders: list[dict] = []
        self.real_orders: dict[str, dict] = {}
        self.post_attempts = 0

    def handle(self, method: str, url: str, params=None, headers=None, timeout=None, allow_redirects=False):
        import requests

        class Resp:
            def __init__(self, code: int, payload: dict):
                self.status_code = code
                self._payload = payload
                self.content = b"1"
                self.text = str(payload)

            def json(self):
                return self._payload

        params = dict(params or {})
        if url.endswith("/api/v3/ping"):
            return Resp(200, {})
        if url.endswith("/api/v3/account"):
            bals = [{"asset": k, "free": f"{v:.8f}", "locked": "50.00000000"} for k, v in self.free.items()]
            return Resp(200, {"canTrade": self.can_trade, "balances": bals})
        if url.endswith("/sapi/v1/account/apiRestrictions"):
            return Resp(
                200,
                {
                    "ipRestrict": True,
                    "enableWithdrawals": self.enable_withdrawals,
                    "enableSpotAndMarginTrading": True,
                },
            )
        if url.endswith("/api/v3/ticker/price"):
            sym = params["symbol"]
            for k, v in self.px.items():
                if k.replace("/", "") == sym:
                    return Resp(200, {"symbol": sym, "price": f"{v:.8f}"})
            return Resp(404, {"msg": "unknown symbol"})
        if url.endswith("/api/v3/exchangeInfo"):
            return Resp(
                200,
                {
                    "symbols": [
                        {
                            "symbol": params["symbol"],
                            "filters": [
                                {"filterType": "LOT_SIZE", "minQty": "0.00001", "maxQty": "9000", "stepSize": "0.00001"},
                                {"filterType": "NOTIONAL", "minNotional": "5.00000000"},
                            ],
                        }
                    ]
                },
            )
        if url.endswith("/api/v3/order/test") and method == "POST":
            self.test_orders.append(params)
            return Resp(200, {})
        if url.endswith("/api/v3/order") and method == "GET":
            cid = params.get("origClientOrderId")
            if cid in self.real_orders:
                return Resp(200, self.real_orders[cid])
            return Resp(400, {"code": -2013, "msg": "Order does not exist."})
        if url.endswith("/api/v3/order") and method == "POST":
            self.post_attempts += 1
            cid = params["newClientOrderId"]
            sym_bin = params["symbol"]
            sym = next(k for k in self.px if k.replace("/", "") == sym_bin)
            qty = float(Decimal(params["quantity"]))
            px = self.px[sym]
            quote = qty * px
            fee = quote * 0.001
            base = sym.split("/")[0]
            if params["side"] == "BUY":
                self.free["USDT"] = self.free.get("USDT", 0.0) - (quote + fee)
                self.free[base] = self.free.get(base, 0.0) + qty
            else:
                self.free[base] = self.free.get(base, 0.0) - qty
                self.free["USDT"] = self.free.get("USDT", 0.0) + (quote - fee)
            order_obj = {
                "orderId": 1000 + len(self.real_orders),
                "clientOrderId": cid,
                "status": "FILLED",
                "executedQty": f"{qty:.8f}",
                "cummulativeQuoteQty": f"{quote:.8f}",
                "fills": [{"price": f"{px:.8f}", "qty": f"{qty:.8f}", "commission": f"{fee:.8f}", "commissionAsset": "USDT"}],
            }
            self.real_orders[cid] = order_obj
            if self.drop_first_post and self.post_attempts == 1:
                raise requests.ConnectionError("Queda simulada de Wi-Fi logo após envio do POST!")
            return Resp(200, order_obj)
        return Resp(404, {"msg": f"unhandled {url}"})


@pytest.fixture(autouse=True)
def no_public_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("teste tentou acessar fetch_live_prices/refresh_data público")

    monkeypatch.setattr(runner_mod, "fetch_live_prices", boom)
    monkeypatch.setattr(runner_mod, "refresh_data", boom)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://testnet.binance.vision",
        "http://api.binance.com",
        "https://api.binance.com.evil.org",
        "https://data-api.binance.vision",
    ],
)
def test_live_url_whitelist_and_key_separation(bad_url, monkeypatch):
    with pytest.raises(UnsafeEndpointError):
        assert_live_url(bad_url)
    assert assert_live_url("https://api.binance.com/") == "https://api.binance.com"

    monkeypatch.setenv("BINANCE_TESTNET_API_KEY", "SAME_KEY_123")
    with pytest.raises(LiveSafetyError, match="não pode ser igual"):
        LiveClient("SAME_KEY_123", "secret")


def test_blocks_withdrawal_enabled_api_key(tmp_path, monkeypatch):
    import requests

    data = make_data()
    prices = prices_from(data)
    fake = FakeLiveHttp({"USDT": 50.0}, prices, enable_withdrawals=True)
    monkeypatch.setattr(requests, "request", fake.handle)

    safety = LiveSafetyConfig(dry_run=True, max_capital_usdt=30.0, max_order_usdt=30.0, halt_file=tmp_path / "LIVE_HALT")
    client = LiveClient("LIVE_K", "LIVE_S", safety=safety)
    trader = PaperTrader(mode="live", capital=25.0, max_drawdown=0.15, live=client, state_dir=tmp_path)
    with pytest.raises(LiveSafetyError, match="SAQUE"):
        trader.run_cycle(data=data, prices=prices)
    assert fake.test_orders == [] and fake.real_orders == {}


def test_blocks_micro_capital_below_binance_min_notional(tmp_path, monkeypatch):
    """R$ 10 (~1.75 USDT) deve ser recusado antes de iniciar para impedir saldo preso abaixo de 5.00 USDT."""
    import requests

    data = make_data()
    prices = prices_from(data)
    fake = FakeLiveHttp({"USDT": 50.0}, prices)
    monkeypatch.setattr(requests, "request", fake.handle)

    # 1.75 USDT (~R$ 10) em estratégia de 2 ou 4 posições viola MIN_NOTIONAL de 5.00 USDT
    with pytest.raises(LiveSafetyError, match="MIN_NOTIONAL"):
        check_capital_feasibility(
            capital=1.75,
            max_drawdown=0.15,
            min_slot=0.50,
            min_notional=5.0,
            strategy_label="risk_mom_top2",
        )

    safety = LiveSafetyConfig(dry_run=True, max_capital_usdt=30.0, max_order_usdt=30.0)
    client = LiveClient("LIVE_K", "LIVE_S", safety=safety)
    trader = PaperTrader(mode="live", capital=2.0, max_drawdown=0.15, live=client, state_dir=tmp_path)
    with pytest.raises(LiveSafetyError, match="MIN_NOTIONAL"):
        trader.run_cycle(data=data, prices=prices)


def test_double_optin_caps_and_halt_switch(tmp_path, monkeypatch):
    import requests

    data = make_data()
    prices = prices_from(data)
    fake = FakeLiveHttp({"USDT": 100.0}, prices)
    monkeypatch.setattr(requests, "request", fake.handle)

    halt_file = tmp_path / "LIVE_HALT"
    # 1) Sem LIVE_ENABLED=1 -> bloqueado
    s1 = LiveSafetyConfig(dry_run=False, confirm_live=True, live_enabled_env=False, max_capital_usdt=50.0, max_order_usdt=50.0)
    with pytest.raises(LiveSafetyError, match="LIVE_ENABLED=1"):
        s1.assert_allowed_to_start(30.0)

    # 2) Sem --confirm-live -> bloqueado
    s2 = LiveSafetyConfig(dry_run=False, confirm_live=False, live_enabled_env=True, max_capital_usdt=50.0, max_order_usdt=50.0)
    with pytest.raises(LiveSafetyError, match="--confirm-live"):
        s2.assert_allowed_to_start(30.0)

    # 3) Acima do teto LIVE_MAX_CAPITAL_USDT -> bloqueado
    s3 = LiveSafetyConfig(dry_run=True, max_capital_usdt=15.0, max_order_usdt=15.0)
    with pytest.raises(LiveSafetyError, match="LIVE_MAX_CAPITAL_USDT"):
        s3.assert_allowed_to_start(20.0)

    # 4) Arquivo LIVE_HALT bloqueia partida e novas compras
    halt_file.write_text("emergência\n")
    s4 = LiveSafetyConfig(dry_run=True, max_capital_usdt=50.0, max_order_usdt=50.0, halt_file=halt_file)
    with pytest.raises(LiveSafetyError, match="PARADA DE EMERGÊNCIA"):
        s4.assert_allowed_to_start(30.0)


def test_dry_run_calls_order_test_and_Works_even_with_zero_real_balance(tmp_path, monkeypatch):
    """No --dry-run, usa POST /api/v3/order/test, funciona até com 0 USDT na conta real e grava em banco separado."""
    import requests

    data = make_data()
    prices = prices_from(data)
    fake = FakeLiveHttp({"USDT": 0.0, "BTC": 1.5}, prices)  # 0 USDT livres + 1.5 BTC externo
    monkeypatch.setattr(requests, "request", fake.handle)

    top2_spec = validate_spec(
        {
            "name": "risk_mom_top2_test",
            "hypothesis": "teste",
            "signal_type": "risk_adj_momentum",
            "params": {"lookback": 20, "vol_lookback": 20, "top_k": 2},
            "regime_filter": "btc_sma",
            "regime_window": 150,
            "regime_buffer": 0.02,
        }
    )
    assert min_active_slot_weight("research:risk_mom_top2_test", SYMBOLS, top2_spec) == pytest.approx(0.5)

    safety = LiveSafetyConfig(dry_run=True, max_capital_usdt=20.0, max_order_usdt=15.0, halt_file=tmp_path / "LIVE_HALT")
    client = LiveClient("LIVE_K", "LIVE_S", safety=safety)
    trader = PaperTrader(mode="live", capital=15.0, max_drawdown=0.15, live=client, spec=top2_spec, state_dir=tmp_path)

    assert trader.mode == "live_dryrun"
    assert trader.store.path.name == "paper_trading_live_dryrun_risk_mom_top2_test.db"

    rep = trader.run_cycle(data=data, prices=prices)
    assert len(fake.test_orders) == 2
    assert fake.real_orders == {}  # NENHUMA ordem real enviada!
    assert fake.free["BTC"] == 1.5  # Saldo real intocado!
    assert rep.orders and all("DRY_RUN_VALIDATED" in o["note"] for o in rep.orders)

    db_path = trader.store.path
    trader.store.close()
    audit_rep = audit_db(db_path, data_by_tf={"1d": data}, live_prices=prices)
    assert "reconciliacao_contabil" in audit_rep.checks_passed
    assert not [i for i in audit_rep.issues if i.severity == "FAIL"]


def test_real_live_recovers_order_after_network_drop_without_duplicating(tmp_path, monkeypatch):
    """Se a rede cair após a Binance executar o POST, LiveClient recupera via GET /api/v3/order sem comprar 2x."""
    import requests

    data = make_data()
    prices = prices_from(data)
    # Conta tem 50 USDT livres + 50 locked (que LiveClient ignora) + 2 BTC pessoais fora do robô
    fake = FakeLiveHttp({"USDT": 50.0, "BTC": 2.0}, prices, drop_first_post=True)
    monkeypatch.setattr(requests, "request", fake.handle)

    top1_spec = validate_spec(
        {
            "name": "top1_live_test",
            "hypothesis": "teste",
            "signal_type": "risk_adj_momentum",
            "params": {"lookback": 20, "vol_lookback": 20, "top_k": 1},
            "regime_filter": "btc_sma",
            "regime_window": 150,
        }
    )
    safety = LiveSafetyConfig(
        dry_run=False,
        confirm_live=True,
        live_enabled_env=True,
        max_capital_usdt=10.0,
        max_order_usdt=10.0,
        halt_file=tmp_path / "LIVE_HALT",
    )
    client = LiveClient("LIVE_K", "LIVE_S", safety=safety)
    trader = PaperTrader(mode="live", capital=8.0, max_drawdown=0.15, live=client, spec=top1_spec, state_dir=tmp_path)
    assert trader.mode == "live"
    assert trader.store.path.name == "paper_trading_live_top1_live_test.db"

    rep = trader.run_cycle(data=data, prices=prices)
    assert fake.post_attempts == 1  # enviou apenas 1 POST e recuperou via GET origClientOrderId!
    assert len(rep.orders) == 1
    assert fake.free["BTC"] >= 2.0  # 2 BTC pessoais intactos!
    assert trader.store.get_float("cash") >= 0.0
    trader.store.close()


def test_cli_halt_and_unhalt(tmp_path):
    halt_file = ROOT / "paper_state" / "LIVE_HALT"
    try:
        cmd_halt = [sys.executable, str(ROOT / "scripts" / "paper_trade.py"), "--halt", "teste parada"]
        proc = subprocess.run(cmd_halt, capture_output=True, text=True, check=False)
        assert proc.returncode == 0
        assert "PARADA DE EMERGÊNCIA ATIVADA" in proc.stdout
        assert halt_file.exists()

        cmd_unhalt = [sys.executable, str(ROOT / "scripts" / "paper_trade.py"), "--unhalt"]
        proc2 = subprocess.run(cmd_unhalt, capture_output=True, text=True, check=False)
        assert proc2.returncode == 0
        assert "removida" in proc2.stdout
        assert not halt_file.exists()
    finally:
        if halt_file.exists():
            halt_file.unlink()
