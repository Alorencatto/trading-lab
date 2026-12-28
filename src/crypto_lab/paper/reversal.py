"""Reversão v1. Somente pesquisa e simulação spot local, sem broker."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from crypto_lab.engine import FEE, SLIPPAGE, run_backtest
from crypto_lab.research.reversal import BTC, WEIGHT, signals

LEDGER = "reversal_v1.jsonl"


def evaluate(core, capital, variant="v1"):
    """Compara períodos separados, inicializados em caixa, com custos nos dois lados."""
    frame = signals(core, variant)
    last = frame.iloc[-1]
    summary = {
        key: (None if pd.isna(value) else value)
        for key, value in last.to_dict().items()
    }
    summary["candle"] = str(frame.index[-1].date())
    summary["next_resistance"] = float(core[BTC].high.tail(5).max())
    summary["next_volume"] = float(core[BTC].volume.tail(20).median())
    summary["next_drawdown"] = float(
        (core[BTC].close / core[BTC].close.rolling(60).max() - 1).tail(10).min()
    )
    entries = frame.index[frame.action == "Entrada"]
    summary["last_entry"] = str(entries[-1].date()) if len(entries) else None
    if len(entries):
        event = frame.loc[entries[-1]]
        summary["entry_context"] = {
            "close": float(event.close),
            "high5": float(event.resistance),
            "drawdown": float(event.drawdown),
            "breadth": int(event.breadth),
            "volume_ratio": float(event.volume / event.median_volume),
        }
    summary["periods"] = []
    prices = {BTC: core[BTC]}
    targets = frame[["target"]].rename(columns={"target": BTC})
    hold = pd.DataFrame(1.0, index=frame.index, columns=[BTC])
    for begin, finish in [
        (frame.index[70], pd.Timestamp("2024-12-31", tz="UTC")),
        (max(frame.index[70], pd.Timestamp("2025-01-01", tz="UTC")), frame.index[-1]),
    ]:
        finish = min(finish, frame.index[-1])
        if begin > finish:
            continue

        def simulate(weights, multiplier=1, start=begin, end=finish):
            return run_backtest(
                prices,
                weights,
                start=str(start.date()),
                end=str(end.date()),
                initial_capital=capital,
                fee=FEE * multiplier,
                slippage=SLIPPAGE * multiplier,
            )

        base = simulate(targets)
        closed = base.trades[base.trades.status == "closed"]
        summary["periods"].append(
            {
                "start": str(begin.date()),
                "end": str(finish.date()),
                "return_pct": base.metrics["total_return_pct"],
                "drawdown_pct": base.metrics["max_drawdown_pct"],
                "closed": len(closed),
                "open": len(base.trades) > len(closed),
                "double_pct": simulate(targets, 2).metrics["total_return_pct"],
                "btc_pct": simulate(hold).metrics["total_return_pct"],
                "half_btc_pct": simulate(hold * WEIGHT).metrics["total_return_pct"],
                "cash_pct": 0.0,
            }
        )
    return summary


def read_paper(path):
    if not path.exists():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    return json.loads(lines[-1]) if lines else None


def record_paper(path: Path, signal, price, now):
    """Uma marcação por vela, com a cotação pública observada no ciclo diário."""
    if signal["candle"] != str(
        (now.tz_convert("UTC").normalize() - pd.Timedelta(days=1)).date()
    ):
        raise ValueError("Vela de reversão desatualizada.")
    if not math.isfinite(price) or price <= 0 or signal["target"] not in (0.0, WEIGHT):
        raise ValueError("Preço ou alvo inválido.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as stream:
        import fcntl

        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        lines = stream.readlines()
        prev = json.loads(lines[-1]) if lines else None
        if prev and prev["candle"] >= signal["candle"]:
            if prev["candle"] != signal["candle"] or prev["target"] != signal["target"]:
                raise ValueError("Conflito com sinal já registrado.")
            return prev
        cash, qty = (prev["cash"], prev["qty"]) if prev else (15.0, 0.0)
        side = "HOLD"
        if signal["target"] and not qty and signal["action"] != "Entrada":
            side = "WAIT_NEW_ENTRY"
        elif signal["target"] and not qty:
            amount = cash * WEIGHT
            if amount / (1 + FEE) >= 5:
                qty = amount / (price * (1 + SLIPPAGE) * (1 + FEE))
                cash -= amount
                side = "BUY"
            else:
                side = "SKIP_MIN"
        elif not signal["target"] and qty:
            if qty * price * (1 - SLIPPAGE) >= 5:
                cash += qty * price * (1 - SLIPPAGE) * (1 - FEE)
                qty = 0.0
                side = "SELL"
            else:
                side = "SKIP_MIN"
        row = {
            "candle": signal["candle"],
            "observed": now.isoformat(),
            "price": price,
            "target": signal["target"],
            "side": side,
            "cash": cash,
            "qty": qty,
            "equity": cash + qty * price,
        }
        stream.write(json.dumps(row, allow_nan=False) + "\n")
        return row
