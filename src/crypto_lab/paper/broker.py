"""Execução: simulador local e cliente da Binance Spot Testnet.

SEGURANÇA: este módulo nunca envia ordens para a produção. O cliente da
Testnet recusa qualquer URL base diferente de https://testnet.binance.vision.
"""
from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from urllib.parse import urlencode, urlparse

import requests

from crypto_lab.http import request_with_rate_limit

FEE = 0.001
SLIPPAGE = 0.0005

PUBLIC_DATA_URL = "https://data-api.binance.vision"
TESTNET_BASE_URL = "https://testnet.binance.vision"
ALLOWED_TESTNET_HOSTS = {"testnet.binance.vision"}


class UnsafeEndpointError(RuntimeError):
    """Tentativa de usar um endpoint que não é a Testnet."""


def assert_testnet_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_TESTNET_HOSTS:
        raise UnsafeEndpointError(
            f"Endpoint recusado: {url!r}. O modo testnet só aceita {TESTNET_BASE_URL} "
            "(nunca produção, ex.: api.binance.com)."
        )
    return url.rstrip("/")


def to_binance(symbol: str) -> str:
    return symbol.replace("/", "")


# ---------------------------------------------------------------- preços ao vivo
def fetch_live_prices(symbols: list[str], base_url: str = PUBLIC_DATA_URL, timeout: int = 20) -> dict[str, float]:
    """Preço spot atual (último negócio) via API pública."""
    out: dict[str, float] = {}
    for s in symbols:
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                r = request_with_rate_limit(lambda: requests.get(f"{base_url}/api/v3/ticker/price", params={"symbol": to_binance(s)}, timeout=timeout))
                if r.status_code == 200:
                    out[s] = float(r.json()["price"])
                    break
                last_err = RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
            except requests.RequestException as exc:
                last_err = exc
            time.sleep(1 + attempt)
        if s not in out:
            raise RuntimeError(f"Falha ao obter preço de {s}: {last_err}")
    return out


# ---------------------------------------------------------------- simulador local
@dataclass
class Fill:
    symbol: str
    side: str
    qty: float
    ref_price: float
    fill_price: float
    gross: float  # nocional ao preço de execução (sem taxa)
    fee: float
    cash_delta: float  # negativo na compra, positivo na venda


class LocalSimulator:
    """Simula fills a mercado com taxa + slippage, sem nenhuma chave de API."""

    mode = "local"

    def __init__(self, fee: float = FEE, slippage: float = SLIPPAGE):
        self.fee = fee
        self.slippage = slippage

    def buy(self, symbol: str, qty: float, ref_price: float) -> Fill:
        fill_price = ref_price * (1 + self.slippage)
        gross = qty * fill_price
        fee = gross * self.fee
        return Fill(symbol, "BUY", qty, ref_price, fill_price, gross, fee, -(gross + fee))

    def sell(self, symbol: str, qty: float, ref_price: float) -> Fill:
        fill_price = ref_price * (1 - self.slippage)
        gross = qty * fill_price
        fee = gross * self.fee
        return Fill(symbol, "SELL", qty, ref_price, fill_price, gross, fee, gross - fee)

    def buy_cost_per_unit(self, ref_price: float) -> float:
        return ref_price * (1 + self.slippage) * (1 + self.fee)


# ---------------------------------------------------------------- Testnet
def floor_to_step(qty: float, step: float) -> float:
    if step <= 0:
        return qty
    q = Decimal(str(qty))
    s = Decimal(str(step))
    return float((q / s).to_integral_value(rounding=ROUND_DOWN) * s)


class TestnetClient:
    """Cliente mínimo da Binance Spot Testnet (HMAC-SHA256)."""

    mode = "testnet"

    def __init__(self, api_key: str, api_secret: str, base_url: str = TESTNET_BASE_URL, timeout: int = 20):
        self.base_url = assert_testnet_url(base_url)
        if not api_key or not api_secret:
            raise RuntimeError(
                "Defina BINANCE_TESTNET_API_KEY e BINANCE_TESTNET_API_SECRET (veja .env.example)."
            )
        self.api_key = api_key
        self._secret = api_secret.encode()
        self.timeout = timeout
        self._filters: dict[str, dict] = {}

    def _request(self, method: str, path: str, params: dict | None = None, signed: bool = False):
        # Revalida a cada chamada: a URL base nunca pode ser trocada por produção.
        base = assert_testnet_url(self.base_url)
        params = dict(params or {})
        headers = {}
        if signed:
            params["timestamp"] = int(time.time() * 1000)
            params.setdefault("recvWindow", 5000)
            query = urlencode(params)
            params["signature"] = hmac.new(self._secret, query.encode(), hashlib.sha256).hexdigest()
            headers["X-MBX-APIKEY"] = self.api_key
        elif self.api_key:
            headers["X-MBX-APIKEY"] = self.api_key
        resp = request_with_rate_limit(lambda: requests.request(method, f"{base}{path}", params=params, headers=headers, timeout=self.timeout, allow_redirects=False))
        if 300 <= resp.status_code < 400:
            raise UnsafeEndpointError(f"Redirecionamento recusado pela Testnet: HTTP {resp.status_code}")
        if resp.status_code != 200:
            raise RuntimeError(f"Testnet {method} {path} -> HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def ping(self) -> bool:
        self._request("GET", "/api/v3/ping")
        return True

    def account(self) -> dict:
        return self._request("GET", "/api/v3/account", signed=True)

    def balances(self) -> dict[str, float]:
        acc = self.account()
        return {b["asset"]: float(b["free"]) + float(b["locked"]) for b in acc.get("balances", [])
                if float(b["free"]) + float(b["locked"]) > 0}

    def prices(self, symbols: list[str]) -> dict[str, float]:
        out = {}
        for s in symbols:
            data = self._request("GET", "/api/v3/ticker/price", params={"symbol": to_binance(s)})
            out[s] = float(data["price"])
        return out

    def symbol_filters(self, symbol: str) -> dict:
        if symbol in self._filters:
            return self._filters[symbol]
        info = self._request("GET", "/api/v3/exchangeInfo", params={"symbol": to_binance(symbol)})
        f = {"step_size": 0.0, "min_qty": 0.0, "max_qty": float("inf"), "min_notional": 0.0}
        for flt in info["symbols"][0].get("filters", []):
            t = flt.get("filterType")
            if t == "LOT_SIZE":
                f["step_size"] = float(flt["stepSize"])
                f["min_qty"] = float(flt["minQty"])
                f["max_qty"] = float(flt["maxQty"])
            elif t in ("MIN_NOTIONAL", "NOTIONAL"):
                f["min_notional"] = max(f["min_notional"], float(flt.get("minNotional", 0.0)))
        self._filters[symbol] = f
        return f

    def adjust_qty(self, symbol: str, qty: float, price: float) -> tuple[float, str | None]:
        f = self.symbol_filters(symbol)
        q = floor_to_step(qty, f["step_size"])
        if q <= 0 or q < f["min_qty"]:
            return 0.0, f"quantidade {qty:.8f} abaixo de LOT_SIZE/minQty"
        if q > f["max_qty"]:
            q = floor_to_step(f["max_qty"], f["step_size"])
        if q * price < f["min_notional"]:
            return 0.0, f"nocional {q * price:.2f} abaixo de MIN_NOTIONAL {f['min_notional']}"
        return q, None

    def market_order(self, symbol: str, side: str, qty: float, client_order_id: str | None = None) -> dict:
        side = side.upper()
        if side not in ("BUY", "SELL"):
            raise ValueError("side deve ser BUY ou SELL")
        params = {
            "symbol": to_binance(symbol),
            "side": side,
            "type": "MARKET",
            "quantity": format(Decimal(str(qty)).normalize(), "f"),
            "newOrderRespType": "FULL",
        }
        if client_order_id:
            params["newClientOrderId"] = client_order_id[:36]
        return self._request("POST", "/api/v3/order", params=params, signed=True)
