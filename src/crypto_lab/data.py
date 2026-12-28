"""Download e cache de dados OHLCV Spot da Binance (API pública)."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from crypto_lab.http import request_with_rate_limit

SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"]  # universo core4
EXTENDED_SYMBOLS = SYMBOLS + ["LINK/USDT", "AVAX/USDT", "ADA/USDT", "XRP/USDT"]  # universo ext8
UNIVERSES = {"core4": SYMBOLS, "extended": EXTENDED_SYMBOLS, "ext8": EXTENDED_SYMBOLS}
TIMEFRAMES = ["1d", "4h"]
START = "2021-01-01"

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"

# data-api.binance.vision é o endpoint público de dados de mercado e evita
# bloqueios geográficos comuns em VMs de nuvem.
BASE_URLS = [
    "https://data-api.binance.vision/api/v3/klines",
    "https://api.binance.com/api/v3/klines",
]

TF_MS = {"1d": 86_400_000, "4h": 4 * 3_600_000, "1h": 3_600_000, "15m": 900_000}
LIMIT = 1000

COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]


def _to_binance_symbol(symbol: str) -> str:
    return symbol.replace("/", "")


def cache_path(symbol: str, timeframe: str, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / f"{symbol.replace('/', '')}_{timeframe}.csv"


def _fetch_klines_rest(symbol: str, timeframe: str, start_ms: int, end_ms: int | None = None) -> list[list]:
    params = {
        "symbol": _to_binance_symbol(symbol),
        "interval": timeframe,
        "startTime": start_ms,
        "limit": LIMIT,
    }
    if end_ms is not None:
        params["endTime"] = end_ms
    last_err: Exception | None = None
    for url in BASE_URLS:
        for attempt in range(3):
            try:
                resp = request_with_rate_limit(lambda: requests.get(url, params=params, timeout=30))
                if resp.status_code == 200:
                    return resp.json()
                last_err = RuntimeError(f"{url} -> HTTP {resp.status_code}: {resp.text[:200]}")
            except requests.RequestException as exc:  # rede
                last_err = exc
            time.sleep(1 + attempt)
    raise RuntimeError(f"Falha ao baixar {symbol} {timeframe}: {last_err}")


def _fetch_klines_ccxt(symbol: str, timeframe: str, start_ms: int) -> list[list]:
    import ccxt

    ex = ccxt.binance({"enableRateLimit": True})
    rows = ex.fetch_ohlcv(symbol, timeframe=timeframe, since=start_ms, limit=LIMIT)
    # Normaliza para o formato de klines da API REST (close time aproximado).
    step = TF_MS[timeframe]
    return [[r[0], r[1], r[2], r[3], r[4], r[5], r[0] + step - 1] for r in rows]


def download_ohlcv(
    symbol: str, timeframe: str, start: str = START, *, end: pd.Timestamp | None = None
) -> pd.DataFrame:
    """Baixa velas fechadas desde `start`, com limite opcional exclusivo em `end`."""
    start_ms = int(pd.to_datetime(start, utc=True).timestamp() * 1000)
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    cutoff_ms = min(now_ms, int(end.timestamp() * 1000)) if end is not None else now_ms
    rest_end_ms = cutoff_ms - 1 if end is not None else None
    rows: list[list] = []
    cursor = start_ms
    use_ccxt = False
    while cursor < cutoff_ms:
        try:
            if use_ccxt:
                batch = _fetch_klines_ccxt(symbol, timeframe, cursor)
            else:
                batch = _fetch_klines_rest(symbol, timeframe, cursor, rest_end_ms)
        except Exception:
            if use_ccxt:
                raise
            use_ccxt = True
            continue
        if not batch:
            break
        rows.extend(batch)
        last_open = int(batch[-1][0])
        next_cursor = last_open + TF_MS[timeframe]
        if next_cursor <= cursor:
            break
        cursor = next_cursor
        if len(batch) < LIMIT:
            break
        time.sleep(0.15)

    if not rows:
        raise RuntimeError(f"Nenhum dado retornado para {symbol} {timeframe}")

    df = pd.DataFrame(
        {
            "open_time": [int(r[0]) for r in rows],
            "open": [float(r[1]) for r in rows],
            "high": [float(r[2]) for r in rows],
            "low": [float(r[3]) for r in rows],
            "close": [float(r[4]) for r in rows],
            "volume": [float(r[5]) for r in rows],
            "close_time": [int(r[6]) for r in rows],
        }
    )
    # Descarta a vela ainda em formação (close_time no futuro).
    df = df[df["close_time"] < cutoff_ms]
    df = df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)
    df["timestamp"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    return df[COLUMNS]


def update_cache(symbol: str, timeframe: str, data_dir: Path = DATA_DIR, start: str = START) -> pd.DataFrame:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = cache_path(symbol, timeframe, data_dir)
    fresh = download_ohlcv(symbol, timeframe, start)
    if path.exists():
        old = pd.read_csv(path)
        old["timestamp"] = pd.to_datetime(old["timestamp"], utc=True)
        fresh = (
            pd.concat([old, fresh])
            .drop_duplicates("timestamp", keep="last")
            .sort_values("timestamp")
            .reset_index(drop=True)
        )
    fresh = fresh[fresh["timestamp"] >= pd.Timestamp(start, tz="UTC")].reset_index(drop=True)
    out = fresh.copy()
    out["timestamp"] = out["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    out.to_csv(path, index=False)
    return fresh


def load_ohlcv(symbol: str, timeframe: str, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    path = cache_path(symbol, timeframe, data_dir)
    if not path.exists():
        raise FileNotFoundError(f"Cache não encontrado: {path}. Rode scripts/download_data.py")
    df = pd.read_csv(path)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df = df.set_index("timestamp").sort_index()
    return df


def describe_cache(data_dir: Path = DATA_DIR) -> list[dict]:
    """Intervalo real (UTC) de cada arquivo em cache."""
    info = []
    for tf in TIMEFRAMES:
        for sym in EXTENDED_SYMBOLS:
            path = cache_path(sym, tf, data_dir)
            if not path.exists():
                continue
            df = load_ohlcv(sym, tf, data_dir)
            step = pd.Timedelta(milliseconds=TF_MS[tf])
            info.append(
                {
                    "symbol": sym,
                    "timeframe": tf,
                    "rows": int(len(df)),
                    "first_open_utc": df.index[0].strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "last_open_utc": df.index[-1].strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "last_close_utc": (df.index[-1] + step - pd.Timedelta(milliseconds=1)).strftime(
                        "%Y-%m-%d %H:%M:%S.%f UTC"
                    )[:-3],
                    "file": str(path.relative_to(data_dir.parent)) if data_dir.parent in path.parents else str(path),
                }
            )
    return info


def write_metadata(data_dir: Path = DATA_DIR) -> Path:
    meta = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "source": BASE_URLS[0],
        "requested_start": START,
        "note": "Apenas velas fechadas. Timestamps são o horário de abertura da vela (UTC).",
        "series": describe_cache(data_dir),
    }
    path = data_dir / "metadata.json"
    path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    return path
