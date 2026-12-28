#!/usr/bin/env python3
"""Prevê fechamentos ou avalia janelas históricas do cache local."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import TIMEFRAMES, load_ohlcv, update_cache
from crypto_lab.kronos import KRONOS_PAUSED, KRONOS_PAUSE_REASON, errors, forecast, load_predictor


def main():
    if KRONOS_PAUSED and "--force-paused" not in sys.argv:
        print(f"[PAUSADO] {KRONOS_PAUSE_REASON}")
        print("Use --force-paused apenas para experimentos offline de pesquisa (nunca como sinal de execução).")
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--symbol", default="BTC/USDT", help="par do cache local, ex.: ETH/USDT (padrão: BTC/USDT)"
    )
    parser.add_argument("--timeframe", choices=TIMEFRAMES, default="1d")
    parser.add_argument(
        "--cache-only", action="store_true",
        help="usa o CSV local sem buscar velas fechadas recentes na Binance",
    )
    parser.add_argument("--lookback", type=int, default=400)
    parser.add_argument("--horizon", type=int, default=7)
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--windows", type=int, default=0, help="0 prevê após o cache, N avalia N janelas")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    candles = (
        load_ohlcv(args.symbol, args.timeframe)
        if args.cache_only
        else update_cache(args.symbol, args.timeframe)
    )
    if "timestamp" in candles.columns:
        candles = candles.set_index("timestamp").sort_index()
    result = forecast(candles, load_predictor(args.seed, args.device), args.timeframe,
                      lookback=args.lookback, horizon=args.horizon,
                      samples=args.samples, windows=args.windows)
    mode = "evaluation" if args.windows else "forecast"
    path = args.output or ROOT / "results/kronos" / f"{args.symbol.replace('/', '')}_{args.timeframe}_{mode}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(path, float_format="%.6f")
    print(result.round(2).to_string())
    if args.windows:
        print({key: round(value, 2) for key, value in errors(result).items()})
    print(path)


if __name__ == "__main__":
    main()
