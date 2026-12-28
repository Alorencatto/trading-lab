"""Reversão v1. Somente pesquisa e simulação spot local, sem broker."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from crypto_lab.engine import FEE, SLIPPAGE, run_backtest
from crypto_lab.research.reversal import BTC, WEIGHT, signals

LEDGER = "reversal_v1.jsonl"
LEDGER_V3 = "reversal_v3.jsonl"
LEDGER_V4_20D = "reversal_v4_20d.jsonl"
PROSPECTIVE_START = "2026-12-28"
MIN_NOTIONAL_USDT = 5.0
BTC_STEP = 0.00001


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

def _floor_step(qty: float, step: float | None) -> float:
    if not step or step <= 0:
        return float(qty)
    return math.floor(qty / step) * step


def _delay_minutes(candle: str, now: pd.Timestamp) -> float:
    close_ts = pd.Timestamp(candle, tz="UTC") + pd.Timedelta(days=1)
    return round(max((now.tz_convert("UTC") - close_ts).total_seconds() / 60.0, 0.0), 2)


def snapshot_v3_prospective(core: dict[str, pd.DataFrame]) -> dict:
    """Sinal da última vela fechada da Reversão V3 (BTC RSI-2, filtro SMA100)."""
    from crypto_lab.research.reversal_v3 import snapshot as v3_snapshot

    snap = v3_snapshot(core)
    snap["candle"] = str(core[BTC].index[-1].date())
    snap["variant"] = "v3"
    snap["prospective_start"] = PROSPECTIVE_START
    return snap


def snapshot_v4_20d_prospective(core: dict[str, pd.DataFrame]) -> dict:
    """Sinal da última vela fechada da Reversão V4 20d (lookback=20, top-1)."""
    from crypto_lab.research.reversal_v4 import features, portfolio

    inputs = features(core, lookback=20)
    weights, events = portfolio(inputs)
    event = events.iloc[-1]
    last_w = weights.iloc[-1]
    active = {s: float(w) for s, w in last_w.items() if float(w) > 1e-9}
    asset = next(iter(active.keys()), None)
    return {
        "variant": "v4_20d",
        "prospective_start": PROSPECTIVE_START,
        "candle": str(weights.index[-1].date()),
        "action": str(event.action),
        "asset": asset,
        "target": float(last_w.sum()),
        "stop": float(event.stop) if pd.notna(event.stop) else None,
        "breadth": int(inputs[BTC].breadth.iloc[-1]),
    }


def record_paper_v3(
    path: Path,
    signal: dict,
    price: float,
    now: pd.Timestamp,
    initial_capital: float = 15.0,
    lot_step: float = BTC_STEP,
) -> dict:
    """Ledger prospectivo da Reversão V3 (BTC/USDT), uma marcação por vela fechada."""
    expected_candle = str((now.tz_convert("UTC").normalize() - pd.Timedelta(days=1)).date())
    if signal["candle"] != expected_candle:
        raise ValueError("Vela de reversão V3 desatualizada.")
    if not math.isfinite(price) or price <= 0:
        raise ValueError("Preço inválido para reversão V3.")
    target = float(signal["target"])
    if not (0.0 <= target <= 1.0):
        raise ValueError("Alvo inválido para reversão V3.")

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as stream:
        import fcntl

        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        lines = stream.readlines()
        prev = json.loads(lines[-1]) if lines else None
        if prev and prev["candle"] >= signal["candle"]:
            if prev["candle"] != signal["candle"] or abs(prev["target"] - target) > 1e-9:
                raise ValueError("Conflito com sinal V3 já registrado.")
            return prev

        cash, qty = (float(prev["cash"]), float(prev["qty"])) if prev else (float(initial_capital), 0.0)
        side = "HOLD"
        if target > 1e-9 and qty <= 1e-12 and signal.get("action") != "Entrada":
            side = "WAIT_NEW_ENTRY"
        elif target > 1e-9 and qty <= 1e-12:
            amount = cash * target
            raw_qty = amount / (price * (1 + SLIPPAGE) * (1 + FEE))
            buy_qty = _floor_step(raw_qty, lot_step)
            gross = buy_qty * price * (1 + SLIPPAGE)
            total_cost = gross * (1 + FEE)
            if gross >= MIN_NOTIONAL_USDT and total_cost <= cash + 1e-9:
                qty = buy_qty
                cash = max(cash - total_cost, 0.0)
                side = "BUY"
            else:
                side = "SKIP_MIN"
        elif target <= 1e-9 and qty > 1e-12:
            gross = qty * price * (1 - SLIPPAGE)
            if gross >= MIN_NOTIONAL_USDT:
                cash += gross * (1 - FEE)
                qty = 0.0
                side = "SELL"
            else:
                side = "SKIP_MIN"

        row = {
            "variant": "v3",
            "prospective_start": PROSPECTIVE_START,
            "is_prospective": signal["candle"] >= PROSPECTIVE_START,
            "candle": signal["candle"],
            "observed": now.isoformat(),
            "delay_minutes": _delay_minutes(signal["candle"], now),
            "symbol": BTC,
            "price": float(price),
            "action": signal.get("action"),
            "target": target,
            "side": side,
            "cash": round(cash, 8),
            "qty": round(qty, 8),
            "equity": round(cash + qty * price, 8),
        }
        stream.write(json.dumps(row, allow_nan=False) + "\n")
        return row


def record_paper_v4_20d(
    path: Path,
    signal: dict,
    prices: dict[str, float],
    now: pd.Timestamp,
    initial_capital: float = 15.0,
) -> dict:
    """Ledger prospectivo da Reversão V4 20d (top-1 multiativo), uma marcação por vela fechada."""
    expected_candle = str((now.tz_convert("UTC").normalize() - pd.Timedelta(days=1)).date())
    if signal["candle"] != expected_candle:
        raise ValueError("Vela de reversão V4 20d desatualizada.")
    target = float(signal["target"])
    target_asset = signal.get("asset")
    if not (0.0 <= target <= 1.0):
        raise ValueError("Alvo inválido para reversão V4 20d.")
    if target > 1e-9 and (not target_asset or target_asset not in prices):
        raise ValueError("Ativo ou preço ausente para reversão V4 20d.")
    for sym, px in prices.items():
        if not math.isfinite(px) or px <= 0:
            raise ValueError(f"Preço inválido para {sym} na reversão V4 20d.")

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as stream:
        import fcntl

        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        lines = stream.readlines()
        prev = json.loads(lines[-1]) if lines else None
        if prev and prev["candle"] >= signal["candle"]:
            if (
                prev["candle"] != signal["candle"]
                or abs(prev["target"] - target) > 1e-9
                or prev.get("target_asset") != target_asset
            ):
                raise ValueError("Conflito com sinal V4 20d já registrado.")
            return prev

        cash = float(prev["cash"]) if prev else float(initial_capital)
        held_asset = prev.get("held_asset") if prev else None
        qty = float(prev["qty"]) if prev else 0.0
        side = "HOLD"

        if held_asset and qty > 1e-12 and (target <= 1e-9 or held_asset != target_asset):
            sell_px = float(prices[held_asset])
            gross = qty * sell_px * (1 - SLIPPAGE)
            if gross >= MIN_NOTIONAL_USDT:
                cash += gross * (1 - FEE)
                qty = 0.0
                held_asset = None
                side = "SELL"
            else:
                side = "SKIP_MIN"

        if target > 1e-9 and qty <= 1e-12:
            if signal.get("action") != "Entrada":
                side = "WAIT_NEW_ENTRY" if side == "HOLD" else side
            else:
                buy_px = float(prices[target_asset])
                amount = cash * target
                gross = amount / (1 + FEE)
                if gross >= MIN_NOTIONAL_USDT:
                    qty = amount / (buy_px * (1 + SLIPPAGE) * (1 + FEE))
                    cash = max(cash - amount, 0.0)
                    held_asset = target_asset
                    side = "BUY" if side == "HOLD" else "ROTATE"
                else:
                    side = "SKIP_MIN"

        mark_px = float(prices[held_asset]) if held_asset and held_asset in prices else 0.0
        equity = cash + qty * mark_px
        row = {
            "variant": "v4_20d",
            "prospective_start": PROSPECTIVE_START,
            "is_prospective": signal["candle"] >= PROSPECTIVE_START,
            "candle": signal["candle"],
            "observed": now.isoformat(),
            "delay_minutes": _delay_minutes(signal["candle"], now),
            "target_asset": target_asset,
            "held_asset": held_asset,
            "price": mark_px if held_asset else (float(prices[target_asset]) if target_asset else float(prices[BTC])),
            "action": signal.get("action"),
            "target": target,
            "side": side,
            "cash": round(cash, 8),
            "qty": round(qty, 8),
            "equity": round(equity, 8),
        }
        stream.write(json.dumps(row, allow_nan=False) + "\n")
        return row
