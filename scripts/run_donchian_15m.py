#!/usr/bin/env python3
"""Backtest isolado de Donchian 15m em BTC/USDT, com filtro SMA50 em 4h."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import load_ohlcv, update_cache
from crypto_lab.engine import FEE, INITIAL_CAPITAL, SLIPPAGE, run_backtest
from crypto_lab.strategies import buy_and_hold_targets, donchian_signal

SYMBOL = "BTC/USDT"
STEP = pd.Timedelta(minutes=15)
SMA_WINDOW = 50
DEFAULT_START = "2025-01-01"
DEFAULT_WARMUP = "2024-12-01"
DEFAULT_OUTPUT = ROOT / "results" / "donchian_15m_btc"


def aggregate(ohlcv: pd.DataFrame, interval: str) -> pd.DataFrame:
    grouped = ohlcv.resample(interval, label="left", closed="left")
    bars = grouped.agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return bars[grouped.size() == pd.Timedelta(interval) / STEP]


def filter_at_signal_close(fast: pd.DataFrame, slow: pd.DataFrame) -> pd.Series:
    close = slow["close"]
    signal = close > close.rolling(SMA_WINDOW, min_periods=SMA_WINDOW).mean()
    signal.index = signal.index + pd.Timedelta(hours=4)
    known = signal.reindex(fast.index + STEP, method="ffill", fill_value=False)
    return known.set_axis(fast.index)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="atualiza o cache experimental via Binance")
    parser.add_argument("--start", default=DEFAULT_START, help="primeiro dia UTC avaliado (AAAA-MM-DD)")
    parser.add_argument("--end", help="último dia UTC avaliado, inclusivo (AAAA-MM-DD)")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUTPUT, help="pasta do cache e dos resultados")
    args = parser.parse_args()

    start = pd.Timestamp(args.start, tz="UTC").normalize()
    warmup = min(pd.Timestamp(DEFAULT_WARMUP, tz="UTC"), start - pd.Timedelta(days=31))
    if args.refresh:
        update_cache(SYMBOL, "15m", args.out_dir, warmup.strftime("%Y-%m-%d"))
    fast = load_ohlcv(SYMBOL, "15m", args.out_dir).loc[warmup:]
    if fast.empty:
        raise ValueError("Cache de 15m vazio no período solicitado.")
    last_full_day = (fast.index[-1] + STEP).normalize() - pd.Timedelta(days=1)
    end = pd.Timestamp(args.end, tz="UTC").normalize() if args.end else last_full_day
    if end < start or end > last_full_day:
        raise ValueError("Intervalo inválido ou sem cobertura até o fim do último dia UTC.")

    cutoff = end + pd.Timedelta(days=1)
    fast = fast.loc[fast.index < cutoff]
    expected = pd.date_range(warmup, cutoff - STEP, freq=STEP)
    if not fast.index.equals(expected):
        missing = expected.difference(fast.index)
        raise ValueError(f"Cache irregular em 15m: {len(missing)} velas ausentes. Primeiras: {list(missing[:5])}")

    slow = aggregate(fast, "4h")
    daily = aggregate(fast, "1d")
    gate = filter_at_signal_close(fast, slow)
    cases = [
        ("donchian_15m_sma50_4h", "15m", fast, donchian_signal(fast, allow_long=gate)),
        ("donchian_15m", "15m", fast, donchian_signal(fast)),
        ("donchian_4h", "4h", slow, donchian_signal(slow)),
        ("donchian_1d", "1d", daily, donchian_signal(daily)),
        ("buy_hold_btc", "1d", daily, buy_and_hold_targets(daily, SYMBOL)[SYMBOL]),
    ]

    summary = []
    curves = {}
    for name, timeframe, prices, target in cases:
        result = run_backtest(
            {SYMBOL: prices}, target.to_frame(SYMBOL),
            timeframe=timeframe, start=start.strftime("%Y-%m-%d"),
        )
        result.trades.to_csv(args.out_dir / f"{name}_trades.csv", index=False)
        # Fechamento UTC diário para comparar estratégias no mesmo eixo.
        curves[name] = result.equity.resample("1d").last()
        summary.append({"strategy": name, "timeframe": timeframe, **result.metrics})

    table = pd.DataFrame(summary)
    table.to_csv(args.out_dir / "summary.csv", index=False)
    pd.DataFrame(curves).to_csv(args.out_dir / "equity_daily.csv", index_label="day_utc")
    print(f"BTC/USDT | {start.date()} a {end.date()} UTC | {INITIAL_CAPITAL:,.0f} USDT")
    print(f"Por lado: taxa {FEE:.2%} e slippage (inclui spread estimado) {SLIPPAGE:.2%}")
    print(table[["strategy", "total_return_pct", "max_drawdown_pct", "sharpe", "trades"]].to_string(index=False))
    print(f"Resultados: {args.out_dir}")


if __name__ == "__main__":
    main()
