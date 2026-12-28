"""V5 local. Decisões ao fechar o dia UTC e simulação a partir da próxima abertura."""

from __future__ import annotations

EXPERIMENT_STATUS = "ARCHIVED_EXPERIMENT"  # V5 ficou atrás de V3/V4 no histórico completo; mantida só como estudo.

from dataclasses import dataclass
from decimal import Decimal
from math import isfinite

import numpy as np
import pandas as pd

from crypto_lab.engine import FEE, SLIPPAGE, max_drawdown
from crypto_lab.research.reversal_v3 import BTC, V3_WINDOW, candidate
from crypto_lab.research.reversal_v4 import UNIVERSE, features, portfolio

# Hipóteses de simulação, não uma cópia dos filtros históricos da corretora.
STEPS = {BTC: 0.00001, "ETH/USDT": 0.0001, "BNB/USDT": 0.001}
MINIMUM = 5.0
BUDGETS = (0.25, 0.20, 0.30)
START = "2021-07-20"


@dataclass
class History:
    dates: pd.DatetimeIndex
    opens: dict
    closes: dict
    risks: dict
    events: dict
    breadth: np.ndarray


def risk_frame(d):
    """Risco histórico diário por ativo. Cauda de perdas em janela de até 180 dias."""
    c = d.close
    ret = c.pct_change(fill_method=None)
    window = ret.rolling(180, min_periods=100)
    result = pd.DataFrame(index=c.index)
    result["vol"] = ret.rolling(20).std() * np.sqrt(365)
    std = c.rolling(20).std()
    result["z"] = (c - c.rolling(20).mean()) / std.where(std > 0)
    for k in (95, 99):
        result[f"var{k}"] = (-window.quantile(1 - k / 100)).clip(lower=0)

        def tail(x, level=k):
            n = max(1, int(np.ceil(len(x) * (100 - level) / 100)))
            return max(0.0, -np.partition(x, n - 1)[:n].mean())

        result[f"es{k}"] = window.apply(tail, raw=True)
    return result


def prepare(core):
    inputs = features(core, 20)
    _, v4 = portfolio(inputs)
    v3 = candidate(core, "rsi", V3_WINDOW)
    v3["asset"] = BTC
    risks = {}
    for s in UNIVERSE:
        d = core[s]
        if (
            not np.isfinite(d[["open", "close", "high", "low", "volume"]]).all().all()
            or (d[["open", "close", "high", "low"]] <= 0).any().any()
        ):
            raise ValueError(f"Velas inválidas em {s}")
        risks[s] = risk_frame(d).to_dict("records")
    return History(
        core[BTC].index,
        {s: core[s].open.to_numpy() for s in UNIVERSE},
        {s: core[s].close.to_numpy() for s in UNIVERSE},
        risks,
        {
            "V3": v3[["asset", "action"]].to_dict("records"),
            "V4 20d": v4[["asset", "action"]].to_dict("records"),
        },
        inputs[BTC].breadth.to_numpy(),
    )


def size(risk, budget, use_z=True):
    """Teto de 50%, ES99 diário de 6% do capital e perda de 8% sob choque de 15%."""
    if not all(isfinite(risk[k]) for k in ("es99", "vol")) or risk["vol"] <= 0:
        return 0.0
    cap = min(0.5, budget / risk["vol"], 0.06 / max(risk["es99"], 1e-12), 0.08 / 0.15)
    if use_z and not risk["z"] <= -0.5:
        cap *= 0.8
    return cap


def options(h, i, mode, budget):
    # Não entra atrasado em posição aberta por outro modelo.
    entries = {
        key: e[i]["asset"] for key, e in h.events.items() if e[i]["action"] == "Entrada"
    }
    priority = ("V4 20d", "V3") if h.breadth[i] == 3 else ("V3", "V4 20d")
    if mode in h.events:
        priority = (mode,)
    elif mode not in ("V5", "sem_z", "fixo"):
        raise ValueError(mode)
    seen = set()
    for key in priority:
        s = entries.get(key)
        if not s or s in seen:
            continue
        seen.add(s)
        source = (
            "Ambos"
            if len(priority) == 2 and list(entries.values()).count(s) == 2
            else key
        )
        w = (
            0.5
            if mode in h.events or mode == "fixo"
            else size(h.risks[s][i], budget, mode == "V5")
        )
        yield {"asset": s, "owner": key, "source": source, "weight": w}


def lot(cash, w, price, s, slip):
    # 0.075 / 0.0001 em ponto flutuante pode perder um lote inteiro.
    step = Decimal(str(STEPS[s]))
    unit = Decimal(str(price)) * step
    lots = (Decimal(str(cash)) * Decimal(str(w))) // unit
    notional = lots * unit * (1 + Decimal(str(slip)))
    return float(lots * step) if notional >= MINIMUM else 0.0


@dataclass
class Replay:
    daily: pd.DataFrame
    trades: pd.DataFrame
    skips: list
    metrics: dict


def replay(
    h,
    start,
    end,
    capital=15.0,
    *,
    mode="V5",
    budgets=None,
    default=0.25,
    costs=1.0,
    execution=None,
):
    """Um saldo de caixa. Débito de taxas e slippage separado da variação do preço."""
    if not isfinite(capital) or capital <= 0:
        raise ValueError("Capital inválido")
    idx = h.dates
    positions = np.flatnonzero(
        (idx >= pd.Timestamp(start, tz="UTC")) & (idx <= pd.Timestamp(end, tz="UTC"))
    )
    if not len(positions) or positions[0] < 1:
        raise ValueError("Histórico anterior necessário")
    cash = capital
    fee, slip = FEE * costs, SLIPPAGE * costs
    prices = h.opens if execution is None else execution
    position = None
    fills = []
    skips = []
    curve = []
    pending = False
    for i in positions:
        j = i - 1
        date = idx[i]
        budget = (budgets or {}).get(idx[j].year, default)
        if position is not None:
            event = h.events[position["owner"]][j]
            if event["action"].startswith("Saída") or pending:
                s = position["asset"]
                p = prices[s][i]
                q = position["qty"]
                sell = q * p * (1 - slip)
                if sell < MINIMUM:
                    pending = True
                    skips.append((date, s, "saída abaixo do mínimo"))
                else:
                    cash += sell * (1 - fee)
                    position["fees"] += sell * fee
                    position["slippage"] += q * p * slip
                    gross = q * (p - position["entry_price"])
                    fills.append(
                        {
                            **position,
                            "exit": date,
                            "exit_price": p,
                            "gross": gross,
                            "net": gross - position["fees"] - position["slippage"],
                            "reason": "saída adiada" if pending else event["action"],
                            "status": "fechada",
                        }
                    )
                    position = None
                    pending = False
        else:
            for plan in options(h, j, mode, budget):
                s = plan["asset"]
                p = prices[s][i]
                q = lot(cash, plan["weight"], p, s, slip)
                if not q:
                    skips.append((date, s, "risco ou lote abaixo do mínimo"))
                    continue
                buy = q * p * (1 + slip)
                position = {
                    **plan,
                    "signal": idx[j],
                    "entry": date,
                    "entry_price": p,
                    "qty": q,
                    "fees": buy * fee,
                    "slippage": q * p * slip,
                    "z": h.risks[s][j]["z"],
                    "budget": budget,
                }
                cash -= buy * (1 + fee)
                break
        asset = position["asset"] if position else None
        value = h.closes[asset][i] * position["qty"] if position else 0.0
        curve.append(
            (date, cash + value, cash, asset, value / (cash + value), budget, pending)
        )
    if position:
        gross = position["qty"] * (h.closes[asset][i] - position["entry_price"])
        fills.append(
            {
                **position,
                "exit": pd.NaT,
                "exit_price": np.nan,
                "gross": gross,
                "net": gross - position["fees"] - position["slippage"],
                "reason": "marcação",
                "status": "aberta",
            }
        )
    daily = pd.DataFrame(
        curve,
        columns=["date", "equity", "cash", "asset", "weight", "budget", "pending"],
    ).set_index("date")
    equity = daily.equity
    net = sum(t["net"] for t in fills)
    if not np.isclose(capital + net, equity.iloc[-1], atol=1e-9, rtol=1e-10):
        raise ArithmeticError("Falha na conciliação do resultado")
    closed = [t for t in fills if t["status"] == "fechada"]
    metrics = {
        "return_pct": float(100 * (equity.iloc[-1] / capital - 1)),
        "dd_pct": float(100 * max_drawdown(equity, capital)),
        "final": float(equity.iloc[-1]),
        "closed": len(closed),
        "wins": sum(int(t["net"] > 0) for t in closed),
        "open": len(fills) - len(closed),
        "skipped": len(skips),
        "exposure_pct": float(daily.weight.mean() * 100),
        **{
            k: float(sum(x[k] for x in fills))
            for k in ("gross", "fees", "slippage", "net")
        },
    }
    return Replay(daily, pd.DataFrame(fills), skips, metrics)


def walk_forward(h, capital=15.0):
    """Treino expansivo. A meta congelada vale para sinais de janeiro a dezembro."""
    start = max(START, str(h.dates[min(200, len(h.dates) - 1)].date()))
    selections = {}
    rows = []
    for year in range(max(2023, h.dates[0].year + 2), h.dates[-1].year + 1):
        end = f"{year - 1}-12-31"
        if end <= start:
            continue
        scores = {}
        for b in BUDGETS:
            m = replay(h, start, end, capital, default=b).metrics
            scores[b] = m["return_pct"] + m["dd_pct"]
        choice = max(scores, key=scores.get)
        selections[year] = choice
        rows.append(
            {
                "year": year,
                "train_start": start,
                "train_end": end,
                "budget": choice,
                **{f"score_{int(b * 100)}": v for b, v in scores.items()},
            }
        )
    return selections, rows


def monte_carlo(equity, capital=15.0, paths=5000, horizon=365, block=14, seed=2026):
    """Bootstrap circular por blocos de retornos diários líquidos, mantendo dias em caixa."""
    returns = equity.pct_change(fill_method=None).to_numpy()
    returns[0] = equity.iloc[0] / capital - 1
    rng = np.random.default_rng(seed)
    starts = rng.integers(len(returns), size=(paths, (horizon + block - 1) // block))
    indices = (starts[:, :, None] + np.arange(block)).reshape(paths, -1)[
        :, :horizon
    ] % len(returns)
    nav = np.cumprod(1 + returns[indices], axis=1)
    worst = (nav / np.maximum.accumulate(np.maximum(nav, 1.0), axis=1) - 1).min(axis=1)
    result = nav[:, -1] - 1
    return {
        "paths": paths,
        "days": horizon,
        "block": block,
        "seed": seed,
        "p05_pct": float(100 * np.quantile(result, 0.05)),
        "median_pct": float(100 * np.median(result)),
        "p95_pct": float(100 * np.quantile(result, 0.95)),
        "loss_pct": float(100 * (result < 0).mean()),
        "dd05_pct": float(100 * np.quantile(worst, 0.05)),
    }


def stress_tests(capital, exposures):
    """Choques instantâneos sem supor execução do stop. Caixa em USDT constante."""
    scenarios = {
        "Queda de 10%": dict.fromkeys(UNIVERSE, -0.10),
        "Queda de 20%": dict.fromkeys(UNIVERSE, -0.20),
        "Queda de 30%": dict.fromkeys(UNIVERSE, -0.30),
        "BTC −10%, ETH −20%, BNB −25%": dict(zip(UNIVERSE, (-0.10, -0.20, -0.25))),
        "Alta de 15%": dict.fromkeys(UNIVERSE, 0.15),
    }
    if (
        not set(exposures) <= set(UNIVERSE)
        or any(not isfinite(x) or x < 0 for x in exposures.values())
        or sum(exposures.values()) > 1 + 1e-9
    ):
        raise ValueError("Exposição spot inválida")
    return {
        name: float(capital * sum(shocks[s] * w for s, w in exposures.items()))
        for name, shocks in scenarios.items()
    }


def snapshot(core, capital):
    """Estado da simulação e limites para o próximo ciclo. Não escreve em ledgers."""
    h = prepare(core)
    budgets, _ = walk_forward(h, capital)
    last = h.dates[-1]
    budget = budgets.get(last.year, 0.25)
    start = max("2023-01-01", str(h.dates[200].date()))
    if start > str(last.date()):
        start = str(h.dates[200].date())
    sim = replay(h, start, str(last.date()), capital, budgets=budgets)
    mark = sim.daily.iloc[-1]
    action = "Caixa"
    reason = "Nenhuma entrada nova."
    source = None
    asset = mark.asset
    weight = mark.weight
    if asset:
        opened = sim.trades.iloc[-1]
        source = opened.source
        signal = h.events[opened.owner][-1]["action"]
        if signal.startswith("Saída") or mark.pending:
            if opened.qty * h.closes[asset][-1] * (1 - SLIPPAGE) < MINIMUM:
                action = "Saída pendente"
                reason = "Valor abaixo do mínimo."
            else:
                action = "Saída simulada"
                reason = signal if not mark.pending else "Nova tentativa de saída."
                weight = 0.0
        else:
            action = "Manter posição"
            reason = "Segue a saída do modelo de origem."
    else:
        for plan in options(h, -1, "V5", budget):
            s = plan["asset"]
            price = h.closes[s][-1]
            q = lot(mark.cash, plan["weight"], price, s, SLIPPAGE)
            if q:
                action = "Entrada simulada"
                reason = "Sinal novo e lote viável no fechamento."
                source = plan["source"]
                asset = s
                weight = q * price / mark.cash
                break
            reason = "Entrada bloqueada pelo risco ou lote mínimo."
    info = []
    for s in UNIVERSE:
        r = h.risks[s][-1]
        w = size(r, budget)
        p = h.closes[s][-1]
        q = lot(capital, w, p, s, SLIPPAGE)
        info.append(
            {
                "symbol": s,
                **{k: float(x) if isfinite(x) else None for k, x in r.items()},
                "limit": float(w),
                "amount": float(q * p),
                "quantity": q,
            }
        )
    active = {mark.asset: mark.weight} if mark.asset else {}
    planned = {asset: weight} if weight else {}
    risk = h.risks[asset][-1] if asset else {}
    return {
        "action": action,
        "reason": reason,
        "asset": asset,
        "source": source,
        "weight": float(weight),
        "capital": float(capital),
        "current_asset": mark.asset,
        "current_weight": float(mark.weight),
        "budget": budget,
        "breadth": int(h.breadth[-1]),
        "risk": info,
        "portfolio_risk": {
            k: float(weight * risk.get(k, 0))
            for k in ("var95", "var99", "es95", "es99")
        },
        "current_shocks": stress_tests(mark.equity, active),
        "planned_shocks": stress_tests(mark.equity, planned),
        "benchmark_shocks": stress_tests(capital, {BTC: 0.5}),
        "start": start,
        "metrics": sim.metrics,
        "mc": monte_carlo(sim.daily.equity, capital) if len(sim.daily) >= 365 else None,
    }
