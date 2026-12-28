"""Ponto de entrada isolado do executor cripto."""
import argparse
import math
from datetime import datetime, timezone
from pathlib import Path

from bot import config
from bot.exchange import Binance, collect
from bot.reporting.ai_report import export
from bot.research import backtest, scorer


def main(argv=None):
    parser = argparse.ArgumentParser(description="Pesquisa Binance Spot bStocks")
    parser.add_argument("mode", choices=["research", "paper", "live"])
    parser.add_argument("--symbols", default="AAPLB,NVDAB,TSLAB")
    parser.add_argument("--days", type=int, default=120)
    parser.add_argument("--capital", type=float, default=10000)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.mode != "research":
        parser.error("Execução bloqueada. Exige revisão humana e executor separado.")
    if not 1 <= args.days <= 730 or not math.isfinite(args.capital) or args.capital <= 0:
        parser.error("Use 1–730 dias e capital positivo finito.")
    if args.out and args.out.suffix != ".md":
        parser.error("--out deve terminar em .md")
    try:
        symbols = config.symbols(args.symbols)
        client = Binance(config.load())
    except ValueError as error:
        parser.error(str(error))
    data, audit = collect(client, symbols, args.days)
    rows = backtest.run(data, args.capital)
    decision = scorer.rank(rows, audit)
    now = datetime.now(timezone.utc)
    path = args.out or Path(now.strftime("reports/analysis_%Y%m%dT%H%M%S%fZ.md"))
    report = dict(schema_version="1.1", timestamp=now.isoformat(), days=args.days,
                  capital_usdt=args.capital, audit=audit, strategies=rows, decision=decision)
    export(report, path)
    print(decision["verdict"], path, path.with_suffix(".json"))


if __name__ == "__main__":
    main()
