"""Sinal e simulação long-only do pullback BTC/USDT spot."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

SYMBOL = "BTC/USDT"
STEP = pd.Timedelta(minutes=15)
FEE = 0.001
SLIPPAGE = 0.0002
ROUND_TRIP = 2 * (FEE + SLIPPAGE)
RISK = 0.005
MAX_ENTRIES = 4
DAILY_STOP_R = -3
MIN_NOTIONAL = 5.0
MAX_CHASE = 0.0015
TRADE_COLUMNS = [
    "entry_at", "entry", "stop", "target", "position_usdt", "risk_usdt",
    "exit_bar_open", "exit_confirmed_at", "exit_reference", "exit_reason", "pnl_usdt", "result_r",
]


@dataclass(frozen=True)
class Setup:
    execution: str
    context: str
    min_stop: float
    max_stop: float
    max_bars: int

    @property
    def step(self) -> pd.Timedelta:
        return pd.Timedelta(self.execution)


SETUP_15M = Setup("15m", "1h", 0.005, 0.015, 32)
SETUP_1H = Setup("1h", "4h", 0.0075, 0.025, 24)


def require_coverage(
    bars: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, step: pd.Timedelta,
    *, known_halt: pd.Timestamp | None = None,
) -> pd.DataFrame:
    bars = bars.loc[(bars.index >= start) & (bars.index + step <= end)]
    expected = pd.date_range(start, end - step, freq=step)
    if known_halt is not None and known_halt not in bars.index:
        expected = expected.drop(known_halt, errors="ignore")
    if not bars.index.equals(expected):
        missing = expected.difference(bars.index)
        raise ValueError(f"Cobertura irregular de {step}: {len(missing)} velas ausentes; primeiras: {list(missing[:3])}")
    prices = bars[["open", "high", "low", "close"]]
    if not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any():
        raise ValueError(f"Preço inválido nas velas de {step}.")
    return bars


def ema(values: pd.Series, span: int) -> pd.Series:
    return values.ewm(span=span, adjust=False, min_periods=span).mean()


def wilder(values: pd.Series, period: int = 14) -> pd.Series:
    """Semente pela média simples, seguida da suavização de Wilder."""
    values = values.dropna()
    seed = values.rolling(period).mean().iloc[period - 1:period]
    return pd.concat([seed, values.iloc[period:]]).ewm(alpha=1 / period, adjust=False).mean()


def known_at_close(
    condition: pd.Series, step: pd.Timedelta, fast_index: pd.DatetimeIndex, fast_step: pd.Timedelta = STEP,
) -> pd.Series:
    closed = condition.set_axis(condition.index + step)
    return closed.reindex(fast_index + fast_step, method="ffill", fill_value=False).set_axis(fast_index)


def signal_bars(
    fast: pd.DataFrame, context: pd.DataFrame, daily: pd.DataFrame, setup: Setup = SETUP_15M,
) -> pd.DataFrame:
    close = fast["close"]
    avg = ema(close, 20)
    delta = close.diff()
    gain = wilder(delta.clip(lower=0)).reindex(close.index)
    loss = wilder(-delta.clip(upper=0)).reindex(close.index)
    rsi = (100 * gain / (gain + loss)).mask((gain == 0) & (loss == 0), 50)
    true_range = pd.concat([
        fast["high"] - fast["low"],
        (fast["high"] - close.shift()).abs(),
        (fast["low"] - close.shift()).abs(),
    ], axis=1).max(axis=1)
    distance = 1.5 * wilder(true_range).reindex(close.index)
    touched = ((fast["low"] <= avg) & avg.notna()).shift(1).rolling(3).max().eq(1)
    trend_close, dclose = context["close"], daily["close"]
    signal = (
        known_at_close(dclose > ema(dclose, 50), pd.Timedelta(days=1), fast.index, setup.step)
        & known_at_close(ema(trend_close, 20) > ema(trend_close, 50),
                         pd.Timedelta(setup.context), fast.index, setup.step)
        & touched & (close > avg) & (close > fast["high"].shift())
        & rsi.between(45, 70) & (distance / close).between(setup.min_stop, setup.max_stop)
        & (fast["volume"] > 0)
    )
    return fast.assign(stop_distance=distance, signal=signal)


@dataclass
class Position:
    entry_at: str
    entry: float
    stop: float
    target: float
    budget: float
    quantity: float
    risk_usdt: float

    @classmethod
    def at_open(
        cls,
        timestamp: pd.Timestamp,
        price: float,
        distance: float,
        capital: float,
        *,
        fee: float = FEE,
        slippage: float = SLIPPAGE,
    ) -> Position:
        entry = price * (1 + slippage)
        round_trip = 2 * (fee + slippage)
        risk_fraction = distance / entry + round_trip
        budget = min(capital * RISK / risk_fraction, capital)
        return cls(timestamp.isoformat(), entry, entry - distance, entry + 2 * distance,
                   budget, budget / (entry * (1 + fee)), budget * risk_fraction)

    def proceeds(self, price: float, *, fee: float = FEE, slippage: float = SLIPPAGE) -> float:
        return self.quantity * price * (1 - slippage) * (1 - fee)

    def meets_minimum(self, min_notional: float) -> bool:
        entry_notional = self.quantity * self.entry
        stop_notional = self.quantity * self.stop * (1 - SLIPPAGE)
        return min(entry_notional, stop_notional) >= min_notional

    def exit_on(self, bar, setup: Setup = SETUP_15M) -> tuple[str, float, pd.Timestamp] | None:
        if bar.low <= self.stop:
            return "stop", min(self.stop, bar.open), bar.Index
        if bar.high >= self.target:
            return "alvo", self.target, bar.Index
        if bar.Index + setup.step - pd.Timestamp(self.entry_at) >= setup.max_bars * setup.step:
            return "tempo", bar.close, bar.Index + setup.step
        return None


@dataclass
class Account:
    capital: float
    position: Position | None = None
    pending_distance: float | None = None
    day: str = ""
    entries: int = 0
    realized_r: float = 0.0
    halted: bool = False
    skipped_minimum: int = 0

    def roll_day(self, timestamp: pd.Timestamp) -> None:
        day = timestamp.date().isoformat()
        if day != self.day:
            self.day, self.entries, self.realized_r, self.halted = day, 0, 0.0, False

    def can_enter(self, timestamp: pd.Timestamp) -> bool:
        self.roll_day(timestamp)
        return self.position is None and not self.halted and self.entries < MAX_ENTRIES

    def process(
        self,
        bar,
        setup: Setup = SETUP_15M,
        min_notional: float = MIN_NOTIONAL,
        *,
        fee: float = FEE,
        slippage: float = SLIPPAGE,
    ) -> dict | None:
        if getattr(bar, "volume", 1) == 0:
            self.pending_distance = None
            return None
        if self.pending_distance is not None:
            if self.can_enter(bar.Index):
                candidate = Position.at_open(
                    bar.Index, bar.open, self.pending_distance, self.capital, fee=fee, slippage=slippage
                )
                if candidate.meets_minimum(min_notional):
                    self.position = candidate
                    self.entries += 1
                else:
                    self.skipped_minimum += 1
            self.pending_distance = None

        position = self.position
        if position is None:
            return None
        exit_info = position.exit_on(bar, setup)
        if exit_info is None:
            return None
        reason, price, timestamp = exit_info
        pnl = position.proceeds(price, fee=fee, slippage=slippage) - position.budget
        result_r = pnl / position.risk_usdt
        self.roll_day(timestamp)
        self.realized_r += result_r
        self.halted |= self.realized_r <= DAILY_STOP_R
        self.capital += pnl
        self.position = None
        return {
            "entry_at": position.entry_at, "entry": position.entry, "stop": position.stop,
            "target": position.target, "position_usdt": position.budget, "risk_usdt": position.risk_usdt,
            "exit_bar_open": bar.Index.isoformat(), "exit_confirmed_at": (bar.Index + setup.step).isoformat(),
            "exit_reference": price, "exit_reason": reason, "pnl_usdt": pnl, "result_r": result_r,
        }

    def queue(self, bar, setup: Setup = SETUP_15M) -> bool:
        if bar.signal and self.can_enter(bar.Index + setup.step):
            self.pending_distance = bar.stop_distance
            return True
        return False

    def equity(self, close: float, *, fee: float = FEE, slippage: float = SLIPPAGE) -> float:
        if self.position is None:
            return self.capital
        return self.capital - self.position.budget + self.position.proceeds(close, fee=fee, slippage=slippage)


def simulate(
    bars: pd.DataFrame,
    capital: float,
    setup: Setup = SETUP_15M,
    min_notional: float = MIN_NOTIONAL,
    *,
    fee: float = FEE,
    slippage: float = SLIPPAGE,
) -> tuple[dict, pd.DataFrame, pd.Series]:
    account = Account(capital)
    trades = []
    equity = [capital]
    for bar in bars.itertuples():
        trade = account.process(bar, setup, min_notional, fee=fee, slippage=slippage)
        if trade is not None:
            trades.append(trade)
        account.queue(bar, setup)
        equity.append(account.equity(bar.close, fee=fee, slippage=slippage))
    timestamps = (bars.index + setup.step).insert(0, bars.index[0])
    curve = pd.Series(equity, index=timestamps, name="equity")
    gains = sum(trade["pnl_usdt"] for trade in trades if trade["pnl_usdt"] > 0)
    losses = -sum(trade["pnl_usdt"] for trade in trades if trade["pnl_usdt"] < 0)
    profit_factor = gains / losses if losses else (float("inf") if gains else None)
    win_rate = (100.0 * sum(1 for t in trades if t["pnl_usdt"] > 0) / len(trades)) if trades else 0.0
    exp_usdt = (sum(t["pnl_usdt"] for t in trades) / len(trades)) if trades else 0.0
    exp_r = (sum(t["result_r"] for t in trades) / len(trades)) if trades else 0.0
    metrics = {
        "trades": len(trades), "skipped_minimum": account.skipped_minimum, "profit_factor": profit_factor,
        "win_rate_pct": round(win_rate, 2),
        "expectancy_usdt": round(exp_usdt, 4),
        "expectancy_r": round(exp_r, 4),
        "return_pct": 100 * (curve.iloc[-1] / capital - 1),
        "max_drawdown_pct": 100 * (1 - curve / curve.cummax()).max(),
        "open_position": account.position is not None,
    }
    return metrics, pd.DataFrame(trades, columns=TRADE_COLUMNS), curve
