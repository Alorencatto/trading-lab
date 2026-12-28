"""Avaliador anti-overfitting: treino/validação/teste cego, gate 8 pares e walk-forward com resseleção.

Divisão temporal adotada (dados disponíveis de 2021-01-01 a 2026-12-27):
- Treino:      2021-01-01 a 2023-06-30 (2,5 anos; cobre bull 2021, bear 2022 e recuperação H1 2023).
- Validação:   2023-07-01 a 2024-12-31 (1,5 ano; cobre lateralização H2 2023 e bull 2024).
               Usada para gates, pontuação (research_score), evolução e rodadas com LLM.
- Teste cego:  2025-01-01 em diante (~2 anos; cobre drawdown/bear severo do BTC em 2025-2026).
               Tocado apenas uma vez depois de congelar os candidatos.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from crypto_lab.engine import FEE, SLIPPAGE, run_backtest
from crypto_lab.research.dsl import StrategySpec
from crypto_lab.research.signals import generate_targets
from crypto_lab.strategies import buy_and_hold_targets, donchian_targets

BTC = "BTC/USDT"
TRAIN_START = "2021-01-01"
TRAIN_END = "2023-06-30 23:59:59"
VAL_START = "2023-07-01"
VAL_END = "2024-12-31 23:59:59"
BLIND_TEST_START = "2025-01-01"
# Alias preservado por compatibilidade; aponta para o teste cego (nunca usado na seleção).
OOS_START = BLIND_TEST_START
WF_START = "2022-01-01"


@dataclass
class GateConfig:
    min_trades_dev: int = 20
    min_trades_val: int = 6
    min_train_sharpe: float = 0.5
    min_dev_max_dd: float = -45.0  # drawdown em %, mais raso que -45%
    min_ex_sol_train_cagr: float = 5.0
    require_val_beat_btc_return: bool = False
    require_val_beat_btc_dd: bool = True
    require_ex_sol_val_positive: bool = True
    require_stress_val_positive: bool = True
    require_stress_dev_positive_cagr: bool = True
    min_val_return: float = 0.0
    min_stress_val_return: float = 0.0
    min_ex_sol_val_return: float = 0.0
    # Gate no universo estendido de 8 pares (obrigatório quando ext_data é fornecido)
    require_ext8_gate: bool = True
    min_ext8_val_return: float = 0.0
    min_ext8_val_max_dd: float = -45.0
    # Aliases legados opcionais (aceitos se alguém instanciar com nomes antigos)
    min_trades_full: int | None = None
    min_trades_oos: int | None = None
    min_full_max_dd: float | None = None

    def __post_init__(self):
        if self.min_trades_full is not None:
            self.min_trades_dev = self.min_trades_full
        if self.min_trades_oos is not None:
            self.min_trades_val = self.min_trades_oos
        if self.min_full_max_dd is not None:
            self.min_dev_max_dd = self.min_full_max_dd

    def to_dict(self) -> dict:
        return asdict(self)


def _metrics(prices, targets, start, end, fee=FEE, slippage=SLIPPAGE, seed=None) -> tuple[dict, pd.Series]:
    res = run_backtest(
        prices,
        targets,
        timeframe="1d",
        fee=fee,
        slippage=slippage,
        start=start,
        end=end,
        seed_weights=seed,
    )
    return res.metrics, res.equity


def btc_buy_hold(data: dict[str, pd.DataFrame], start, end, fee=FEE, slippage=SLIPPAGE) -> dict:
    df = data[BTC]
    m, _ = _metrics({BTC: df}, buy_and_hold_targets(df, BTC), start, end, fee, slippage, seed={BTC: 1.0})
    return m


def walk_forward_windows(
    last: pd.Timestamp,
    start: str = WF_START,
    months: int = 6,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    windows = []
    s = pd.Timestamp(start, tz="UTC")
    last_ts = pd.Timestamp(last, tz="UTC") if pd.Timestamp(last).tzinfo is None else pd.Timestamp(last)
    while s <= last_ts:
        e = s + pd.DateOffset(months=months) - pd.Timedelta(days=1)
        windows.append((s, min(e, last_ts)))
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
    ext_data: dict[str, pd.DataFrame] | None = None,
) -> dict:
    """Avalia uma estratégia SOMENTE no conjunto de desenvolvimento (treino + validação).

    O período de teste cego (2025-01-01 em diante) nunca é tocado aqui.
    Se `ext_data` (universo de 8 pares) for fornecido, o gate de 8 pares é
    aplicado na janela de validação antes de aprovar a estratégia.
    """
    gates = gates or GateConfig()
    symbols = list(data.keys())
    val_end_ts = min(min(df.index[-1] for df in data.values()), pd.Timestamp(VAL_END, tz="UTC"))

    targets = (target_fn or generate_targets)(spec, data)
    train, _ = _metrics(data, targets, TRAIN_START, TRAIN_END)
    val, eq_val = _metrics(data, targets, VAL_START, VAL_END)
    dev, eq_dev = _metrics(data, targets, TRAIN_START, VAL_END)

    btc_train = btc_buy_hold(data, TRAIN_START, TRAIN_END)
    btc_val = btc_buy_hold(data, VAL_START, VAL_END)
    btc_dev = btc_buy_hold(data, TRAIN_START, VAL_END)

    # Walk-forward interno (parâmetros congelados) restrito ao desenvolvimento (até VAL_END).
    wf = []
    for s, e in walk_forward_windows(val_end_ts):
        m, _ = _metrics(data, targets, s.tz_localize(None).isoformat(), e.tz_localize(None).isoformat())
        b, _ = _metrics(
            {BTC: data[BTC]},
            buy_and_hold_targets(data[BTC], BTC),
            s.tz_localize(None).isoformat(),
            e.tz_localize(None).isoformat(),
            seed={BTC: 1.0},
        )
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

    # Stress de custos 2x (somente treino + validação)
    stress_dev, _ = _metrics(data, targets, TRAIN_START, VAL_END, fee=2 * FEE, slippage=2 * SLIPPAGE)
    stress_val, _ = _metrics(data, targets, VAL_START, VAL_END, fee=2 * FEE, slippage=2 * SLIPPAGE)
    btc_val_stress = btc_buy_hold(data, VAL_START, VAL_END, fee=2 * FEE, slippage=2 * SLIPPAGE)

    # Ex-SOL (somente treino + validação)
    ex_symbols = [s for s in symbols if s != "SOL/USDT"]
    ex_data = _subset(data, ex_symbols)
    ex_targets = (target_fn or generate_targets)(spec, ex_data)
    ex_train, _ = _metrics(ex_data, ex_targets, TRAIN_START, TRAIN_END)
    ex_val, _ = _metrics(ex_data, ex_targets, VAL_START, VAL_END)

    # Validação no universo estendido de 8 pares (somente treino + validação)
    ext8_info = None
    if ext_data is not None:
        ext8_info = cross_universe_eval(spec, ext_data, target_fn=target_fn, include_blind_test=False)

    failed: list[str] = []
    if dev["trades"] < gates.min_trades_dev:
        failed.append(f"poucos trades no desenvolvimento (2021-2024): {dev['trades']} < {gates.min_trades_dev}")
    if val["trades"] < gates.min_trades_val:
        failed.append(f"poucos trades na validação (2023H2-2024): {val['trades']} < {gates.min_trades_val}")
    if gates.require_val_beat_btc_return and not val["total_return_pct"] > btc_val["total_return_pct"]:
        failed.append(
            f"validação não supera Buy & Hold BTC em retorno: {val['total_return_pct']}% vs {btc_val['total_return_pct']}%"
        )
    if gates.require_val_beat_btc_dd and not val["max_drawdown_pct"] > btc_val["max_drawdown_pct"]:
        failed.append(
            f"validação não supera Buy & Hold BTC em drawdown: {val['max_drawdown_pct']}% vs {btc_val['max_drawdown_pct']}%"
        )
    if train["sharpe"] < gates.min_train_sharpe:
        failed.append(f"Sharpe no treino baixo: {train['sharpe']} < {gates.min_train_sharpe}")
    if dev["max_drawdown_pct"] < gates.min_dev_max_dd:
        failed.append(
            f"drawdown no desenvolvimento profundo demais: {dev['max_drawdown_pct']}% < {gates.min_dev_max_dd}%"
        )
    if ex_train["cagr_pct"] is None or not ex_train["cagr_pct"] > gates.min_ex_sol_train_cagr:
        failed.append(
            f"CAGR no treino sem SOL insuficiente: {ex_train['cagr_pct']}% <= {gates.min_ex_sol_train_cagr}%"
        )
    if gates.require_stress_dev_positive_cagr and (
        stress_dev["cagr_pct"] is None or not stress_dev["cagr_pct"] > 0
    ):
        failed.append(f"CAGR no desenvolvimento com custos 2x não é positivo: {stress_dev['cagr_pct']}%")
    if not val["total_return_pct"] > gates.min_val_return:
        failed.append(f"retorno na validação não é positivo: {val['total_return_pct']}% <= {gates.min_val_return}%")
    if gates.require_stress_val_positive and not stress_val["total_return_pct"] > gates.min_stress_val_return:
        failed.append(
            f"retorno na validação com custos 2x não é positivo: {stress_val['total_return_pct']}% <= {gates.min_stress_val_return}%"
        )
    if gates.require_ex_sol_val_positive and not ex_val["total_return_pct"] > gates.min_ex_sol_val_return:
        failed.append(
            f"retorno na validação sem SOL não é positivo: {ex_val['total_return_pct']}% <= {gates.min_ex_sol_val_return}%"
        )

    if ext8_info is not None and gates.require_ext8_gate:
        if not ext8_info["ext8_val_return"] > gates.min_ext8_val_return:
            failed.append(
                f"universo 8 pares na validação não é positivo: {ext8_info['ext8_val_return']}% <= {gates.min_ext8_val_return}%"
            )
        if ext8_info["ext8_val_dd"] < gates.min_ext8_val_max_dd:
            failed.append(
                f"drawdown em 8 pares na validação profundo demais: {ext8_info['ext8_val_dd']}% < {gates.min_ext8_val_max_dd}%"
            )

    score = research_score(val, btc_val, dev, ex_val, stress_val, wf_summary, ext8_info=ext8_info)

    out = {
        "spec": spec.to_dict(),
        "name": spec.name,
        "status": "APROVADA" if not failed else "REJEITADA",
        "failed_gates": failed,
        "research_score": score,
        "train": train,
        "val": val,
        "dev": dev,
        # Mantém chave "full" apontando para dev (2021-2024) durante seleção; nunca inclui 2025+.
        "full": dev,
        "walk_forward": wf_summary,
        "stress_2x": {"dev": stress_dev, "val": stress_val, "btc_val": btc_val_stress},
        "ex_sol": {"train": ex_train, "val": ex_val, "symbols": ex_symbols},
        "btc": {"train": btc_train, "val": btc_val, "dev": btc_dev},
        "gates": gates.to_dict(),
    }
    if ext8_info is not None:
        out["cross_universe"] = ext8_info
    if keep_equity:
        out["_equity_dev"] = eq_dev
        out["_equity_val"] = eq_val
    return out


def research_score(val, btc_val, dev, ex_val, stress_val, wf, ext8_info=None) -> float:
    """Pontuação composta calculada EXCLUSIVAMENTE na validação (2023-07-01 a 2024-12-31)
    e no walk-forward interno até 2024-12-31. Nunca usa o teste cego (2025+)."""
    val_ret = val["total_return_pct"] / 100
    ex_ret = ex_val["total_return_pct"] / 100
    stress_ret = stress_val["total_return_pct"] / 100
    dd_advantage = (val["max_drawdown_pct"] - btc_val["max_drawdown_pct"]) / 100  # positivo = DD menor
    wf_pos = (wf["pct_positive"] or 0) / 100
    wf_sharpe = wf["median_sharpe"] or 0
    ext8_term = 0.0
    if ext8_info is not None:
        ext8_term = 0.5 * ext8_info["ext8_val_sharpe"] + 0.5 * (ext8_info["ext8_val_dd"] / 100)
    score = (
        1.2 * val["sharpe"]
        + 0.5 * val_ret
        + 0.5 * ex_ret
        + 0.5 * stress_ret
        + 1.0 * dd_advantage
        + 0.8 * wf_pos
        + 0.5 * wf_sharpe
        + 0.5 * (dev["max_drawdown_pct"] / 100)
        + ext8_term
    )
    return round(float(score), 4)


def evaluate_blind_test(
    spec: StrategySpec,
    data: dict[str, pd.DataFrame],
    ext_data: dict[str, pd.DataFrame] | None = None,
    target_fn=None,
) -> dict:
    """Avalia uma estratégia JÁ CONGELADA no período de teste cego (2025-01-01 em diante).

    Deve ser chamada uma única vez após encerrar seleção, evolução e gates.
    """
    symbols = list(data.keys())
    targets = (target_fn or generate_targets)(spec, data)
    blind, eq_blind = _metrics(data, targets, BLIND_TEST_START, None)
    stress_blind, _ = _metrics(data, targets, BLIND_TEST_START, None, fee=2 * FEE, slippage=2 * SLIPPAGE)
    btc_blind = btc_buy_hold(data, BLIND_TEST_START, None)

    ex_symbols = [s for s in symbols if s != "SOL/USDT"]
    ex_data = _subset(data, ex_symbols)
    ex_targets = (target_fn or generate_targets)(spec, ex_data)
    ex_blind, _ = _metrics(ex_data, ex_targets, BLIND_TEST_START, None)

    out = {
        "period_start": BLIND_TEST_START,
        "core4": blind,
        "stress_2x": stress_blind,
        "ex_sol": ex_blind,
        "btc": btc_blind,
        "_equity_blind": eq_blind,
    }
    if ext_data is not None:
        ext_targets = (target_fn or generate_targets)(spec, ext_data)
        ext_blind, _ = _metrics(ext_data, ext_targets, BLIND_TEST_START, None)
        ext_stress, _ = _metrics(ext_data, ext_targets, BLIND_TEST_START, None, fee=2 * FEE, slippage=2 * SLIPPAGE)
        out["ext8"] = ext_blind
        out["ext8_stress_2x"] = ext_stress
    return out


def walk_forward_reselection(
    specs: list[StrategySpec],
    data: dict[str, pd.DataFrame],
    start: str = VAL_START,
    end: str | None = None,
    months: int = 6,
    selection_months: int = 12,
    target_fn=None,
) -> dict:
    """Walk-forward com NOVA SELEÇÃO em cada janela (sem vazamento futuro).

    Em cada janela de teste `[w_start, w_end]` de `months` meses:
    1. Avalia todas as `specs` somente na janela anterior `[sel_start, w_start - 1d]`.
    2. Seleciona a spec com melhor score composto (Sharpe + retorno - penalidade de DD)
       exigindo pelo menos 2 trades na janela de seleção (fallback: maior Sharpe).
    3. Executa a spec selecionada fora da amostra em `[w_start, w_end]`.
    """
    if not specs:
        raise ValueError("Lista de specs vazia para walk_forward_reselection.")

    last_available = min(df.index[-1] for df in data.values())
    end_ts = last_available if end is None else min(last_available, pd.Timestamp(end, tz="UTC"))
    first_available = max(df.index[0] for df in data.values())

    # Pré-calcula targets por spec (generate_targets já é causal / sem look-ahead).
    precomputed = [(sp, (target_fn or generate_targets)(sp, data)) for sp in specs]

    windows = walk_forward_windows(end_ts, start=start, months=months)
    detail = []
    compounded = 1.0
    btc_compounded = 1.0

    for w_start, w_end in windows:
        sel_end = w_start - pd.Timedelta(days=1)
        sel_start = max(first_available, w_start - pd.DateOffset(months=selection_months))
        if sel_start >= sel_end:
            continue

        sel_s_str = sel_start.tz_localize(None).isoformat()
        sel_e_str = sel_end.tz_localize(None).isoformat()

        best_choice = None
        best_sel_score = -1e9
        best_sel_metrics = None

        for sp, tgt in precomputed:
            m_sel, _ = _metrics(data, tgt, sel_s_str, sel_e_str)
            # Score de seleção puramente passado: Sharpe + 0.5*retorno + 0.5*DD (DD negativo)
            sel_score = float(m_sel["sharpe"] + 0.5 * (m_sel["total_return_pct"] / 100.0) + 0.5 * (m_sel["max_drawdown_pct"] / 100.0))
            if m_sel["trades"] < 2:
                sel_score -= 1.0
            if sel_score > best_sel_score:
                best_sel_score = sel_score
                best_choice = (sp, tgt)
                best_sel_metrics = m_sel

        chosen_spec, chosen_tgt = best_choice
        w_s_str = w_start.tz_localize(None).isoformat()
        w_e_str = w_end.tz_localize(None).isoformat()
        m_test, _ = _metrics(data, chosen_tgt, w_s_str, w_e_str)
        b_test = btc_buy_hold(data, w_s_str, w_e_str)

        compounded *= 1.0 + m_test["total_return_pct"] / 100.0
        btc_compounded *= 1.0 + b_test["total_return_pct"] / 100.0

        detail.append({
            "selection_start": sel_start.strftime("%Y-%m-%d"),
            "selection_end": sel_end.strftime("%Y-%m-%d"),
            "test_start": w_start.strftime("%Y-%m-%d"),
            "test_end": pd.Timestamp(w_end).strftime("%Y-%m-%d"),
            "selected_spec": chosen_spec.name,
            "selection_sharpe": best_sel_metrics["sharpe"],
            "selection_return_pct": best_sel_metrics["total_return_pct"],
            "test_return_pct": m_test["total_return_pct"],
            "test_sharpe": m_test["sharpe"],
            "test_max_dd_pct": m_test["max_drawdown_pct"],
            "test_trades": m_test["trades"],
            "btc_return_pct": b_test["total_return_pct"],
            "positive": m_test["total_return_pct"] > 0,
            "beat_btc": m_test["total_return_pct"] > b_test["total_return_pct"],
        })

    sharpes = [d["test_sharpe"] for d in detail]
    return {
        "windows": len(detail),
        "selection_months": selection_months,
        "test_months": months,
        "compounded_return_pct": round((compounded - 1.0) * 100.0, 2),
        "btc_compounded_return_pct": round((btc_compounded - 1.0) * 100.0, 2),
        "median_sharpe": round(float(np.median(sharpes)), 3) if sharpes else None,
        "pct_positive": round(100.0 * float(np.mean([d["positive"] for d in detail])), 1) if detail else None,
        "pct_beat_btc": round(100.0 * float(np.mean([d["beat_btc"] for d in detail])), 1) if detail else None,
        "worst_dd_pct": round(float(min(d["test_max_dd_pct"] for d in detail)), 2) if detail else None,
        "unique_selected": len({d["selected_spec"] for d in detail}),
        "detail": detail,
    }


def evaluate_baseline_donchian(data: dict[str, pd.DataFrame]) -> dict:
    """Baseline Donchian 20/10 1d (portfólio), avaliado nas mesmas janelas (sem gates)."""
    targets = donchian_targets(data)
    train, _ = _metrics(data, targets, TRAIN_START, TRAIN_END)
    val, _ = _metrics(data, targets, VAL_START, VAL_END)
    dev, eq_dev = _metrics(data, targets, TRAIN_START, VAL_END)
    blind, eq_blind = _metrics(data, targets, BLIND_TEST_START, None)
    val_end_ts = min(min(df.index[-1] for df in data.values()), pd.Timestamp(VAL_END, tz="UTC"))
    wf = []
    for s, e in walk_forward_windows(val_end_ts):
        m, _ = _metrics(data, targets, s.tz_localize(None).isoformat(), e.tz_localize(None).isoformat())
        b = btc_buy_hold(data, s.tz_localize(None).isoformat(), e.tz_localize(None).isoformat())
        wf.append({
            "beat_btc": m["total_return_pct"] > b["total_return_pct"],
            "positive": m["total_return_pct"] > 0,
            "sharpe": m["sharpe"],
            "max_dd_pct": m["max_drawdown_pct"],
        })
    wf_summary = {
        "windows": len(wf),
        "median_sharpe": round(float(np.median([w["sharpe"] for w in wf])), 3),
        "pct_positive": round(100 * float(np.mean([w["positive"] for w in wf])), 1),
        "pct_beat_btc": round(100 * float(np.mean([w["beat_btc"] for w in wf])), 1),
        "worst_dd_pct": round(float(min(w["max_dd_pct"] for w in wf)), 2),
    }
    stress_val, _ = _metrics(data, targets, VAL_START, VAL_END, fee=2 * FEE, slippage=2 * SLIPPAGE)
    stress_blind, _ = _metrics(data, targets, BLIND_TEST_START, None, fee=2 * FEE, slippage=2 * SLIPPAGE)
    ex_symbols = [s for s in data if s != "SOL/USDT"]
    ex_data = _subset(data, ex_symbols)
    ex_targets = donchian_targets(ex_data)
    ex_train, _ = _metrics(ex_data, ex_targets, TRAIN_START, TRAIN_END)
    ex_val, _ = _metrics(ex_data, ex_targets, VAL_START, VAL_END)
    ex_blind, _ = _metrics(ex_data, ex_targets, BLIND_TEST_START, None)
    return {
        "name": "Baseline Donchian 20/10 1d (portfólio)",
        "train": train,
        "val": val,
        "dev": dev,
        "full": dev,
        "blind_test": {"core4": blind, "stress_2x": stress_blind, "ex_sol": ex_blind},
        "walk_forward": wf_summary,
        "stress_2x": {"val": stress_val},
        "ex_sol": {"train": ex_train, "val": ex_val},
        "_equity_dev": eq_dev,
        "_equity_blind": eq_blind,
    }


def btc_reference(data: dict[str, pd.DataFrame]) -> dict:
    df = data[BTC]
    train = btc_buy_hold(data, TRAIN_START, TRAIN_END)
    val = btc_buy_hold(data, VAL_START, VAL_END)
    dev = btc_buy_hold(data, TRAIN_START, VAL_END)
    blind = btc_buy_hold(data, BLIND_TEST_START, None)
    _, eq_dev = _metrics({BTC: df}, buy_and_hold_targets(df, BTC), TRAIN_START, VAL_END, seed={BTC: 1.0})
    _, eq_blind = _metrics({BTC: df}, buy_and_hold_targets(df, BTC), BLIND_TEST_START, None, seed={BTC: 1.0})
    return {
        "name": "Buy & Hold BTC",
        "train": train,
        "val": val,
        "dev": dev,
        "full": dev,
        "blind_test": {"core4": blind},
        "_equity_dev": eq_dev,
        "_equity_blind": eq_blind,
    }


def cross_universe_eval(
    spec: StrategySpec,
    ext_data: dict[str, pd.DataFrame],
    target_fn=None,
    include_blind_test: bool = False,
) -> dict:
    """Avaliação no universo estendido (8 pares).

    Por padrão avalia apenas treino (2021-2023H1) e validação (2023H2-2024),
    servindo de gate antes da promoção de best_spec.json. O teste cego (2025+)
    só é calculado quando `include_blind_test=True` após o congelamento.
    """
    targets = (target_fn or generate_targets)(spec, ext_data)
    train, _ = _metrics(ext_data, targets, TRAIN_START, TRAIN_END)
    val, _ = _metrics(ext_data, targets, VAL_START, VAL_END)
    dev, _ = _metrics(ext_data, targets, TRAIN_START, VAL_END)
    out = {
        "symbols": list(ext_data.keys()),
        "ext8_train_return": train["total_return_pct"],
        "ext8_train_sharpe": train["sharpe"],
        "ext8_val_return": val["total_return_pct"],
        "ext8_val_sharpe": val["sharpe"],
        "ext8_val_dd": val["max_drawdown_pct"],
        "ext8_val_trades": val["trades"],
        "ext8_dev_return": dev["total_return_pct"],
    }
    if include_blind_test:
        blind, _ = _metrics(ext_data, targets, BLIND_TEST_START, None)
        out["ext8_blind_return"] = blind["total_return_pct"]
        out["ext8_blind_sharpe"] = blind["sharpe"]
        out["ext8_blind_dd"] = blind["max_drawdown_pct"]
        out["ext8_blind_trades"] = blind["trades"]
    return out
