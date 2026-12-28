#!/usr/bin/env python3
"""Backtest e recomendações em simulação para BTC/USDT spot, 15 min."""
from __future__ import annotations

import argparse
import fcntl
import json
import logging
import math
import sys
import time
from dataclasses import asdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.btc_pullback import (
    FEE, MAX_CHASE, MIN_NOTIONAL, SETUP_15M, SETUP_1H, SLIPPAGE, STEP, SYMBOL,
    Account, Position, Setup, require_coverage, signal_bars, simulate,
)
from crypto_lab.data import DATA_DIR, TF_MS, cache_path, download_ohlcv, load_ohlcv

OUTPUT = ROOT / "results" / "btc_pullback_15m"
STATE = ROOT / "paper_state" / "btc_pullback_15m.json"
DONCHIAN_CACHE = ROOT / "results" / "donchian_15m_btc"
WARMUP_DAYS = {"15m": 3, "1h": 10, "4h": 40, "1d": 250}
PUBLICATION_DELAY = pd.Timedelta(seconds=5)
# Binance confirmou a suspensão spot e a retomada às 14:00 UTC em 24/03/2023.
# https://www.binance.com/en/support/announcement/detail/813a31506e9f478ea8c1058b425df87a
HOUR_WITHOUT_TRADING = pd.Timestamp("2023-03-24 13:00", tz="UTC")
log = logging.getLogger("btc_pullback_15m")


def market_bars(
    start: pd.Timestamp, end: pd.Timestamp, cache: Path | None = None,
    *, setup: Setup = SETUP_15M, refresh: bool = False, offline: bool = False,
) -> pd.DataFrame:
    frames = {}
    for timeframe in (setup.execution, setup.context, "1d"):
        step = pd.Timedelta(milliseconds=TF_MS[timeframe])
        first = start.floor(step) - pd.Timedelta(days=WARMUP_DAYS[timeframe])
        cutoff = end.floor(step)
        known_halt = HOUR_WITHOUT_TRADING if timeframe == "1h" else None
        sources = [cache] if cache is not None else []
        if cache is not None and timeframe == "15m" and DONCHIAN_CACHE != cache:
            sources.append(DONCHIAN_CACHE)
        if cache is not None and timeframe in ("1d", "4h") and DATA_DIR != cache:
            sources.append(DATA_DIR)
        if not refresh:
            for source in sources:
                if not cache_path(SYMBOL, timeframe, source).exists():
                    continue
                try:
                    frame = load_ohlcv(SYMBOL, timeframe, source)
                    frames[timeframe] = require_coverage(frame, first, cutoff, step, known_halt=known_halt)
                    break
                except ValueError as exc:
                    log.info("Cache %s/%s insuficiente: %s", source, timeframe, exc)
            if timeframe in frames:
                continue
        if offline:
            raise ValueError(f"Cache sem cobertura para {timeframe}, de {first} até {cutoff}.")
        try:
            fresh = download_ohlcv(SYMBOL, timeframe, first.isoformat(), end=cutoff)
        except Exception as exc:
            raise RuntimeError(f"Falha ao baixar BTC/USDT {timeframe}: {exc}") from exc
        fresh = fresh.set_index("timestamp")
        frames[timeframe] = require_coverage(fresh, first, cutoff, step, known_halt=known_halt)
        if cache is not None:
            cache.mkdir(parents=True, exist_ok=True)
            path = cache_path(SYMBOL, timeframe, cache)
            temporary = path.with_suffix(".tmp")
            fresh.to_csv(temporary, index_label="timestamp")
            temporary.replace(path)
    return signal_bars(frames[setup.execution], frames[setup.context], frames["1d"], setup).loc[start:]


def utc_day(value: str) -> pd.Timestamp:
    ts = pd.to_datetime(value, utc=True)
    if ts != ts.normalize():
        raise ValueError("Informe as datas com início à meia-noite UTC.")
    return ts


def backtest(args) -> None:
    start = utc_day(args.start)
    cutoff = utc_day(args.end) + pd.Timedelta(days=1) if args.end else pd.Timestamp.now(tz="UTC").normalize()
    if cutoff < start + pd.DateOffset(months=12):
        raise ValueError("O backtest exige pelo menos 12 meses completos.")
    if cutoff > pd.Timestamp.now(tz="UTC").normalize():
        raise ValueError("O último dia do backtest precisa estar completo em UTC.")
    setup = {"15m": SETUP_15M, "1h": SETUP_1H}[args.setup]
    out_dir = args.out_dir or (OUTPUT if setup == SETUP_15M else OUTPUT / "1h")
    bars = market_bars(start, cutoff, args.cache_dir, setup=setup, refresh=args.refresh, offline=args.offline)
    split = len(bars) * 7 // 10
    samples = {"total": bars, "primeiros_70": bars.iloc[:split], "ultimos_30": bars.iloc[split:]}
    summary = {}
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, sample in samples.items():
        metrics, trades, equity = simulate(sample, args.capital, setup, args.min_notional)
        summary[name] = {
            "from_utc": sample.index[0], "to_utc_exclusive": sample.index[-1] + setup.step,
            "initial_capital_usdt": args.capital, "setup": setup.execution,
            "min_notional_usdt": args.min_notional, **metrics,
        }
        trades.to_csv(out_dir / f"trades_{name}.csv", index=False)
        equity.to_csv(out_dir / f"equity_{name}.csv", index_label="timestamp")
    table = pd.DataFrame.from_dict(summary, orient="index")
    table.to_csv(out_dir / "summary.csv", index_label="sample")
    print(table.to_string(float_format=lambda value: f"{value:.4f}"))
    total = summary["total"]
    checks = {
        "100 operações fechadas": total["trades"] >= 100,
        "Fator de lucro >= 1,2": (total["profit_factor"] or 0) >= 1.2,
        "Retorno positivo nos últimos 30%": summary["ultimos_30"]["return_pct"] > 0,
        "Drawdown <= 10%": total["max_drawdown_pct"] <= 10,
    }
    for label, passed in checks.items():
        print(f"{'OK' if passed else 'FALHOU'} | {label}")
    print("APROVADO PARA 4 SEMANAS DE SIMULAÇÃO" if all(checks.values()) else "NÃO APROVADO PELO BACKTEST")
    print(f"Resultados em {out_dir}")


def diagnose(args) -> None:
    rows = []
    for sample in ("total", "primeiros_70", "ultimos_30"):
        trades = pd.read_csv(args.trades_dir / f"trades_{sample}.csv")
        # Conserva quantidade, nível de saída e denominador R de cada operação original.
        # O preço da abertura já estava gravado com slippage de compra no CSV.
        entry_reference = trades["entry"] / (1 + SLIPPAGE)
        quantity = trades["position_usdt"] / (trades["entry"] * (1 + FEE))
        trades["gross_r"] = quantity * (trades["exit_reference"] - entry_reference) / trades["risk_usdt"]
        stop_pct = 100 * (trades["entry"] - trades["stop"]) / trades["entry"]
        trades["stop_band"] = pd.cut(
            stop_pct, [0, 0.75, 1, 1.25, float("inf")], right=False,
            labels=["<0,75%", "0,75–<1,00%", "1,00–<1,25%", "≥1,25%"],
        )
        groups = [("total", "todas", trades)]
        for column in ("exit_reason", "stop_band"):
            groups.extend((column, name, group) for name, group in trades.groupby(column, observed=True))
        for dimension, name, group in groups:
            net, gross = group["result_r"], group["gross_r"]
            rows.append({
                "sample": sample, "dimension": dimension, "group": name, "trades": len(group),
                "net_r_total": net.sum(), "gross_r_total": gross.sum(),
                "net_r_mean": net.mean(), "gross_r_mean": gross.mean(), "cost_r_mean": (gross - net).mean(),
            })
    results = pd.DataFrame(rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(args.output, index=False)
    print(results.to_string(index=False, float_format=lambda value: f"{value:.4f}"))


def save_state(path: Path, account: Account, last_bar: str, outbox: list[dict]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"account": asdict(account), "last_bar": last_bar, "outbox": outbox}))
    temporary.replace(path)


def live_cycle(args, telegram) -> pd.Timestamp:
    now = pd.Timestamp.now(tz="UTC")
    cutoff = (now - PUBLICATION_DELAY).floor(STEP)
    newest = cutoff - STEP
    if args.state.exists():
        state = json.loads(args.state.read_text())
        account = Account(**state["account"])
        if account.position is not None:
            account.position = Position(**account.position)
        last_bar = state["last_bar"]
        start = pd.Timestamp(last_bar) + STEP
        outbox = state["outbox"]
    else:
        account, last_bar, start, outbox = Account(args.capital), None, newest, []

    if start <= newest:
        bars = market_bars(start, cutoff)
        for bar in bars.itertuples():
            confirmed = bar.Index + STEP
            rejected_before = account.skipped_minimum
            trade = account.process(bar, min_notional=args.min_notional)
            prefix = f"BTC/USDT 15m | SIMULAÇÃO | vela fechada em {confirmed}"
            if account.skipped_minimum > rejected_before:
                outbox.append({"buy": False, "at": confirmed.isoformat(), "text": (
                    f"{prefix}\nCOMPRA DESCARTADA | valor abaixo do mínimo na abertura ou no stop."
                )})
            if trade:
                outbox.append({"buy": False, "at": confirmed.isoformat(), "text": (
                    f"{prefix}\nSAÍDA POR {trade['exit_reason'].upper()} | "
                    f"preço de referência {trade['exit_reference']:.2f} USDT | "
                    f"PnL simulado {trade['pnl_usdt']:+.4f} USDT ({trade['result_r']:+.2f}R)"
                )})
            if bar.signal and bar.Index == newest and pd.Timestamp.now(tz="UTC") < cutoff + STEP:
                indicative = Position.at_open(confirmed, bar.close, bar.stop_distance, account.capital)
                if indicative.meets_minimum(args.min_notional) and account.queue(bar):
                    outbox.append({"buy": True, "at": confirmed.isoformat(), "text": (
                        f"{prefix}\nCOMPRA | posição indicativa {indicative.budget:.4f} USDT | "
                        f"referência {indicative.entry:.2f} | stop {indicative.stop:.2f} | "
                        f"alvo {indicative.target:.2f} | prazo 8 h. "
                        "A abertura seguinte define os valores da simulação.\n"
                        f"Ignore o sinal se o preço subir mais de 0,15% sobre o fechamento do sinal "
                        f"({bar.close:.2f} USDT), isto é, acima de {bar.close * (1 + MAX_CHASE):.2f} USDT."
                    )})
            last_bar = bar.Index.isoformat()
        save_state(args.state, account, last_bar, outbox)
        log.info("Processado até %s | patrimônio simulado %.4f USDT", cutoff, account.equity(bars.iloc[-1]["close"]))

    while outbox:
        alert = outbox[0]
        if alert["buy"] and pd.Timestamp.now(tz="UTC") >= pd.Timestamp(alert["at"]) + STEP:
            log.info("Recomendação de compra expirada em %s", alert["at"])
        elif telegram is None:
            print(alert["text"], flush=True)
        else:
            telegram.send_message(alert["text"])
            log.info("Telegram entregue para o evento de %s", alert["at"])
        outbox.pop(0)
        save_state(args.state, account, last_bar, outbox)
    return cutoff


def live(args) -> None:
    telegram = None
    if args.telegram:
        from dotenv import load_dotenv

        from crypto_lab.paper.telegram import TelegramClient

        load_dotenv(ROOT / ".env")
        telegram = TelegramClient.from_env()
        if telegram is None:
            raise ValueError("Configure TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID para usar --telegram.")

    args.state.parent.mkdir(parents=True, exist_ok=True)
    with args.state.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Já existe uma instância usando este arquivo de estado.") from exc
        while True:
            try:
                cutoff = live_cycle(args, telegram)
            except (RuntimeError, ValueError, OSError) as exc:
                if args.once:
                    raise
                log.warning("Ciclo incompleto, nova tentativa em até 20 s: %s", exc)
                time.sleep(20)
                continue
            if args.once:
                return
            next_check = cutoff + STEP + PUBLICATION_DELAY
            time.sleep(max(0, (next_check - pd.Timestamp.now(tz="UTC")).total_seconds()))


def positive_capital(value: str) -> float:
    capital = float(value)
    if not math.isfinite(capital) or capital <= 0:
        raise argparse.ArgumentTypeError("Capital deve ser finito e positivo.")
    return capital


def nonnegative_amount(value: str) -> float:
    amount = float(value)
    if not math.isfinite(amount) or amount < 0:
        raise argparse.ArgumentTypeError("O valor deve ser finito e não negativo.")
    return amount


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    historical = sub.add_parser("backtest")
    historical.add_argument("--start", default="2025-01-01")
    historical.add_argument("--end", help="último dia UTC incluído; padrão: ontem")
    historical.add_argument("--capital", type=positive_capital, default=10_000)
    historical.add_argument("--setup", choices=("15m", "1h"), default="15m")
    historical.add_argument("--min-notional", type=nonnegative_amount, default=MIN_NOTIONAL)
    historical.add_argument("--out-dir", type=Path)
    historical.add_argument("--cache-dir", type=Path, default=OUTPUT / "cache")
    data_mode = historical.add_mutually_exclusive_group()
    data_mode.add_argument("--refresh", action="store_true")
    data_mode.add_argument("--offline", action="store_true")
    historical.set_defaults(run=backtest)

    diagnostics = sub.add_parser("diagnose")
    diagnostics.add_argument("--trades-dir", type=Path, default=OUTPUT)
    diagnostics.add_argument("--output", type=Path, default=OUTPUT / "diagnostico_custos.csv")
    diagnostics.set_defaults(run=diagnose)

    advisory = sub.add_parser("live")
    advisory.add_argument("--capital", type=positive_capital, required=True, help="capital inicial em USDT de um estado novo")
    advisory.add_argument("--min-notional", type=positive_capital, default=MIN_NOTIONAL)
    advisory.add_argument("--state", type=Path, default=STATE)
    advisory.add_argument("--once", action="store_true")
    advisory.add_argument("--telegram", action="store_true")
    advisory.set_defaults(run=live)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        args.run(args)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    except KeyboardInterrupt:
        parser.exit(130)


if __name__ == "__main__":
    main()
