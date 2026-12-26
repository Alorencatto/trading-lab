#!/usr/bin/env python3
"""Baixa/atualiza o histórico OHLCV da Binance Spot para data/."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import DATA_DIR, START, SYMBOLS, TIMEFRAMES, update_cache, write_metadata  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", default=SYMBOLS)
    parser.add_argument("--timeframes", nargs="+", default=TIMEFRAMES)
    parser.add_argument("--start", default=START)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()

    for tf in args.timeframes:
        for sym in args.symbols:
            df = update_cache(sym, tf, args.data_dir, args.start)
            print(
                f"{sym:9s} {tf:3s}  {len(df):6d} velas  "
                f"{df['timestamp'].iloc[0]:%Y-%m-%d %H:%M} UTC -> {df['timestamp'].iloc[-1]:%Y-%m-%d %H:%M} UTC (abertura)"
            )
    meta = write_metadata(args.data_dir)
    print(f"Metadados: {meta}")


if __name__ == "__main__":
    main()
