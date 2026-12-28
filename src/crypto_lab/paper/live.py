"""Módulo de produção (Fase 3): cliente Spot da Binance com travas rígidas de segurança.

Travas obrigatórias:
1. Separação estrita de credenciais (`BINANCE_LIVE_API_KEY` / `BINANCE_LIVE_API_SECRET`) e hosts (`api*.binance.com` via HTTPS, sem redirects).
2. Bloqueio automático se a API Key tiver permissão de saque (`enableWithdrawals=True`).
3. Modo `dry_run=True` usa `POST /api/v3/order/test` (valida assinatura, IP, filtros e saldo na Binance real sem executar nada).
4. Modo real exige dupla confirmação (`LIVE_ENABLED=1` + `confirm_live=True`) e ausência de arquivo de parada (`LIVE_HALT`).
5. Tetos rígidos de capital (`max_capital_usdt`) e valor por ordem (`max_order_usdt`).
6. Checagem prévia de capital mínimo viável contra `MIN_NOTIONAL` da Binance (garante capacidade de compra E de venda após drawdown máximo, evitando saldo preso).
7. Proteção contra queda de rede: consulta `GET /api/v3/order` por `origClientOrderId` antes/depois de falhas de transporte para impedir ordens duplicadas.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode, urlparse

import requests

from crypto_lab.http import request_with_rate_limit

from crypto_lab.paper.broker import UnsafeEndpointError, floor_to_step, to_binance

log = logging.getLogger("live")

LIVE_BASE_URL = "https://api.binance.com"
ALLOWED_LIVE_HOSTS = {
    "api.binance.com",
    "api1.binance.com",
    "api2.binance.com",
    "api3.binance.com",
    "api4.binance.com",
}

DEFAULT_LIVE_MAX_CAPITAL_USDT = 15.0
DEFAULT_LIVE_MAX_ORDER_USDT = 15.0
DEFAULT_LIVE_MAX_DRAWDOWN = 0.15


class LiveSafetyError(RuntimeError):
    """Violação de trava de segurança do modo de produção (live)."""


def assert_live_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_LIVE_HOSTS:
        raise UnsafeEndpointError(
            f"Endpoint live recusado: {url!r}. Só são aceitos hosts oficiais HTTPS: {sorted(ALLOWED_LIVE_HOSTS)}."
        )
    return url.rstrip("/")


def _redact_secrets(text: str, secrets: list[str]) -> str:
    out = text
    for sec in secrets:
        if sec and len(sec) >= 4:
            out = out.replace(sec, "<REDACTED>")
    return out


@dataclass
class LiveSafetyConfig:
    dry_run: bool = True
    confirm_live: bool = False
    live_enabled_env: bool = False
    max_capital_usdt: float = DEFAULT_LIVE_MAX_CAPITAL_USDT
    max_order_usdt: float = DEFAULT_LIVE_MAX_ORDER_USDT
    halt_file: Path | None = None

    @classmethod
    def from_env(
        cls,
        dry_run: bool = True,
        confirm_live: bool = False,
        state_dir: Path | None = None,
        max_capital_override: float | None = None,
        max_order_override: float | None = None,
    ) -> LiveSafetyConfig:
        enabled = os.environ.get("LIVE_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")
        max_cap = (
            float(max_capital_override)
            if max_capital_override is not None
            else float(os.environ.get("LIVE_MAX_CAPITAL_USDT", DEFAULT_LIVE_MAX_CAPITAL_USDT))
        )
        max_ord = (
            float(max_order_override)
            if max_order_override is not None
            else float(os.environ.get("LIVE_MAX_ORDER_USDT", DEFAULT_LIVE_MAX_ORDER_USDT))
        )
        halt_path = (Path(state_dir) / "LIVE_HALT") if state_dir is not None else None
        return cls(
            dry_run=bool(dry_run),
            confirm_live=bool(confirm_live),
            live_enabled_env=enabled,
            max_capital_usdt=max_cap,
            max_order_usdt=max_ord,
            halt_file=halt_path,
        )

    def assert_allowed_to_start(self, capital: float) -> None:
        if self.halt_file is not None and self.halt_file.exists():
            reason = self.halt_file.read_text().strip() or "parada manual acionada"
            raise LiveSafetyError(
                f"PARADA DE EMERGÊNCIA ATIVA ({self.halt_file}): {reason}. "
                "Remova com `--unhalt` antes de operar em modo live."
            )
        if capital <= 0:
            raise LiveSafetyError(f"Capital inválido: {capital:.2f} USDT.")
        if capital > self.max_capital_usdt + 1e-9:
            raise LiveSafetyError(
                f"Capital solicitado ({capital:.2f} USDT) excede o teto de segurança LIVE_MAX_CAPITAL_USDT "
                f"({self.max_capital_usdt:.2f} USDT). Ajuste --capital ou LIVE_MAX_CAPITAL_USDT no .env."
            )
        if not self.dry_run:
            if not self.live_enabled_env:
                raise LiveSafetyError(
                    "Ordem real bloqueada: defina LIVE_ENABLED=1 no .env para liberar o modo live real "
                    "(ou use --dry-run para validar no /api/v3/order/test sem gastar dinheiro)."
                )
            if not self.confirm_live:
                raise LiveSafetyError(
                    "Ordem real bloqueada: passe explicitamente a flag --confirm-live "
                    "(ou use --dry-run para testar sem enviar ordens reais)."
                )

    def assert_order_allowed(self, symbol: str, side: str, notional_usdt: float) -> None:
        if side.upper() == "BUY" and self.halt_file is not None and self.halt_file.exists():
            raise LiveSafetyError(f"Compra de {symbol} bloqueada: arquivo LIVE_HALT ativo.")
        # Vendas de saída nunca são bloqueadas pelo teto de compra caso o ativo tenha valorizado,
        # mas compras respeitam estritamente LIVE_MAX_ORDER_USDT.
        if side.upper() == "BUY" and notional_usdt > self.max_order_usdt * 1.01:
            raise LiveSafetyError(
                f"Compra de {symbol} ({notional_usdt:.2f} USDT) excede o teto LIVE_MAX_ORDER_USDT "
                f"({self.max_order_usdt:.2f} USDT)."
            )


def min_active_slot_weight(strategy: str, symbols: list[str], spec=None) -> float:
    """Menor fração de capital (0 < w <= 1) que uma posição ativa recebe na estratégia.

    Usada para verificar se `capital * min_slot` supera o `MIN_NOTIONAL` da Binance
    tanto na entrada quanto na saída após um drawdown até `max_drawdown`.
    """
    n_assets = max(len(symbols), 1)
    if spec is not None:
        from crypto_lab.research.ensemble import EnsembleSpec

        if isinstance(spec, EnsembleSpec):
            comp_mins = [
                w * min_active_slot_weight(f"research:{s.slug}", symbols, spec=s)
                for s, w in spec.components
                if w > 0
            ]
            return min(comp_mins) if comp_mins else (1.0 / n_assets)
        if spec.signal_type in ("dual_momentum", "risk_adj_momentum"):
            top_k = min(int(spec.params["top_k"]), n_assets)
            base_slot = 1.0 / max(top_k, 1)
        else:
            base_slot = 1.0 / n_assets
        # Com inv_vol ou target_vol, um ativo volátil pode receber fração menor que 1/N
        if getattr(spec, "sizing_mode", "equal") == "inv_vol" and base_slot < 0.99:
            base_slot *= 0.65
        tvol = getattr(spec, "target_vol", None)
        if tvol is not None:
            base_slot *= min(1.0, float(tvol) / 0.90)
        return base_slot

    if strategy == "momentum_weekly_1d":
        return 0.5
    return 1.0 / n_assets


def check_capital_feasibility(
    capital: float,
    max_drawdown: float,
    min_slot: float,
    min_notional: float,
    strategy_label: str,
) -> dict:
    """Calcula os mínimos físicos da Binance Spot e levanta `LiveSafetyError` se o capital
    deixaria ordens bloqueadas ou posições presas abaixo de `MIN_NOTIONAL`."""
    if min_notional <= 0 or min_slot <= 0:
        return {"min_entry_usdt": 0.0, "min_safe_usdt": 0.0, "slot_usdt": capital * min_slot}

    # Margem de 3% para cobrir arredondamento de LOT_SIZE (stepSize) + taxas
    rounding_margin = 1.04
    min_entry_usdt = (min_notional / min_slot) * rounding_margin
    dd_floor = max(1.0 - max_drawdown, 0.50)
    min_safe_usdt = (min_notional / (min_slot * dd_floor)) * rounding_margin
    slot_usdt = capital * min_slot
    slot_after_dd = slot_usdt * dd_floor

    if slot_usdt + 1e-9 < min_notional * rounding_margin or slot_after_dd + 1e-9 < min_notional:
        raise LiveSafetyError(
            f"Capital de {capital:.2f} USDT é insuficiente para operar '{strategy_label}' na Binance Spot.\n"
            f"  • A Binance exige ordem mínima (MIN_NOTIONAL) de {min_notional:.2f} USDT por operação.\n"
            f"  • Nesta estratégia, cada posição usa {min_slot * 100:.1f}% do capital ({slot_usdt:.2f} USDT hoje; "
            f"{slot_after_dd:.2f} USDT após queda de {max_drawdown * 100:.0f}%).\n"
            f"  • Se entrar abaixo da margem de segurança, uma pequena queda impediria a VENDA (saldo preso).\n"
            f"  • Capital mínimo seguro para '{strategy_label}': {min_safe_usdt:.2f} USDT "
            f"(ou use uma estratégia concentrada top_k=1, cujo mínimo seguro é "
            f"{(min_notional / dd_floor) * rounding_margin:.2f} USDT)."
        )
    return {
        "min_entry_usdt": round(min_entry_usdt, 2),
        "min_safe_usdt": round(min_safe_usdt, 2),
        "slot_usdt": round(slot_usdt, 2),
    }


class LiveClient:
    """Cliente autenticado da Binance Spot (produção) com `dry_run` e recuperação idempotente."""

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        safety: LiveSafetyConfig | None = None,
        base_url: str = LIVE_BASE_URL,
        timeout: int = 20,
    ):
        self.base_url = assert_live_url(base_url)
        api_key = (api_key or "").strip()
        api_secret = (api_secret or "").strip()
        if not api_key or not api_secret:
            raise LiveSafetyError(
                "Defina BINANCE_LIVE_API_KEY e BINANCE_LIVE_API_SECRET no .env (nunca reutilize chaves da Testnet)."
            )
        # Impede reutilização acidental da chave de Testnet
        tn_key = os.environ.get("BINANCE_TESTNET_API_KEY", "").strip()
        if tn_key and tn_key == api_key:
            raise LiveSafetyError("BINANCE_LIVE_API_KEY não pode ser igual a BINANCE_TESTNET_API_KEY.")
        self.api_key = api_key
        self._secret_str = api_secret
        self._secret = api_secret.encode()
        self.safety = safety or LiveSafetyConfig()
        self.timeout = timeout
        self._filters: dict[str, dict] = {}

    @property
    def mode(self) -> str:
        return "live_dryrun" if self.safety.dry_run else "live"

    @property
    def dry_run(self) -> bool:
        return self.safety.dry_run

    def _safe_err(self, text: str) -> str:
        return _redact_secrets(text, [self.api_key, self._secret_str])

    def _request(
        self,
        method: str,
        path: str,
        params: dict | None = None,
        signed: bool = False,
    ):
        base = assert_live_url(self.base_url)
        params = dict(params or {})
        headers = {}
        sig = ""
        if signed:
            params["timestamp"] = int(time.time() * 1000)
            params.setdefault("recvWindow", 5000)
            query = urlencode(params)
            sig = hmac.new(self._secret, query.encode(), hashlib.sha256).hexdigest()
            params["signature"] = sig
            headers["X-MBX-APIKEY"] = self.api_key
        elif self.api_key:
            headers["X-MBX-APIKEY"] = self.api_key

        try:
            resp = request_with_rate_limit(
                lambda: requests.request(
                    method,
                    f"{base}{path}",
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                    allow_redirects=False,
                )
            )
        except requests.RequestException as exc:
            clean = _redact_secrets(str(exc), [self.api_key, self._secret_str, sig])
            raise RuntimeError(f"Falha de rede na Binance Live ({method} {path}): {clean}") from exc

        if 300 <= resp.status_code < 400:
            raise UnsafeEndpointError(f"Redirecionamento recusado na Binance Live: HTTP {resp.status_code}")
        if resp.status_code != 200:
            clean_body = _redact_secrets(resp.text[:300], [self.api_key, self._secret_str, sig])
            raise RuntimeError(f"Binance Live {method} {path} -> HTTP {resp.status_code}: {clean_body}")
        return resp.json() if resp.content else {}

    def ping(self) -> bool:
        self._request("GET", "/api/v3/ping")
        return True

    def account(self) -> dict:
        return self._request("GET", "/api/v3/account", signed=True)

    def balances(self) -> dict[str, float]:
        """Retorna apenas saldos LIVRES (`free`), nunca valores travados em ordens abertas."""
        acc = self.account()
        if not acc.get("canTrade", True):
            raise LiveSafetyError("A conta Binance retornou canTrade=False (negociação Spot desabilitada).")
        return {
            b["asset"]: float(b["free"])
            for b in acc.get("balances", [])
            if float(b.get("free", 0.0)) > 0
        }

    def verify_key_restrictions(self) -> dict:
        """Consulta `/sapi/v1/account/apiRestrictions` (se disponível) e bloqueia chaves com permissão de saque."""
        acc = self.account()
        if not acc.get("canTrade", True):
            raise LiveSafetyError("Esta chave/conta não tem permissão de Spot Trading (canTrade=False).")
        info: dict = {"canTrade": True, "withdrawals_checked": False, "ip_restricted": None}
        try:
            restr = self._request("GET", "/sapi/v1/account/apiRestrictions", signed=True)
            info["withdrawals_checked"] = True
            info["ip_restricted"] = bool(restr.get("ipRestrict"))
            if restr.get("enableWithdrawals") is True:
                raise LiveSafetyError(
                    "PERIGO: esta API Key possui permissão de SAQUE (enableWithdrawals=True)! "
                    "Desative imediatamente a permissão de saque na Binance antes de usar o robô."
                )
            if restr.get("enableSpotAndMarginTrading") is False:
                raise LiveSafetyError(
                    "Esta API Key não tem 'Enable Spot & Margin Trading' ativo na Binance."
                )
        except LiveSafetyError:
            raise
        except Exception as exc:
            # Subcontas ou chaves restritas podem não expor /sapi/v1/account/apiRestrictions
            log.info("Não foi possível consultar apiRestrictions (%s); prosseguindo com /api/v3/account.", self._safe_err(str(exc)))
        return info

    def prices(self, symbols: list[str]) -> dict[str, float]:
        out: dict[str, float] = {}
        for s in symbols:
            data = self._request("GET", "/api/v3/ticker/price", params={"symbol": to_binance(s)})
            out[s] = float(data["price"])
        return out

    def price_of(self, symbol: str) -> float:
        data = self._request("GET", "/api/v3/ticker/price", params={"symbol": to_binance(symbol)})
        return float(data["price"])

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

    def max_min_notional(self, symbols: list[str]) -> float:
        return max((self.symbol_filters(s)["min_notional"] for s in symbols), default=5.0)

    def adjust_qty(self, symbol: str, qty: float, price: float) -> tuple[float, str | None]:
        f = self.symbol_filters(symbol)
        q = floor_to_step(qty, f["step_size"])
        if q <= 0 or q < f["min_qty"]:
            return 0.0, f"quantidade {qty:.8f} abaixo de LOT_SIZE/minQty ({f['min_qty']})"
        if q > f["max_qty"]:
            q = floor_to_step(f["max_qty"], f["step_size"])
        if q * price < f["min_notional"]:
            return 0.0, f"nocional {q * price:.2f} USDT abaixo de MIN_NOTIONAL {f['min_notional']:.2f} USDT"
        return q, None

    def get_order_by_client_id(self, symbol: str, client_order_id: str) -> dict | None:
        """Consulta uma ordem pelo `origClientOrderId`. Retorna `None` se não existir (-2013)."""
        try:
            return self._request(
                "GET",
                "/api/v3/order",
                params={"symbol": to_binance(symbol), "origClientOrderId": client_order_id[:36]},
                signed=True,
            )
        except RuntimeError as exc:
            if "-2013" in str(exc) or "Order does not exist" in str(exc):
                return None
            raise

    def market_order(
        self,
        symbol: str,
        side: str,
        qty: float,
        ref_price: float | None = None,
        client_order_id: str | None = None,
    ) -> dict:
        side = side.upper()
        if side not in ("BUY", "SELL"):
            raise ValueError("side deve ser BUY ou SELL")
        px = ref_price if ref_price is not None else self.price_of(symbol)
        notional_est = qty * px
        self.safety.assert_order_allowed(symbol, side, notional_est)

        cid = (client_order_id or f"lv{int(time.time() * 1000)}{to_binance(symbol)[:6]}{side[0]}")[:36]
        params = {
            "symbol": to_binance(symbol),
            "side": side,
            "type": "MARKET",
            "quantity": format(Decimal(str(qty)).normalize(), "f"),
            "newClientOrderId": cid,
        }

        if self.safety.dry_run:
            # POST /api/v3/order/test valida assinatura, permissões, IP e filtros na Binance real sem executar!
            self._request("POST", "/api/v3/order/test", params=params, signed=True)
            quote = qty * px
            return {
                "orderId": 0,
                "clientOrderId": cid,
                "status": "DRY_RUN_VALIDATED",
                "executedQty": format(Decimal(str(qty)).normalize(), "f"),
                "cummulativeQuoteQty": f"{quote:.8f}",
                "fills": [
                    {
                        "price": f"{px:.8f}",
                        "qty": format(Decimal(str(qty)).normalize(), "f"),
                        "commission": f"{quote * 0.001:.8f}",
                        "commissionAsset": "USDT",
                    }
                ],
            }

        # Modo REAL: dupla verificação de ativação + consulta prévia de idempotência
        self.safety.assert_allowed_to_start(min(notional_est, self.safety.max_capital_usdt))
        existing = self.get_order_by_client_id(symbol, cid)
        if existing is not None:
            log.warning("Ordem %s já existia na Binance (status=%s); reutilizando resposta sem reenviar.", cid, existing.get("status"))
            return existing

        params["newOrderRespType"] = "FULL"
        try:
            return self._request("POST", "/api/v3/order", params=params, signed=True)
        except Exception as exc:
            # Se a conexão caiu após a Binance receber o POST, recupera pelo clientOrderId!
            try:
                recovered = self.get_order_by_client_id(symbol, cid)
                if recovered is not None:
                    log.warning("Ordem %s recuperada após falha de rede (status=%s)!", cid, recovered.get("status"))
                    return recovered
            except Exception:
                pass
            raise exc
