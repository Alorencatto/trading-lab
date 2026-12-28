"""Binance Spot REST. Única consulta privada permitida: comissão."""
import hashlib
import hmac
import math
import time
from urllib.parse import urlencode

import pandas as pd
import requests

from crypto_lab.http import request_with_rate_limit

from bot.config import UNIVERSE

DAY = 86_400_000
INTERVALS = {"1d": DAY, "15m": 900_000}


class Binance:
    def __init__(self, credentials):
        self.credentials = credentials
        self.http = requests.Session()
        self.offset = 0

    def get(self, endpoint, **params):
        headers = {}
        if endpoint == "account/commission":
            params["timestamp"] = int(time.time() * 1000) + self.offset
            params["signature"] = hmac.new(
                self.credentials.secret.encode(), urlencode(params).encode(), hashlib.sha256
            ).hexdigest()
            headers["X-MBX-APIKEY"] = self.credentials.key
        elif endpoint not in {"time", "exchangeInfo", "ticker/bookTicker", "klines"}:
            raise ValueError("Endpoint bloqueado")
        response = request_with_rate_limit(lambda: self.http.get("https://api.binance.com/api/v3/" + endpoint,
                                 params=params, headers=headers, timeout=12, allow_redirects=False))
        if response.status_code != 200:
            raise ValueError("HTTP " + str(response.status_code))
        return response.json()

    def history(self, symbol, interval, start, end):
        rows = []
        cursor = start
        while cursor < end:
            page = self.get("klines", symbol=symbol, interval=interval,
                            startTime=cursor, endTime=end - 1, limit=1000)
            if not page:
                break
            cursor_next = int(page[-1][0]) + INTERVALS[interval]
            if cursor_next <= cursor:
                raise ValueError("Paginação inválida")
            rows.extend(r[:6] for r in page if start <= r[0] and r[6] < end)
            cursor = cursor_next
            if len(page) < 1000:
                break
        frame = pd.DataFrame(rows, columns="time open high low close volume".split())
        frame.index = pd.to_datetime(frame.pop("time"), unit="ms", utc=True)
        frame = frame.astype(float)
        valid = ((frame.low > 0) & (frame.volume >= 0) &
                 (frame.high >= frame[["open", "close"]].max(axis=1)) &
                 (frame.low <= frame[["open", "close"]].min(axis=1)) &
                 (frame < float("inf")).all(axis=1) & frame.notna().all(axis=1))
        return frame.loc[valid & ~frame.index.duplicated()].sort_index()


ERRORS = (requests.RequestException, ValueError, KeyError, IndexError, TypeError, ArithmeticError)


def filters(info):
    rules = {f["filterType"]: f for f in info["filters"]}
    lots = [rules["LOT_SIZE"], rules.get("MARKET_LOT_SIZE", {})]
    minimum = rules.get("NOTIONAL", rules.get("MIN_NOTIONAL", {}))
    result = dict(step=max(float(r.get("stepSize", 0)) for r in lots),
                  min_qty=max(float(r.get("minQty", 0)) for r in lots),
                  max_qty=min(float(r["maxQty"]) for r in lots if float(r.get("maxQty", 0)) > 0),
                  min_notional=float(minimum["minNotional"]))
    if not all(math.isfinite(v) and v > 0 for v in result.values()):
        raise ValueError("Filtros incompletos")
    return result


def collect(client, symbols, days):
    data, audit = {}, {}
    try:
        now = int(client.get("time")["serverTime"])
        client.offset = now - int(time.time() * 1000)
    except ERRORS:
        return {}, {s: {"gaps": ["Relógio Binance indisponível"]} for s in symbols}
    end = now // DAY * DAY
    start = end - days * DAY
    for symbol in symbols:
        gaps = []
        record = audit[symbol] = {"gaps": gaps}
        if symbol[:-4] not in UNIVERSE:
            gaps.append("Fora do universo de bStocks EUA revisado")
            continue
        try:
            info = client.get("exchangeInfo", symbol=symbol)["symbols"][0]
            record["status"] = info["status"]
            if (info["symbol"] != symbol or info["status"] != "TRADING"
                    or not info["isSpotTradingAllowed"] or "MARKET" not in info["orderTypes"]):
                gaps.append("Suspenso ou indisponível para mercado Spot")
                continue
            item = filters(info)
            record.update(item)
            book = client.get("ticker/bookTicker", symbol=symbol)
            bid, ask = float(book["bidPrice"]), float(book["askPrice"])
            if not (0 < bid < ask < math.inf and min(float(book["bidQty"]), float(book["askQty"])) > 0):
                gaps.append("Livro vazio ou inválido")
                continue
            record["spread_bps"] = item["spread_bps"] = 20000 * (ask - bid) / (ask + bid)
        except ERRORS:
            gaps.append("Catálogo, filtros ou livro indisponível")
            continue
        try:
            fees = client.get("account/commission", symbol=symbol)
            record["standard_taker_bps"] = float(fees["standardCommission"]["taker"]) * 10000
        except ERRORS:
            gaps.append("Comissão privada indisponível, mantida taxa simulada")
        for interval, ms in INTERVALS.items():
            try:
                frame = client.history(symbol, interval, start, end)
            except ERRORS:
                gaps.append(interval + " indisponível")
                frame = pd.DataFrame(columns="open high low close volume".split(),
                                     index=pd.DatetimeIndex([], tz="UTC"))
            item[interval] = frame
            expected = days * DAY // ms
            record[interval] = {"bars": len(frame), "expected": expected,
                                "zero_volume": int((frame.volume == 0).sum())}
            if len(frame) < expected:
                gaps.append(f"{interval}: faltam {expected - len(frame)} barras")
        if any((item[k].volume > 0).any() for k in INTERVALS):
            data[symbol] = item
        else:
            gaps.append("Sem histórico com volume")
    return data, audit
