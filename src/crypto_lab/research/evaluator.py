"""Avaliador anti-overfitting: treino/OOS fixos, walk-forward, stress de custos, ex-SOL e gates."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from crypto_lab.engine import FEE, SLIPPAGE, run_backtest
from crypto_lab.research.dsl import StrategySpec
from crypto_lab.research.signals import generate_targets
from crypto_lab.strategies import buy_and_hold_targets, donchian_targets

BTC = "BTC/USDT"
TRAIN_START = "2021-01-01"
TRAIN_END = "2024-12-31 23:59:59"
OOS_START = "2025-01-01"
WF_START = "2022-01-01"


@dataclass
class GateConfig:
    min_trades_full: int = 25
    min_trades_oos: int = 8
    min_train_sharpe: float = 0.7
    min_full_max_dd: float = -45.0  # drawdown em %, mais raso que -45%
    min_ex_sol_train_cagr: float = 10.0
    require_oos_beat_btc_return: bool = True
    require_oos_beat_btc_dd: bool = True
    require_ex_sol_oos_beat_btc: bool = True
    require_stress_oos_beat_btc: bool = True
    require_stress_full_positive_cagr: bool = True
    # Gates adicionais: retorno estritamente positivo (não basta perder menos que o BTC).
    min_oos_return: float = 0.0
    min_stress_oos_return: float = 0.0
    min_ex_sol_oos_return: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


def _metrics(prices, targets, start, end, fee=FEE, slippage=SLIPPAGE, seed=None) -> dict:
    res = run_backtest(prices, targets, timeframe="1d", fee=fee, slippage=slippage, start=start, end=end,
                       seed_weights=seed)
    return res.metrics, res.equity


def btc_buy_hold(data: dict[str, pd.DataFrame], start, end, fee=FEE, slippage=SLIPPAGE) -> dict:
    df = data[BTC]
    m, _ = _metrics({BTC: df}, buy_and_hold_targets(df, BTC), start, end, fee, slippage, seed={BTC: 1.0})
    return m


def walk_forward_windows(last: pd.Timestamp, start: str = WF_START, months: int = 6) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    windows = []
    s = pd.Timestamp(start, tz="UTC")
    while s <= last:
        e = s + pd.DateOffset(months=months) - pd.Timedelta(days=1)
        windows.append((s, min(e, last)))
        s = s + pd.DateOffset(months=months)
    return windows


def _subset(data, symbols):
    return {s: data[s] for s in symbols}


def evaluate_spec(
    spec: StrategySpec,
    data: dict[str, pd.DataFrame],
    gates: GateConfig | None = None,
    keep_equity: bool = False,
    target_fn=None,
) -> dict:
    """target_fn(spec, data) -> pesos-alvo; padrão generate_targets. Usado por ensembles."""
    gates = gates or GateConfig()
    last = min(df.index[-1] for df in data.values())
    symbols = list(data.keys())

    targets = (target_fn or generate_targets)(spec, data)
    train, _ = _metrics(data, targets, TRAIN_START, TRAIN_END)
    oos, eq_oos = _metrics(data, targets, OOS_START, None)
    full, eq_full = _metrics(data, targets, TRAIN_START, None)

    btc_train = btc_buy_hold(data, TRAIN_START, TRAIN_END)
    btc_oos = btc_buy_hold(data, OOS_START, None)
    btc_full = btc_buy_hold(data, TRAIN_START, None)

    # Walk-forward: parâmetros congelados; cada janela de 6 meses começa 100% em USDT.
    wf = []
    for s, e in walk_forward_windows(last):
        m, _ = _metrics(data, targets, s.tz_localize(None).isoformat(), e.tz_localize(None).isoformat())
        b, _ = _metrics({BTC: data[BTC]}, buy_and_hold_targets(data[BTC], BTC), s.tz_localize(None).isoformat(), e.tz_localize(None).isoformat(), seed={BTC: 1.0})
        wf.append({
            "start": s.strftime("%Y-%m-%d"),
            "end": pd.Timestamp(e).strftime("%Y-%m-%d"),
            "return_pct": m["total_return_pct"],
            "sharpe": m["sharpe"],
            "max_dd_pct": m["max_drawdown_pct"],
            "btc_return_pct": b["total_return_pct"],
            "positive": m["total_return_pct"] > 0,
            "beat_btc": m["total_return_pct"] > b["total_return_pct"],
        })
    wf_sharpes = [w["sharpe"] for w in wf]
    wf_summary = {
        "windows": len(wf),
        "median_sharpe": round(float(np.median(wf_sharpes)), 3) if wf else None,
        "pct_positive": round(100 * float(np.mean([w["positive"] for w in wf])), 1) if wf else None,
        "pct_beat_btc": round(100 * float(np.mean([w["beat_btc"] for w in wf])), 1) if wf else None,
        "worst_dd_pct": round(float(min(w["max_dd_pct"] for w in wf)), 2) if wf else None,
        "detail": wf,
    }

    # Stress de custos 2x
    stress_full, _ = _metrics(data, targets, TRAIN_START, None, fee=2 * FEE, slippage=2 * SLIPPAGE)
    stress_oos, _ = _metrics(data, targets, OOS_START, None, fee=2 * FEE, slippage=2 * SLIPPAGE)
    btc_oos_stress = btc_buy_hold(data, OOS_START, None, fee=2 * FEE, slippage=2 * SLIPPAGE)

    # Ex-SOL
    ex_symbols = [s for s in symbols if s != "SOL/USDT"]
    ex_data = _subset(data, ex_symbols)
    ex_targets = (target_fn or generate_targets)(spec, ex_data)
    ex_train, _ = _metrics(ex_data, ex_targets, TRAIN_START, TRAIN_END)
    ex_oos, _ = _metrics(ex_data, ex_targets, OOS_START, None)

    failed: list[str] = []
    if full["trades"] < gates.min_trades_full:
        failed.append(f"poucos trades no período completo: {full['trades']} < {gates.min_trades_full}")
    if oos["trades"] < gates.min_trades_oos:
        failed.append(f"poucos trades no OOS: {oos['trades']} < {gates.min_trades_oos}")
    if gates.require_oos_beat_btc_return and not oos["total_return_pct"] > btc_oos["total_return_pct"]:
        failed.append(
            f"OOS não supera Buy & Hold BTC em retorno: {oos['total_return_pct']}% vs {btc_oos['total_return_pct']}%"
        )
    if gates.require_oos_beat_btc_dd and not oos["max_drawdown_pct"] > btc_oos["max_drawdown_pct"]:
        failed.append(
            f"OOS não supera Buy & Hold BTC em drawdown: {oos['max_drawdown_pct']}% vs {btc_oos['max_drawdown_pct']}%"
        )
    if train["sharpe"] < gates.min_train_sharpe:
        failed.append(f"Sharpe no treino baixo: {train['sharpe']} < {gates.min_train_sharpe}")
    if full["max_drawdown_pct"] < gates.min_full_max_dd:
        failed.append(f"drawdown do período completo profundo demais: {full['max_drawdown_pct']}% < {gates.min_full_max_dd}%")
    if not ex_train["cagr_pct"] > gates.min_ex_sol_train_cagr:
        failed.append(f"CAGR no treino sem SOL insuficiente: {ex_train['cagr_pct']}% <= {gates.min_ex_sol_train_cagr}%")
    if gates.require_ex_sol_oos_beat_btc and not ex_oos["total_return_pct"] > btc_oos["total_return_pct"]:
        failed.append(
            f"OOS sem SOL não supera Buy & Hold BTC: {ex_oos['total_return_pct']}% vs {btc_oos['total_return_pct']}%"
        )
    if gates.require_stress_oos_beat_btc and not stress_oos["total_return_pct"] > btc_oos_stress["total_return_pct"]:
        failed.append(
            f"OOS com custos 2x não supera Buy & Hold BTC: {stress_oos['total_return_pct']}% vs {btc_oos_stress['total_return_pct']}%"
        )
    if gates.require_stress_full_positive_cagr and not stress_full["cagr_pct"] > 0:
        failed.append(f"CAGR do período completo com custos 2x não é positivo: {stress_full['cagr_pct']}%")

    if not oos["total_return_pct"] > gates.min_oos_return:
        failed.append(f"retorno no OOS não é positivo: {oos['total_return_pct']}% <= {gates.min_oos_return}%")
    if not stress_oos["total_return_pct"] > gates.min_stress_oos_return:
        failed.append(
            f"retorno no OOS com custos 2x não é positivo: {stress_oos['total_return_pct']}% <= {gates.min_stress_oos_return}%"
        )
    if not ex_oos["total_return_pct"] > gates.min_ex_sol_oos_return:
        failed.append(f"retorno no OOS sem SOL não é positivo: {ex_oos['total_return_pct']}% <= {gates.min_ex_sol_oos_return}%")

    score = research_score(oos, btc_oos, full, ex_oos, stress_oos, wf_summary)

    out = {
        "spec": spec.to_dict(),
        "name": spec.name,
        "status": "APROVADA" if not failed else "REJEITADA",
        "failed_gates": failed,
        "research_score": score,
        "train": train,
        "oos": oos,
        "full": full,
        "walk_forward": wf_summary,
        "stress_2x": {"full": stress_full, "oos": stress_oos, "btc_oos": btc_oos_stress},
        "ex_sol": {"train": ex_train, "oos": ex_oos, "symbols": ex_symbols},
        "btc": {"train": btc_train, "oos": btc_oos, "full": btc_full},
        "gates": gates.to_dict(),
    }
    if keep_equity:
        out["_equity_full"] = eq_full
    return out


def research_score(oos, btc_oos, full, ex_oos, stress_oos, wf) -> float:
    """Pontuação composta: resiliência fora da amostra, drawdown e robustez sem SOL.
    Não usa o retorno do treino."""
    oos_excess = (oos["total_return_pct"] - btc_oos["total_return_pct"]) / 100
    ex_excess = (ex_oos["total_return_pct"] - btc_oos["total_return_pct"]) / 100
    stress_excess = (stress_oos["total_return_pct"] - btc_oos["total_return_pct"]) / 100
    dd_advantage = (oos["max_drawdown_pct"] - btc_oos["max_drawdown_pct"]) / 100  # positivo = DD menor
    wf_beat = (wf["pct_beat_btc"] or 0) / 100
    wf_sharpe = wf["median_sharpe"] or 0
    score = (
        1.0 * oos["sharpe"]
        + 1.0 * oos_excess
        + 1.0 * ex_excess
        + 0.5 * stress_excess
        + 1.0 * dd_advantage
        + 1.0 * wf_beat
        + 0.5 * wf_sharpe
        + 0.5 * (full["max_drawdown_pct"] / 100)
    )
    return round(float(score), 4)


def evaluate_baseline_donchian(data: dict[str, pd.DataFrame]) -> dict:
    """Baseline Donchian 20/10 1d (portfólio), avaliado com as mesmas janelas (sem gates)."""
    targets = donchian_targets(data)
    train, _ = _metrics(data, targets, TRAIN_START, TRAIN_END)
    oos, _ = _metrics(data, targets, OOS_START, None)
    full, eq_full = _metrics(data, targets, TRAIN_START, None)
    last = min(df.index[-1] for df in data.values())
    wf = []
    for s, e in walk_forward_windows(last):
        m, _ = _metrics(data, targets, s.tz_localize(None).isoformat(), e.tz_localize(None).isoformat())
        b = btc_buy_hold(data, s.tz_localize(None).isoformat(), e.tz_localize(None).isoformat())
        wf.append({"beat_btc": m["total_return_pct"] > b["total_return_pct"], "positive": m["total_return_pct"] > 0,
                   "sharpe": m["sharpe"], "max_dd_pct": m["max_drawdown_pct"]})
    wf_summary = {
        "windows": len(wf),
        "median_sharpe": round(float(np.median([w["sharpe"] for w in wf])), 3),
        "pct_positive": round(100 * float(np.mean([w["positive"] for w in wf])), 1),
        "pct_beat_btc": round(100 * float(np.mean([w["beat_btc"] for w in wf])), 1),
        "worst_dd_pct": round(float(min(w["max_dd_pct"] for w in wf)), 2),
    }
    stress_oos, _ = _metrics(data, targets, OOS_START, None, fee=2 * FEE, slippage=2 * SLIPPAGE)
    ex_symbols = [s for s in data if s != "SOL/USDT"]
    ex_data = _subset(data, ex_symbols)
    ex_targets = donchian_targets(ex_data)
    ex_oos, _ = _metrics(ex_data, ex_targets, OOS_START, None)
    ex_train, _ = _metrics(ex_data, ex_targets, TRAIN_START, TRAIN_END)
    return {
        "name": "Baseline Donchian 20/10 1d (portfólio)",
        "train": train, "oos": oos, "full": full, "walk_forward": wf_summary,
        "stress_2x": {"oos": stress_oos},
        "ex_sol": {"train": ex_train, "oos": ex_oos},
        "_equity_full": eq_full,
    }


def btc_reference(data: dict[str, pd.DataFrame]) -> dict:
    df = data[BTC]
    train = btc_buy_hold(data, TRAIN_START, TRAIN_END)
    oos = btc_buy_hold(data, OOS_START, None)
    full = btc_buy_hold(data, TRAIN_START, None)
    _, eq = _metrics({BTC: df}, buy_and_hold_targets(df, BTC), TRAIN_START, None, seed={BTC: 1.0})
    return {"name": "Buy & Hold BTC", "train": train, "oos": oos, "full": full, "_equity_full": eq}


def cross_universe_eval(spec: StrategySpec, ext_data: dict[str, pd.DataFrame], target_fn=None) -> dict:
    """Validação cruzada no universo estendido (8 pares). Não altera os gates,
    que continuam decididos no universo core de 4 pares."""
    targets = (target_fn or generate_targets)(spec, ext_data)
    train, _ = _metrics(ext_data, targets, TRAIN_START, TRAIN_END)
    oos, _ = _metrics(ext_data, targets, OOS_START, None)
    full, _ = _metrics(ext_data, targets, TRAIN_START, None)
    return {
        "symbols": list(ext_data.keys()),
        "ext8_train_return": train["total_return_pct"],
        "ext8_train_sharpe": train["sharpe"],
        "ext8_oos_return": oos["total_return_pct"],
        "ext8_oos_sharpe": oos["sharpe"],
        "ext8_oos_dd": oos["max_drawdown_pct"],
        "ext8_full_return": full["total_return_pct"],
        "ext8_oos_trades": oos["trades"],
    }
