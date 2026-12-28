"""Modo Consultivo (Advisory): gera dossiê quantitativo completo para análise por IA, sem executar ordens.

Este módulo nunca envia ordens nem altera bancos SQLite:
1. Lê o histórico OHLCV fechado, preços spot atuais e o estado somente-leitura das carteiras.
2. Calcula indicadores multi-horizonte, regimes, distâncias exatas aos gatilhos, amplitude de mercado e correlação.
3. Simula quais ordens cada modelo sugeriria hoje (ou por que recomenda manter/caixa) e anexa o histórico OOS auditado.
4. Grava um arquivo Markdown auto-contido (`advisory/latest_briefing.md`) pronto para enviar a qualquer IA,
   ou consulta diretamente o provedor de LLM configurado no `.env` (`--ask-ai`).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from crypto_lab.data import DATA_DIR, EXTENDED_SYMBOLS, SYMBOLS, load_ohlcv
from crypto_lab.engine import FEE, SLIPPAGE
from crypto_lab.paper.audit import _order_symbols, _read_raw_db, discover_paper_dbs
from crypto_lab.paper.broker import fetch_live_prices
from crypto_lab.paper.live import DEFAULT_LIVE_MAX_CAPITAL_USDT
from crypto_lab.paper.runner import (
    MIN_TRADE_USDT,
    STATE_DIR,
    STRATEGIES,
    WEIGHT_EPS,
    compute_targets,
    latest_common_candle,
    resolve_research_spec,
)
from crypto_lab.research.signals import atr_wilder, supertrend_signal
from crypto_lab.strategies import rsi_wilder

ROOT = Path(__file__).resolve().parents[3]
ADVISORY_DIR = ROOT / "advisory"
RESEARCH_DIR = ROOT / "research"
BINANCE_MIN_NOTIONAL_USDT = 5.0

ADVISOR_SYSTEM_PROMPT = """Você é um Consultor Quantitativo Sênior e Gestor de Risco especializado em criptomoedas no mercado Spot (sem alavancagem e sem short).
Você receberá um dossiê completo gerado pelo laboratório `crypto-trading-lab`, contendo:
- Panorama técnico, retornos em múltiplos horizontes, volatilidade, ATR, RSI, força relativa contra o BTC, amplitude e correlação;
- Distância percentual exata de cada ativo até os gatilhos de entrada/saída e filtros de regime (SMA150/SMA200, Keltner, Donchian, EMA, SuperTrend);
- As últimas 10 velas diárias fechadas e a variação intradiária até o preço spot atual;
- O estado atual das carteiras, o histórico validado fora da amostra (OOS 2025-2026) de cada modelo e as movimentações sugeridas hoje.

Analise todos os números com rigor e responda em português estruturando sua orientação em:
1. **Diagnóstico do Regime e Estrutura de Mercado:** o que os dados mostram hoje (tendência macro, curto prazo, volatilidade, volume e risco).
2. **Avaliação das Sugestões dos Modelos:** se você concorda com a recomendação atual dos modelos (comprar, vender ou manter caixa), destacando convergências, divergências e eventuais armadilhas (falsos rompimentos, falta de força relativa, risco de violinada ou restrição de MIN_NOTIONAL de 5 USDT na Binance).
3. **Orientação Prática de Ação para Hoje:** instrução clara e direta do que o operador deve fazer agora com seu capital (ex.: manter 100% em USDT, executar compra/venda total ou parcial, etc.).
4. **Mapa de Gatilhos para os Próximos Dias:** quais níveis exatos de preço (especialmente no BTC e nos pares líderes) mudariam essa decisão e merecem alerta."""


def _fmt(x: float | None, nd: int = 2, signed: bool = False) -> str:
    if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))):
        return "—"
    spec = f"{'+' if signed else ''},.{nd}f"
    return format(float(x), spec).replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_pct(x: float | None, nd: int = 2, signed: bool = True) -> str:
    if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))):
        return "—"
    return f"{_fmt(x, nd, signed=signed)}%"


def _pct_change(series: pd.Series, bars: int) -> float | None:
    if len(series) <= bars:
        return None
    prev = float(series.iloc[-1 - bars])
    cur = float(series.iloc[-1])
    return ((cur / prev) - 1.0) * 100.0 if prev > 0 else None


def _dist_pct(price: float, level: float | None) -> float | None:
    if level is None or np.isnan(level) or level <= 0:
        return None
    return (price / level - 1.0) * 100.0


@dataclass
class ProposedOrder:
    symbol: str
    side: str
    qty: float
    ref_price: float
    est_fill_price: float
    gross_usdt: float
    est_fee_usdt: float
    net_cash_delta_usdt: float
    target_weight_pct: float
    current_weight_pct: float
    passes_binance_min_notional: bool
    note: str = ""


@dataclass
class ModelAdvisoryView:
    label: str
    strategy_id: str
    source_desc: str
    mode: str
    universe_symbols: list[str]
    capital_initial: float
    cash_usdt: float
    positions_value_usdt: float
    equity_usdt: float
    pnl_pct: float
    drawdown_pct: float
    max_drawdown_limit_pct: float
    kill_switch: bool
    last_processed_candle: str | None
    current_positions: dict[str, dict]
    prev_targets: dict[str, float]
    new_targets: dict[str, float]
    action: str  # "HOLD" | "REBALANCE"
    proposed_orders: list[ProposedOrder] = field(default_factory=list)
    skipped_notes: list[str] = field(default_factory=list)
    rule_diagnostics: list[str] = field(default_factory=list)
    historical_metrics: dict | None = None


def _load_leaderboard_lookup(research_dir: Path = RESEARCH_DIR) -> dict[str, dict]:
    """Carrega métricas históricas auditadas de `leaderboard.csv` e `ensemble_summary.csv`."""
    out: dict[str, dict] = {}
    lb_path = research_dir / "leaderboard.csv"
    if lb_path.exists():
        df = pd.read_csv(lb_path)
        for _, row in df.iterrows():
            name = str(row.get("name", "")).strip()
            if name:
                out[name] = row.to_dict()
                out[name.lower()] = row.to_dict()
    ens_path = research_dir / "ensemble_summary.csv"
    if ens_path.exists():
        df_e = pd.read_csv(ens_path)
        for _, row in df_e.iterrows():
            name = str(row.get("estrategia", "")).strip()
            if name and name not in out:
                out[name] = {
                    "name": name,
                    "status": row.get("status_gates_core4"),
                    "train_return_pct": row.get("train_return_pct"),
                    "train_sharpe": row.get("train_sharpe"),
                    "train_max_dd_pct": row.get("train_max_dd_pct"),
                    "oos_return_pct": row.get("oos_return_pct"),
                    "oos_sharpe": row.get("oos_sharpe"),
                    "oos_max_dd_pct": row.get("oos_max_dd_pct"),
                    "ex_sol_oos_return_pct": row.get("ex_sol_oos_return_pct"),
                    "stress2x_oos_return_pct": row.get("stress2x_oos_return_pct"),
                    "ext8_oos_return": row.get("ext8_oos_return_pct"),
                    "ext8_oos_sharpe": row.get("ext8_oos_sharpe"),
                    "ext8_oos_dd": row.get("ext8_oos_dd_pct"),
                }
                out[name.lower()] = out[name]
    return out


def compute_asset_diagnostics(df_full: pd.DataFrame, btc_full: pd.DataFrame, candle: pd.Timestamp, live_price: float) -> dict:
    """Calcula todos os indicadores técnicos e estatísticos de um ativo até a vela fechada `candle`."""
    df = df_full[df_full.index <= candle].copy()
    btc = btc_full[btc_full.index <= candle].copy()
    close = df["close"]
    btc_close = btc["close"]
    c_last = float(close.iloc[-1])

    sma100_s = close.rolling(100, min_periods=100).mean()
    sma150_s = close.rolling(150, min_periods=150).mean()
    sma200_s = close.rolling(200, min_periods=200).mean()
    sma100 = float(sma100_s.iloc[-1]) if pd.notna(sma100_s.iloc[-1]) else None
    sma150 = float(sma150_s.iloc[-1]) if pd.notna(sma150_s.iloc[-1]) else None
    sma200 = float(sma200_s.iloc[-1]) if pd.notna(sma200_s.iloc[-1]) else None
    sma200_slope20 = (
        ((float(sma200_s.iloc[-1]) / float(sma200_s.iloc[-21])) - 1.0) * 100.0
        if len(sma200_s) > 21 and pd.notna(sma200_s.iloc[-1]) and pd.notna(sma200_s.iloc[-21])
        else None
    )

    ema10 = float(close.ewm(span=10, adjust=False, min_periods=10).mean().iloc[-1]) if len(close) >= 10 else None
    ema20 = float(close.ewm(span=20, adjust=False, min_periods=20).mean().iloc[-1]) if len(close) >= 20 else None
    ema50 = float(close.ewm(span=50, adjust=False, min_periods=50).mean().iloc[-1]) if len(close) >= 50 else None
    ema100 = float(close.ewm(span=100, adjust=False, min_periods=100).mean().iloc[-1]) if len(close) >= 100 else None

    atr14_s = atr_wilder(df, 14)
    atr20_s = atr_wilder(df, 20)
    atr14 = float(atr14_s.iloc[-1]) if pd.notna(atr14_s.iloc[-1]) else None
    atr20 = float(atr20_s.iloc[-1]) if pd.notna(atr20_s.iloc[-1]) else None

    keltner_upper = (ema50 + 2.5 * atr20) if (ema50 is not None and atr20 is not None) else None
    keltner_exit = (ema50 - 0.5 * atr20) if (ema50 is not None and atr20 is not None) else None

    donch_hi20_s = df["high"].shift(1).rolling(20, min_periods=20).max()
    donch_lo10_s = df["low"].shift(1).rolling(10, min_periods=10).min()
    donch_hi20 = float(donch_hi20_s.iloc[-1]) if pd.notna(donch_hi20_s.iloc[-1]) else None
    donch_lo10 = float(donch_lo10_s.iloc[-1]) if pd.notna(donch_lo10_s.iloc[-1]) else None

    st14 = float(supertrend_signal(df, 14, 3.5).iloc[-1]) if len(df) >= 20 else 0.0
    rsi14_s = rsi_wilder(close, 14)
    rsi4_s = rsi_wilder(close, 4)
    rsi14 = float(rsi14_s.iloc[-1]) if pd.notna(rsi14_s.iloc[-1]) else None
    rsi4 = float(rsi4_s.iloc[-1]) if pd.notna(rsi4_s.iloc[-1]) else None

    # Bollinger(20, 2.0) e percentil de compressão (squeeze 120d)
    bb_mid = close.rolling(20, min_periods=20).mean()
    bb_sd = close.rolling(20, min_periods=20).std(ddof=0)
    bb_width = (4.0 * bb_sd) / bb_mid
    bb_w_now = float(bb_width.iloc[-1]) * 100.0 if pd.notna(bb_width.iloc[-1]) else None
    bb_pct120 = None
    if len(bb_width.dropna()) >= 40:
        recent_w = bb_width.dropna().iloc[-120:]
        bb_pct120 = float((recent_w <= recent_w.iloc[-1]).mean() * 100.0)

    rets_d = close.pct_change()
    vol20_d = float(rets_d.iloc[-20:].std(ddof=1)) if len(rets_d.dropna()) >= 20 else None
    vol20_ann = vol20_d * np.sqrt(365.0) * 100.0 if vol20_d is not None else None
    vol60_ann = float(rets_d.iloc[-60:].std(ddof=1) * np.sqrt(365.0) * 100.0) if len(rets_d.dropna()) >= 60 else None

    ret20 = _pct_change(close, 20)
    ret30 = _pct_change(close, 30)
    btc_ret20 = _pct_change(btc_close, 20)
    btc_ret30 = _pct_change(btc_close, 30)

    win365 = df.iloc[-365:] if len(df) >= 2 else df
    hi365 = float(win365["high"].max())
    lo365 = float(win365["low"].min())
    range_pos_365 = ((c_last - lo365) / (hi365 - lo365) * 100.0) if hi365 > lo365 else 50.0

    vol_ma20 = float(df["volume"].iloc[-20:].mean()) if len(df) >= 20 else float(df["volume"].mean())
    vol_ratio = (float(df["volume"].iloc[-1]) / vol_ma20) if vol_ma20 > 0 else 1.0

    risk_mom_20 = ((ret20 / 100.0) / vol20_d) if (ret20 is not None and vol20_d and vol20_d > 1e-12) else None

    return {
        "close": c_last,
        "live_price": live_price,
        "intraday_vs_close_pct": ((live_price / c_last) - 1.0) * 100.0 if c_last > 0 else 0.0,
        "ret_1d": _pct_change(close, 1),
        "ret_7d": _pct_change(close, 7),
        "ret_20d": ret20,
        "ret_30d": ret30,
        "ret_60d": _pct_change(close, 60),
        "ret_90d": _pct_change(close, 90),
        "ret_180d": _pct_change(close, 180),
        "ret_365d": _pct_change(close, 365),
        "dd_from_365d_high_pct": ((c_last / hi365) - 1.0) * 100.0 if hi365 > 0 else 0.0,
        "high_365d": hi365,
        "low_365d": lo365,
        "range_pos_365d_pct": range_pos_365,
        "vol20_ann_pct": vol20_ann,
        "vol60_ann_pct": vol60_ann,
        "atr14": atr14,
        "atr20": atr20,
        "atr20_pct": (atr20 / c_last * 100.0) if (atr20 is not None and c_last > 0) else None,
        "rs20_vs_btc_pp": (ret20 - btc_ret20) if (ret20 is not None and btc_ret20 is not None) else None,
        "rs30_vs_btc_pp": (ret30 - btc_ret30) if (ret30 is not None and btc_ret30 is not None) else None,
        "risk_mom_score_20d": risk_mom_20,
        "vol_ratio_20d": vol_ratio,
        "sma100": sma100,
        "sma150": sma150,
        "sma200": sma200,
        "sma200_slope20_pct": sma200_slope20,
        "dist_sma150_pct": _dist_pct(c_last, sma150),
        "dist_sma200_pct": _dist_pct(c_last, sma200),
        "ema10": ema10,
        "ema20": ema20,
        "ema50": ema50,
        "ema100": ema100,
        "keltner_upper": keltner_upper,
        "keltner_exit": keltner_exit,
        "dist_keltner_upper_pct": _dist_pct(c_last, keltner_upper),
        "donch_hi20": donch_hi20,
        "donch_lo10": donch_lo10,
        "dist_donch_hi20_pct": _dist_pct(c_last, donch_hi20),
        "supertrend_state": "ALTA" if st14 > 0.5 else "BAIXA",
        "rsi14": rsi14,
        "rsi4": rsi4,
        "bb_width_pct": bb_w_now,
        "bb_squeeze_pctile_120d": bb_pct120,
    }


def compute_breadth_and_correlation(all_data_1d: dict[str, pd.DataFrame], candle: pd.Timestamp) -> dict:
    """Calcula amplitude (breadth) e correlação média de 30 dias em todos os pares disponíveis."""
    syms = list(all_data_1d.keys())
    above_sma200 = 0
    above_ema50 = 0
    pos_20d = 0
    rets_30: dict[str, pd.Series] = {}

    for s in syms:
        df = all_data_1d[s]
        sub = df[df.index <= candle]
        if len(sub) < 35:
            continue
        c = sub["close"]
        if len(c) >= 200 and float(c.iloc[-1]) > float(c.rolling(200).mean().iloc[-1]):
            above_sma200 += 1
        if len(c) >= 50 and float(c.iloc[-1]) > float(c.ewm(span=50, adjust=False).mean().iloc[-1]):
            above_ema50 += 1
        if len(c) > 20 and float(c.iloc[-1]) > float(c.iloc[-21]):
            pos_20d += 1
        rets_30[s] = c.pct_change().iloc[-30:]

    n = max(len(syms), 1)
    avg_corr = None
    if len(rets_30) >= 2:
        corr_mat = pd.DataFrame(rets_30).corr()
        vals = corr_mat.to_numpy()[np.triu_indices_from(corr_mat.to_numpy(), k=1)]
        vals = vals[~np.isnan(vals)]
        if len(vals):
            avg_corr = float(np.mean(vals))

    return {
        "n_assets": len(syms),
        "symbols": syms,
        "above_sma200": above_sma200,
        "above_sma200_pct": above_sma200 / n * 100.0,
        "above_ema50": above_ema50,
        "above_ema50_pct": above_ema50 / n * 100.0,
        "positive_20d": pos_20d,
        "positive_20d_pct": pos_20d / n * 100.0,
        "avg_pairwise_corr_30d": avg_corr,
    }


def _explain_spec_rules(spec, asset_diag: dict[str, dict], candle: pd.Timestamp, symbols: list[str], data_sub: dict[str, pd.DataFrame]) -> list[str]:
    """Gera explicação causal passo a passo do porquê um spec/ensemble gerou seus pesos hoje."""
    from crypto_lab.research.ensemble import EnsembleSpec
    from crypto_lab.research.signals import _regime_ok, generate_targets

    notes: list[str] = []
    if isinstance(spec, EnsembleSpec):
        notes.append(f"Portfólio combinado ({len(spec.components)} sub-modelos): {spec.description}")
        for comp_spec, w in spec.components:
            comp_row = generate_targets(comp_spec, {s: df[df.index <= candle] for s, df in data_sub.items()}).loc[candle]
            active_c = [f"{s.split('/')[0]}={float(comp_row[s]) * 100:.1f}%" for s in symbols if float(comp_row[s]) > WEIGHT_EPS]
            vote = ", ".join(active_c) if active_c else "100% CAIXA"
            notes.append(f"Componente {w * 100:.0f}% `{comp_spec.name}` ({comp_spec.signal_type}) votou: {vote}")
        return notes

    notes.append(f"Hipótese: {spec.hypothesis}")
    p_str = ", ".join(f"{k}={v}" for k, v in spec.params.items())
    notes.append(
        f"Configuração: família=`{spec.signal_type}` ({p_str}) | regime=`{spec.regime_filter}` "
        f"(janela={spec.regime_window}, buffer={spec.regime_buffer * 100:.1f}%) | "
        f"força_relativa=`{spec.rs_filter}` ({spec.rs_window}d) | "
        f"stop_atr={spec.atr_stop_mult or 'nenhum'} | sizing=`{spec.sizing_mode}`"
        + (f" (target_vol={spec.target_vol * 100:.0f}%)" if spec.target_vol else "")
    )

    btc_df = data_sub.get("BTC/USDT")
    if spec.regime_filter == "btc_sma" and btc_df is not None:
        b_sub = btc_df[btc_df.index <= candle]
        reg_ok = bool(_regime_ok(b_sub, spec, b_sub).iloc[-1])
        sma_val = float(b_sub["close"].rolling(spec.regime_window).mean().iloc[-1])
        up_trig = sma_val * (1.0 + spec.regime_buffer)
        dn_trig = sma_val * (1.0 - spec.regime_buffer)
        b_close = float(b_sub["close"].iloc[-1])
        if reg_ok:
            notes.append(
                f"Filtro Macro BTC: **LIGADO** (BTC={_fmt(b_close)} > gatilho de saída {_fmt(dn_trig)}; SMA{spec.regime_window}={_fmt(sma_val)})."
            )
        else:
            gap_up = ((up_trig / b_close) - 1.0) * 100.0 if b_close > 0 else 0.0
            notes.append(
                f"Filtro Macro BTC: **DESLIGADO / BLOQUEANDO COMPRAS** (BTC={_fmt(b_close)} abaixo da SMA{spec.regime_window}={_fmt(sma_val)}; "
                f"precisa fechar acima de {_fmt(up_trig)} [+{_fmt(gap_up, 1)}%] para liberar entradas)."
            )

    if spec.signal_type in ("dual_momentum", "risk_adj_momentum"):
        wday_names = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
        is_sun = candle.weekday() == 6
        notes.append(
            f"Calendário de rotação semanal: vela fechada é de **{wday_names[candle.weekday()]}** "
            f"({'DIA DE REAVALIAÇÃO SEMANAL' if is_sun else 'mantém seleção do último domingo até o próximo domingo'})."
        )
        lb = int(spec.params["lookback"])
        scores: list[tuple[str, float, float]] = []
        for s in symbols:
            c = data_sub[s][data_sub[s].index <= candle]["close"]
            if len(c) > lb:
                rt = (float(c.iloc[-1]) / float(c.iloc[-1 - lb]) - 1.0) * 100.0
                if spec.signal_type == "risk_adj_momentum":
                    vl = int(spec.params["vol_lookback"])
                    sd = float(c.pct_change().iloc[-vl:].std(ddof=1))
                    sc = (rt / 100.0) / sd if sd > 1e-12 else 0.0
                else:
                    sc = rt
                scores.append((s, sc, rt))
        scores.sort(key=lambda x: x[1], reverse=True)
        rank_txt = ", ".join(
            f"{i}º {s.split('/')[0]} (score={_fmt(sc, 2)}, ret{lb}d={_fmt_pct(rt)})"
            for i, (s, sc, rt) in enumerate(scores, 1)
        )
        notes.append(f"Ranking atual ({spec.signal_type}): {rank_txt}.")
    return notes


def _simulate_proposed_orders(
    symbols: list[str],
    prev_targets: dict[str, float],
    new_targets: dict[str, float],
    prices: dict[str, float],
    cash: float,
    qty: dict[str, float],
    kill_switch: bool,
    fee: float = FEE,
    slippage: float = SLIPPAGE,
) -> tuple[str, list[ProposedOrder], list[str]]:
    """Calcula as ordens exatas que `PaperTrader._rebalance` executaria, sem mutar nada."""
    equity = cash + sum(qty.get(s, 0.0) * prices[s] for s in symbols)
    changed = any(abs(new_targets[s] - prev_targets.get(s, 0.0)) > WEIGHT_EPS for s in symbols)
    if not changed:
        return "HOLD", [], []

    orders: list[ProposedOrder] = []
    skipped: list[str] = []
    sim_cash = float(cash)
    sim_qty = {s: float(qty.get(s, 0.0)) for s in symbols}
    desired_qty = {s: (new_targets[s] * equity / prices[s]) if prices[s] > 0 else 0.0 for s in symbols}
    cur_weights = {s: ((sim_qty[s] * prices[s] / equity) * 100.0 if equity > 0 else 0.0) for s in symbols}

    # 1) Vendas
    for s in symbols:
        if new_targets[s] <= WEIGHT_EPS and sim_qty[s] > 0:
            q_sell = sim_qty[s]
        elif sim_qty[s] > desired_qty[s] * (1 + 1e-9) and (sim_qty[s] - desired_qty[s]) * prices[s] >= MIN_TRADE_USDT:
            q_sell = sim_qty[s] - desired_qty[s]
        else:
            continue
        fill_px = prices[s] * (1.0 - slippage)
        gross = q_sell * fill_px
        fee_val = gross * fee
        net_delta = gross - fee_val
        sim_cash += net_delta
        sim_qty[s] = max(sim_qty[s] - q_sell, 0.0)
        orders.append(
            ProposedOrder(
                symbol=s,
                side="SELL",
                qty=q_sell,
                ref_price=prices[s],
                est_fill_price=fill_px,
                gross_usdt=gross,
                est_fee_usdt=fee_val,
                net_cash_delta_usdt=net_delta,
                target_weight_pct=new_targets[s] * 100.0,
                current_weight_pct=cur_weights[s],
                passes_binance_min_notional=gross >= BINANCE_MIN_NOTIONAL_USDT,
                note="" if gross >= BINANCE_MIN_NOTIONAL_USDT else f"Atenção: abaixo de MIN_NOTIONAL ({BINANCE_MIN_NOTIONAL_USDT:.2f} USDT)",
            )
        )

    # 2) Compras
    buys: list[tuple[str, float]] = []
    for s in symbols:
        if new_targets[s] > WEIGHT_EPS and desired_qty[s] > sim_qty[s] * (1 + 1e-9):
            q_buy = desired_qty[s] - sim_qty[s]
            if q_buy * prices[s] < MIN_TRADE_USDT and equity >= 100.0:
                skipped.append(f"{s}: ajuste de {q_buy * prices[s]:.2f} USDT ignorado (< {MIN_TRADE_USDT:.2f} USDT)")
                continue
            if kill_switch:
                skipped.append(f"{s}: COMPRA BLOQUEADA pelo kill switch ativo")
                continue
            buys.append((s, q_buy))

    unit_cost_mult = (1.0 + slippage) * (1.0 + fee)
    total_cost = sum(q * prices[s] * unit_cost_mult for s, q in buys)
    scale = min(1.0, sim_cash / total_cost) if total_cost > 0 else 1.0

    for s, q_buy in buys:
        q_eff = q_buy * scale
        if q_eff <= 0:
            continue
        fill_px = prices[s] * (1.0 + slippage)
        gross = q_eff * fill_px
        fee_val = gross * fee
        net_delta = -(gross + fee_val)
        sim_cash = max(sim_cash + net_delta, 0.0)
        orders.append(
            ProposedOrder(
                symbol=s,
                side="BUY",
                qty=q_eff,
                ref_price=prices[s],
                est_fill_price=fill_px,
                gross_usdt=gross,
                est_fee_usdt=fee_val,
                net_cash_delta_usdt=net_delta,
                target_weight_pct=new_targets[s] * 100.0,
                current_weight_pct=cur_weights[s],
                passes_binance_min_notional=gross >= BINANCE_MIN_NOTIONAL_USDT,
                note="" if gross >= BINANCE_MIN_NOTIONAL_USDT else f"Atenção: abaixo de MIN_NOTIONAL ({BINANCE_MIN_NOTIONAL_USDT:.2f} USDT)",
            )
        )

    return "REBALANCE", orders, skipped


def _resolve_any_spec(strategy_name: str, research_dir: Path = RESEARCH_DIR):
    """Resolve StrategySpec ou EnsembleSpec a partir de `research:<slug>`."""
    if not strategy_name.startswith("research:"):
        return None
    slug = strategy_name.split(":", 1)[1]
    try:
        return resolve_research_spec(slug)
    except FileNotFoundError:
        from crypto_lab.research.ensemble import load_ensemble

        for cand in (research_dir / "ensembles" / f"{slug}.json", research_dir / "ensemble_spec.json"):
            if cand.exists():
                ens = load_ensemble(cand)
                if cand.name != "ensemble_spec.json" or ens.slug == slug or slug == "ensemble":
                    return ens
        raise


def preview_from_db(
    db_path: Path,
    all_data_1d: dict[str, pd.DataFrame],
    prices: dict[str, float],
    candle: pd.Timestamp,
    asset_diag: dict[str, dict],
    lb_lookup: dict[str, dict],
) -> ModelAdvisoryView:
    """Gera a visão consultiva somente-leitura de um banco existente em `paper_state/`."""
    raw = _read_raw_db(db_path)
    if raw is None or raw["meta"].get("initialized") != "1":
        raise ValueError(f"Banco não inicializado: {db_path}")

    meta = raw["meta"]
    strategy = meta["strategy"]
    mode = meta.get("mode", "local")
    symbols = _order_symbols(list(raw["positions"].keys()) or list(raw["targets"].keys()) or list(SYMBOLS))
    sub_data = {s: all_data_1d[s] for s in symbols if s in all_data_1d}

    spec = _resolve_any_spec(strategy)
    new_targets = compute_targets(strategy, sub_data, candle, spec=spec)
    prev_targets = {s: float(raw["targets"].get(s, 0.0)) for s in symbols}
    qty = {s: float(raw["positions"].get(s, {}).get("qty", 0.0)) for s in symbols}
    cash = float(meta.get("cash", meta.get("initial_capital", 10_000.0)))
    init_cap = float(meta.get("initial_capital", 10_000.0))
    pos_val = sum(qty[s] * prices[s] for s in symbols)
    equity = cash + pos_val
    peak = max(float(meta.get("peak_equity", equity)), equity)
    dd_pct = (equity / peak - 1.0) * 100.0 if peak > 0 else 0.0
    max_dd_lim = -float(meta.get("max_drawdown", 0.25)) * 100.0
    kill = meta.get("kill_switch") == "1"
    last_proc = raw["processed"][-1]["candle_open_utc"] if raw["processed"] else None

    action, orders, skipped = _simulate_proposed_orders(
        symbols=symbols,
        prev_targets=prev_targets,
        new_targets=new_targets,
        prices=prices,
        cash=cash,
        qty=qty,
        kill_switch=kill,
    )

    cur_pos_view = {}
    for s in symbols:
        q = qty[s]
        cb = float(raw["positions"].get(s, {}).get("cost_basis", 0.0))
        val = q * prices[s]
        cur_pos_view[s] = {
            "qty": q,
            "cost_basis": cb,
            "value_usdt": val,
            "pnl_usdt": (val - cb) if q > 0 else 0.0,
            "weight_pct": (val / equity * 100.0) if equity > 0 else 0.0,
        }

    if spec is not None:
        rules = _explain_spec_rules(spec, asset_diag, candle, symbols, sub_data)
    else:
        rules = [f"Estratégia baseline `{strategy}` em velas diárias (`1d`)."]

    clean_key = strategy.replace("research:", "")
    hist = lb_lookup.get(clean_key) or lb_lookup.get(clean_key.lower())

    return ModelAdvisoryView(
        label=f"{clean_key} ({mode})",
        strategy_id=strategy,
        source_desc=f"Banco `{db_path.name}`",
        mode=mode,
        universe_symbols=symbols,
        capital_initial=init_cap,
        cash_usdt=cash,
        positions_value_usdt=pos_val,
        equity_usdt=equity,
        pnl_pct=((equity / init_cap) - 1.0) * 100.0 if init_cap > 0 else 0.0,
        drawdown_pct=dd_pct,
        max_drawdown_limit_pct=max_dd_lim,
        kill_switch=kill,
        last_processed_candle=last_proc,
        current_positions=cur_pos_view,
        prev_targets=prev_targets,
        new_targets=new_targets,
        action=action,
        proposed_orders=orders,
        skipped_notes=skipped,
        rule_diagnostics=rules,
        historical_metrics=hist,
    )


def preview_standalone_trader(
    trader,
    all_data_1d: dict[str, pd.DataFrame],
    prices: dict[str, float],
    candle: pd.Timestamp,
    asset_diag: dict[str, dict],
    lb_lookup: dict[str, dict],
) -> ModelAdvisoryView:
    """Gera visão consultiva de um `PaperTrader` sem inicializar nem gravar no banco SQLite."""
    db_path = trader.store.path
    if db_path.exists() and trader.store.initialized:
        return preview_from_db(db_path, all_data_1d, prices, candle, asset_diag, lb_lookup)

    symbols = list(trader.symbols)
    sub_data = {s: all_data_1d[s] for s in symbols if s in all_data_1d}
    new_targets = compute_targets(trader.strategy, sub_data, candle, spec=trader.spec)
    prev_targets = {s: 0.0 for s in symbols}
    qty = {s: 0.0 for s in symbols}
    cash = float(trader.capital)

    action, orders, skipped = _simulate_proposed_orders(
        symbols=symbols,
        prev_targets=prev_targets,
        new_targets=new_targets,
        prices=prices,
        cash=cash,
        qty=qty,
        kill_switch=False,
    )
    rules = (
        _explain_spec_rules(trader.spec, asset_diag, candle, symbols, sub_data)
        if trader.spec is not None
        else [f"Estratégia baseline `{trader.strategy}` em velas diárias (`1d`)."]
    )
    clean_key = trader.strategy.replace("research:", "")
    hist = lb_lookup.get(clean_key) or lb_lookup.get(clean_key.lower())
    cur_pos_view = {
        s: {"qty": 0.0, "cost_basis": 0.0, "value_usdt": 0.0, "pnl_usdt": 0.0, "weight_pct": 0.0}
        for s in symbols
    }
    return ModelAdvisoryView(
        label=f"{clean_key} ({trader.mode} · simulação inicial)",
        strategy_id=trader.strategy,
        source_desc=f"Simulação sem banco gravado (capital={_fmt(cash)} USDT)",
        mode=trader.mode,
        universe_symbols=symbols,
        capital_initial=cash,
        cash_usdt=cash,
        positions_value_usdt=0.0,
        equity_usdt=cash,
        pnl_pct=0.0,
        drawdown_pct=0.0,
        max_drawdown_limit_pct=-trader.max_drawdown * 100.0,
        kill_switch=False,
        last_processed_candle=None,
        current_positions=cur_pos_view,
        prev_targets=prev_targets,
        new_targets=new_targets,
        action=action,
        proposed_orders=orders,
        skipped_notes=skipped,
        rule_diagnostics=rules,
        historical_metrics=hist,
    )


def default_recommended_views(
    all_data_1d: dict[str, pd.DataFrame],
    prices: dict[str, float],
    candle: pd.Timestamp,
    asset_diag: dict[str, dict],
    lb_lookup: dict[str, dict],
    reference_capital: float = 15.0,
) -> list[ModelAdvisoryView]:
    """Quando não há bancos em `paper_state/`, avalia automaticamente os modelos aprovados de referência."""
    from crypto_lab.research.dsl import StrategySpec

    refs = [
        "risk_mom_20_20_top2_btc150_buf2_invvol",
        "keltner_50_20_b25_btc_sma200",
        "dual_momentum_30_top2_asset_sma200_atr3",
        "ema_10_50_btc_sma200",
        "ensemble_diversified",
    ]
    views: list[ModelAdvisoryView] = []
    symbols = [s for s in SYMBOLS if s in all_data_1d]
    sub_data = {s: all_data_1d[s] for s in symbols}

    for ref in refs:
        try:
            spec = _resolve_any_spec(f"research:{ref}")
        except Exception:
            continue
        if spec is None:
            continue
        strat_id = f"research:{spec.slug}"
        new_targets = compute_targets(strat_id, sub_data, candle, spec=spec)
        prev_targets = {s: 0.0 for s in symbols}
        qty = {s: 0.0 for s in symbols}
        action, orders, skipped = _simulate_proposed_orders(
            symbols=symbols,
            prev_targets=prev_targets,
            new_targets=new_targets,
            prices=prices,
            cash=reference_capital,
            qty=qty,
            kill_switch=False,
        )
        rules = _explain_spec_rules(spec, asset_diag, candle, symbols, sub_data)
        hist = lb_lookup.get(spec.name) or lb_lookup.get(spec.slug)
        cur_pos_view = {
            s: {"qty": 0.0, "cost_basis": 0.0, "value_usdt": 0.0, "pnl_usdt": 0.0, "weight_pct": 0.0}
            for s in symbols
        }
        kind_lbl = "ensemble" if not isinstance(spec, StrategySpec) else "spec"
        views.append(
            ModelAdvisoryView(
                label=f"{spec.name} ({kind_lbl})",
                strategy_id=strat_id,
                source_desc=f"Modelo de referência (capital base {_fmt(reference_capital)} USDT)",
                mode="advisory",
                universe_symbols=symbols,
                capital_initial=reference_capital,
                cash_usdt=reference_capital,
                positions_value_usdt=0.0,
                equity_usdt=reference_capital,
                pnl_pct=0.0,
                drawdown_pct=0.0,
                max_drawdown_limit_pct=-15.0,
                kill_switch=False,
                last_processed_candle=None,
                current_positions=cur_pos_view,
                prev_targets=prev_targets,
                new_targets=new_targets,
                action=action,
                proposed_orders=orders,
                skipped_notes=skipped,
                rule_diagnostics=rules,
                historical_metrics=hist,
            )
        )
    return views


def render_advisory_markdown(
    all_data_1d: dict[str, pd.DataFrame],
    prices: dict[str, float],
    price_source: str,
    candle: pd.Timestamp,
    asset_diag: dict[str, dict],
    breadth: dict,
    views: list[ModelAdvisoryView],
    user_capital_usdt: float = DEFAULT_LIVE_MAX_CAPITAL_USDT,
    user_question: str | None = None,
) -> str:
    """Renderiza o dossiê completo em Markdown estruturado para consumo humano e por LLMs."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    candle_open_str = candle.strftime("%Y-%m-%d %H:%M:%S UTC")
    candle_close_str = (candle + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S UTC")
    core_syms = [s for s in SYMBOLS if s in asset_diag]
    extra_syms = [s for s in EXTENDED_SYMBOLS if s in asset_diag and s not in core_syms]
    ordered_diag_syms = core_syms + extra_syms

    lines: list[str] = [
        "# Dossiê Quantitativo para Análise e Orientação por IA — Crypto Trading Lab",
        "",
        "> **MODO CONSULTIVO (SEM EXECUÇÃO):** Nenhuma ordem de compra ou venda foi enviada à corretora e nenhum saldo foi alterado.",
        "> Este documento reúne todos os sinais, indicadores, carteiras e métricas de validação para que a IA analise o cenário e oriente a decisão do operador.",
        "",
        "## 1. Contexto Operacional e Regras de Negócio",
        "",
        f"- **Gerado em:** `{now_utc}`",
        f"- **Última vela diária fechada (`1d`):** abertura `{candle_open_str}` · fechamento `{candle_close_str}` (21:00 BRT)",
        f"- **Fonte dos preços atuais:** {price_source}",
        f"- **Capital de referência do operador para execução manual/assistida:** `{_fmt(user_capital_usdt)} USDT`",
        "- **Regras do mercado:** Binance **Spot** apenas (`long` em cripto ou `100% caixa` em `USDT`; **sem alavancagem e sem short**).",
        "- **Premissa anti-lookahead e custos:** sinais calculados no fechamento de `t` para execução na abertura de `t+1`, considerando `0,10%` de taxa + `0,05%` de slippage por operação (`0,30%` ida e volta).",
        f"- **Restrição física da Binance Spot (`MIN_NOTIONAL`):** cada ordem individual nos pares `*/USDT` exige valor mínimo de **`{_fmt(BINANCE_MIN_NOTIONAL_USDT)} USDT`** (ideal manter folga ≥ `6,25–7,50 USDT` por posição ativa para garantir venda mesmo após eventual drawdown de `-15%`).",
        "",
        "---",
        "",
        "## 2. Panorama de Mercado: Preços, Retornos Multi-Horizonte, Risco e Volume",
        "",
        "| Par | Fech. Vela `t` | Preço Atual | Intradia | Ret 1d | Ret 7d | Ret 20d | Ret 30d | Ret 90d | Ret 180d | DD Topo 365d | Vol 20d (an.) | ATR20 (%) | RS 30d vs BTC | Vol Ratio 20d |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in ordered_diag_syms:
        d = asset_diag[s]
        lines.append(
            f"| **{s}** | {_fmt(d['close'], 4)} | {_fmt(d['live_price'], 4)} | {_fmt_pct(d['intraday_vs_close_pct'])} | "
            f"{_fmt_pct(d['ret_1d'])} | {_fmt_pct(d['ret_7d'])} | {_fmt_pct(d['ret_20d'])} | {_fmt_pct(d['ret_30d'])} | "
            f"{_fmt_pct(d['ret_90d'])} | {_fmt_pct(d['ret_180d'])} | {_fmt_pct(d['dd_from_365d_high_pct'], signed=False)} | "
            f"{_fmt_pct(d['vol20_ann_pct'], 1, signed=False)} | {_fmt_pct(d['atr20_pct'], 2, signed=False)} | "
            f"{_fmt(d['rs30_vs_btc_pp'], 1, signed=True)} pp | {_fmt(d['vol_ratio_20d'], 2)}x |"
        )

    lines += [
        "",
        "### Amplitude Interna (Market Breadth) e Correlação",
        "",
        f"- **Universo monitorado no cache:** `{breadth['n_assets']}` pares ({', '.join(breadth['symbols'])})",
        f"- **Ativos acima da `SMA200` (tendência primária de alta):** `{breadth['above_sma200']}/{breadth['n_assets']}` ({_fmt(breadth['above_sma200_pct'], 1)}%)",
        f"- **Ativos acima da `EMA50` (tendência intermediária):** `{breadth['above_ema50']}/{breadth['n_assets']}` ({_fmt(breadth['above_ema50_pct'], 1)}%)",
        f"- **Ativos com retorno positivo em 20 dias:** `{breadth['positive_20d']}/{breadth['n_assets']}` ({_fmt(breadth['positive_20d_pct'], 1)}%)",
        f"- **Correlação média entre pares (últimos 30 dias):** `{_fmt(breadth['avg_pairwise_corr_30d'], 3)}`",
        "",
        "---",
        "",
        "## 3. Mapa Técnico de Regimes, Indicadores e Distância Exata aos Gatilhos",
        "",
        "*Valores negativos em `Dist. SMA200` ou `Dist. Keltner/Donchian` indicam quanto o ativo está abaixo do nível técnico.*",
        "",
        "| Par | SMA150 | SMA200 (Slope 20d) | Dist. SMA200 | EMA10 vs EMA50 | Keltner Compra (`EMA50+2,5ATR`) | Dist. Keltner | Donchian Compra (Máx 20d) | Donchian Saída (Mín 10d) | SuperTrend | RSI(14) / RSI(4) | Squeeze Pctil 120d |",
        "|---|---:|---:|---:|---|---:|---:|---:|---:|---|---:|---:|",
    ]
    for s in ordered_diag_syms:
        d = asset_diag[s]
        ema_state = (
            f"{_fmt(d['ema10'], 2)} > {_fmt(d['ema50'], 2)} (ALTA)"
            if (d["ema10"] is not None and d["ema50"] is not None and d["ema10"] > d["ema50"])
            else f"{_fmt(d['ema10'], 2)} < {_fmt(d['ema50'], 2)} (BAIXA)"
        )
        slope_str = f"{_fmt(d['sma200'], 2)} ({_fmt_pct(d['sma200_slope20_pct'], 1)})"
        rsi_str = f"{_fmt(d['rsi14'], 1)} / {_fmt(d['rsi4'], 1)}"
        sq_str = f"{_fmt(d['bb_squeeze_pctile_120d'], 0)}%" if d["bb_squeeze_pctile_120d"] is not None else "—"
        lines.append(
            f"| **{s}** | {_fmt(d['sma150'], 2)} | {slope_str} | {_fmt_pct(d['dist_sma200_pct'])} | "
            f"{ema_state} | {_fmt(d['keltner_upper'], 2)} | {_fmt_pct(d['dist_keltner_upper_pct'])} | "
            f"{_fmt(d['donch_hi20'], 2)} | {_fmt(d['donch_lo10'], 2)} | {d['supertrend_state']} | {rsi_str} | {sq_str} |"
        )

    # 4. Últimas 10 velas diárias fechadas (Price Action recente)
    lines += [
        "",
        "---",
        "",
        "## 4. Ação de Preço Recente (Últimas 10 Velas Diárias Fechadas)",
        "",
        "| Data (UTC) | BTC Open | BTC High | BTC Low | BTC Close | BTC % | ETH Close (%) | SOL Close (%) | BNB Close (%) | BTC Vol/MA20 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    if "BTC/USDT" in all_data_1d:
        btc_sub = all_data_1d["BTC/USDT"][all_data_1d["BTC/USDT"].index <= candle]
        btc_ret1 = btc_sub["close"].pct_change() * 100.0
        btc_vma20 = btc_sub["volume"].rolling(20, min_periods=1).mean()
        tail_idx = btc_sub.index[-10:]
        other_rets = {
            s: (all_data_1d[s][all_data_1d[s].index <= candle]["close"].pct_change() * 100.0)
            for s in ("ETH/USDT", "SOL/USDT", "BNB/USDT")
            if s in all_data_1d
        }
        for ts in tail_idx:
            brow = btc_sub.loc[ts]
            vr = float(brow["volume"] / btc_vma20.loc[ts]) if btc_vma20.loc[ts] > 0 else 1.0
            cells = []
            for s in ("ETH/USDT", "SOL/USDT", "BNB/USDT"):
                if s in all_data_1d and ts in all_data_1d[s].index:
                    sc_px = float(all_data_1d[s].loc[ts, "close"])
                    sr_pct = float(other_rets[s].loc[ts]) if pd.notna(other_rets[s].loc[ts]) else 0.0
                    cells.append(f"{_fmt(sc_px, 2)} ({_fmt_pct(sr_pct, 1)})")
                else:
                    cells.append("—")
            lines.append(
                f"| `{ts:%Y-%m-%d}` | {_fmt(brow['open'], 2)} | {_fmt(brow['high'], 2)} | {_fmt(brow['low'], 2)} | "
                f"**{_fmt(brow['close'], 2)}** | {_fmt_pct(btc_ret1.loc[ts], 2)} | {cells[0]} | {cells[1]} | {cells[2]} | {_fmt(vr, 2)}x |"
            )

    # 5. Matriz de Consenso dos Modelos
    lines += [
        "",
        "---",
        "",
        "## 5. Consenso dos Modelos e Recomendações de Alocação Hoje",
        "",
        "| Modelo | Origem | Ação Sugerida | BTC | ETH | SOL | BNB | Caixa USDT | Patrimônio Atual | PnL | DD Atual |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    avg_weights = {s: 0.0 for s in SYMBOLS}
    for v in views:
        for s in SYMBOLS:
            avg_weights[s] += v.new_targets.get(s, 0.0)
        cash_w = max(0.0, 1.0 - sum(v.new_targets.values())) * 100.0
        act_lbl = "**REBALANCEAR**" if v.action == "REBALANCE" else "MANTER (HOLD)"
        lines.append(
            f"| `{v.label}` | {v.source_desc} | {act_lbl} | "
            f"{_fmt(v.new_targets.get('BTC/USDT', 0.0) * 100, 1)}% | "
            f"{_fmt(v.new_targets.get('ETH/USDT', 0.0) * 100, 1)}% | "
            f"{_fmt(v.new_targets.get('SOL/USDT', 0.0) * 100, 1)}% | "
            f"{_fmt(v.new_targets.get('BNB/USDT', 0.0) * 100, 1)}% | "
            f"**{_fmt(cash_w, 1)}%** | {_fmt(v.equity_usdt)} | {_fmt_pct(v.pnl_pct)} | {_fmt_pct(v.drawdown_pct, signed=False)} |"
        )
    if len(views) > 1:
        n_v = len(views)
        mean_w = {s: avg_weights[s] / n_v for s in SYMBOLS}
        mean_cash = max(0.0, 1.0 - sum(mean_w.values())) * 100.0
        lines.append(
            f"| **MÉDIA DE CONSENSO ({n_v} modelos)** | — | — | "
            f"**{_fmt(mean_w['BTC/USDT'] * 100, 1)}%** | **{_fmt(mean_w['ETH/USDT'] * 100, 1)}%** | "
            f"**{_fmt(mean_w['SOL/USDT'] * 100, 1)}%** | **{_fmt(mean_w['BNB/USDT'] * 100, 1)}%** | "
            f"**{_fmt(mean_cash, 1)}%** | — | — | — |"
        )

    # 6. Detalhamento individual por modelo (regras, métricas OOS, carteira e ordens propostas)
    lines += [
        "",
        "---",
        "",
        "## 6. Diagnóstico Detalhado e Ordens Sugeridas por Modelo (Não Executadas)",
        "",
    ]
    for idx_v, v in enumerate(views, 1):
        lines.append(f"### 6.{idx_v}. `{v.label}` — Ação: **{v.action}**")
        lines.append("")
        if v.historical_metrics:
            hm = v.historical_metrics
            lines.append(
                f"- **Histórico Auditado (Backtest):** Status=`{hm.get('status', '—')}` · "
                f"Score=`{_fmt(hm.get('research_score'), 3)}` · "
                f"Treino (2021–24)=`{_fmt_pct(hm.get('train_return_pct'))}` (Sharpe `{_fmt(hm.get('train_sharpe'))}`, DD `{_fmt_pct(hm.get('train_max_dd_pct'), signed=False)}`) · "
                f"**OOS (2025–26)=`{_fmt_pct(hm.get('oos_return_pct'))}`** (Sharpe `{_fmt(hm.get('oos_sharpe'))}`, DD `{_fmt_pct(hm.get('oos_max_dd_pct'), signed=False)}`) · "
                f"Ex-SOL OOS=`{_fmt_pct(hm.get('ex_sol_oos_return_pct'))}` · "
                f"Custos 2× OOS=`{_fmt_pct(hm.get('stress2x_oos_return_pct'))}` · "
                f"8 Pares OOS=`{_fmt_pct(hm.get('ext8_oos_return'))}`"
            )
        lines.append(
            f"- **Carteira Atual ({v.source_desc}):** Patrimônio `{_fmt(v.equity_usdt)} USDT` "
            f"(inicial `{_fmt(v.capital_initial)}`, PnL `{_fmt_pct(v.pnl_pct)}`) · "
            f"Caixa `{_fmt(v.cash_usdt)} USDT` · Posições `{_fmt(v.positions_value_usdt)} USDT` · "
            f"DD `{_fmt_pct(v.drawdown_pct, signed=False)}` (limite kill switch `{_fmt_pct(v.max_drawdown_limit_pct, signed=False)}`, "
            f"{'ATIVO' if v.kill_switch else 'inativo'}) · Última vela gravada: `{v.last_processed_candle or 'nenhuma'}`"
        )
        open_pos = [
            f"{s}: {p['qty']:.6f} ({_fmt(p['value_usdt'])} USDT, peso {_fmt(p['weight_pct'], 1)}%, PnL aberto {_fmt(p['pnl_usdt'], signed=True)} USDT)"
            for s, p in v.current_positions.items()
            if p["qty"] > 1e-9
        ]
        lines.append("- **Posições abertas no momento:** " + ("; ".join(open_pos) if open_pos else "Nenhuma (100% em CAIXA USDT)."))

        for diag_line in v.rule_diagnostics:
            lines.append(f"- {diag_line}")

        if v.proposed_orders:
            lines += [
                "",
                "**Movimentações sugeridas por este modelo (pendentes — NÃO executadas):**",
                "",
                "| Lado | Par | Qtd Estimada | Preço Spot Ref | Nocional Bruto (USDT) | Taxa Est. (USDT) | Peso Atual -> Novo | Passa MIN_NOTIONAL (5 USDT)? |",
                "|---|---|---:|---:|---:|---:|---|---:|",
            ]
            for o in v.proposed_orders:
                lado = "COMPRA" if o.side == "BUY" else "VENDA"
                ok_min = "SIM" if o.passes_binance_min_notional else "**NÃO (< 5 USDT)**"
                lines.append(
                    f"| **{lado}** | {o.symbol} | {o.qty:.6f} | {_fmt(o.ref_price, 4)} | "
                    f"{_fmt(o.gross_usdt)} | {_fmt(o.est_fee_usdt, 4)} | "
                    f"{_fmt(o.current_weight_pct, 1)}% -> {_fmt(o.target_weight_pct, 1)}% | {ok_min} |"
                )
        else:
            lines.append("- **Movimentações sugeridas:** **Nenhuma ordem (MANTER / HOLD).** Pesos-alvo não mudaram.")

        for sk in v.skipped_notes:
            lines.append(f"- *Aviso do simulador:* {sk}")
        lines.append("")

    # 7. Simulação prática para o capital real do operador (ex.: 15 USDT)
    lines += [
        "---",
        "",
        f"## 7. Tradução Prática para o Seu Capital de Operação (`{_fmt(user_capital_usdt)} USDT`)",
        "",
        "| Modelo | Alocação Sugerida para o Seu Capital | Viabilidade na Binance Spot (`MIN_NOTIONAL = 5,00 USDT`) |",
        "|---|---|---|",
    ]
    for v in views:
        active_slices = [(s, w) for s, w in v.new_targets.items() if w > WEIGHT_EPS]
        if not active_slices:
            alloc_str = f"100% em CAIXA (`{_fmt(user_capital_usdt)} USDT` livres)"
            feas_str = "Nenhuma ordem necessária hoje"
        else:
            parts = []
            all_ok = True
            for s, w in active_slices:
                usdt_amt = user_capital_usdt * w
                qty_est = usdt_amt / prices[s] if prices[s] > 0 else 0.0
                parts.append(f"{s}: `{_fmt(usdt_amt)} USDT` (~{qty_est:.6f} {s.split('/')[0]}, {_fmt(w * 100, 1)}%)")
                if usdt_amt < BINANCE_MIN_NOTIONAL_USDT * 1.04:
                    all_ok = False
            cash_rem = user_capital_usdt * max(0.0, 1.0 - sum(w for _, w in active_slices))
            if cash_rem > 0.05:
                parts.append(f"Caixa: `{_fmt(cash_rem)} USDT`")
            alloc_str = " · ".join(parts)
            feas_str = "OK (todas as ordens >= 5,20 USDT)" if all_ok else "**ATENÇÃO: fatia abaixo de 5,20 USDT (aumente o capital ou concentre em top_k menor)**"
        lines.append(f"| `{v.label}` | {alloc_str} | {feas_str} |")

    # 8. Prompt final pronto para colar em qualquer IA
    lines += [
        "",
        "---",
        "",
        "## 8. Pedido de Análise para a IA",
        "",
        "Com base em todos os dados quantitativos, indicadores, ação de preço recente e histórico OOS acima, atue como meu **Consultor Quantitativo e Gestor de Risco Spot** e me oriente respondendo:",
        "",
        "1. **Leitura do Cenário Atual:** qual é o diagnóstico objetivo da estrutura de mercado hoje (tendência primária, força de curto prazo, volatilidade, volume e amplitude)?",
        "2. **Avaliação das Recomendações dos Modelos:** faz sentido seguir exatamente a recomendação atual dos modelos acima hoje, ou há algum risco/nuance nos dados (proximidade de gatilho, exaustão de RSI, compressão de volatilidade, falta de volume ou restrição de `MIN_NOTIONAL` para meu capital) que exige cautela?",
        f"3. **O Que Fazer Agora (Plano Prático para `{_fmt(user_capital_usdt)} USDT`):** qual é a sua recomendação direta para hoje (ficar em caixa, comprar, vender ou aguardar confirmação)?",
        "4. **Gatilhos de Monitoramento:** quais níveis exatos de fechamento diário no `BTC/USDT` e nos demais pares mudariam nossa postura nos próximos dias?",
    ]
    if user_question:
        lines += [
            "",
            f"**Pergunta específica adicional do operador:** {user_question.strip()}",
        ]
    lines.append("")
    return "\n".join(lines)


def generate_advisory_briefing(
    state_dir: Path = STATE_DIR,
    data_dir: Path = DATA_DIR,
    out_dir: Path = ADVISORY_DIR,
    explicit_out_path: Path | None = None,
    single_trader=None,
    mode_filter: str = "local",
    user_capital_usdt: float | None = None,
    user_question: str | None = None,
    offline: bool = False,
    refresh: bool = False,
    all_data_override: dict[str, pd.DataFrame] | None = None,
    prices_override: dict[str, float] | None = None,
) -> dict:
    """Gera e grava o dossiê consultivo sem executar ordens. Retorna metadados e texto Markdown."""
    from crypto_lab.data import update_cache

    avail_syms = [s for s in EXTENDED_SYMBOLS if (data_dir / f"{s.replace('/', '')}_1d.csv").exists()]
    if not avail_syms:
        avail_syms = list(SYMBOLS)

    if all_data_override is not None:
        all_data = dict(all_data_override)
    else:
        if refresh and not offline:
            for s in avail_syms:
                update_cache(s, "1d", data_dir)
        all_data = {s: load_ohlcv(s, "1d", data_dir) for s in avail_syms}

    core_data = {s: all_data[s] for s in SYMBOLS if s in all_data}
    candle = latest_common_candle(core_data or all_data)

    if prices_override is not None:
        prices = {s: float(prices_override[s]) for s in all_data if s in prices_override}
        for s in all_data:
            prices.setdefault(s, float(all_data[s].loc[candle, "close"]))
        price_source = "preços fornecidos"
    elif offline:
        prices = {s: float(all_data[s].loc[candle, "close"]) for s in all_data}
        price_source = "último fechamento em cache (--offline)"
    else:
        try:
            prices = fetch_live_prices(list(all_data.keys()))
            price_source = "preço spot ao vivo (Binance)"
        except Exception as exc:
            prices = {s: float(all_data[s].loc[candle, "close"]) for s in all_data}
            price_source = f"cache local (fallback sem rede: {exc})"

    btc_df = all_data["BTC/USDT"]
    asset_diag = {
        s: compute_asset_diagnostics(all_data[s], btc_df, candle, prices[s])
        for s in all_data
    }
    breadth = compute_breadth_and_correlation(all_data, candle)
    lb_lookup = _load_leaderboard_lookup()

    eff_cap = (
        float(user_capital_usdt)
        if user_capital_usdt is not None
        else float(os.environ.get("LIVE_MAX_CAPITAL_USDT", DEFAULT_LIVE_MAX_CAPITAL_USDT))
    )

    views: list[ModelAdvisoryView] = []
    if single_trader is not None:
        views.append(preview_standalone_trader(single_trader, all_data, prices, candle, asset_diag, lb_lookup))
    else:
        dbs = discover_paper_dbs(state_dir, mode=mode_filter)
        for p in dbs:
            try:
                views.append(preview_from_db(p, all_data, prices, candle, asset_diag, lb_lookup))
            except Exception:
                continue
        if not views:
            views = default_recommended_views(all_data, prices, candle, asset_diag, lb_lookup, reference_capital=eff_cap)

    md_text = render_advisory_markdown(
        all_data_1d=all_data,
        prices=prices,
        price_source=price_source,
        candle=candle,
        asset_diag=asset_diag,
        breadth=breadth,
        views=views,
        user_capital_usdt=eff_cap,
        user_question=user_question,
    )

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    radar = None
    if mode_filter == "local" and single_trader is None:
        from crypto_lab.paper.radar import publish_radar, radar_markdown
        radar = publish_radar(out_dir, all_data, candle, views, state_dir, prices, eff_cap)
        marker = "## 8. Pedido de Análise para a IA"
        md_text = md_text.replace(marker, radar_markdown(radar) + marker, 1)
    dated_path = out_dir / f"briefing_{candle:%Y-%m-%d}.md"
    latest_path = explicit_out_path if explicit_out_path is not None else (out_dir / "latest_briefing.md")
    latest_path = Path(latest_path)
    latest_path.parent.mkdir(parents=True, exist_ok=True)

    dated_path.write_text(md_text, encoding="utf-8")
    if latest_path.resolve() != dated_path.resolve():
        latest_path.write_text(md_text, encoding="utf-8")

    return {
        "radar": radar,
        "markdown": md_text,
        "latest_path": latest_path,
        "dated_path": dated_path,
        "candle": candle.strftime("%Y-%m-%d"),
        "price_source": price_source,
        "views": views,
    }


def ask_ai_on_briefing(
    briefing_markdown: str,
    out_dir: Path = ADVISORY_DIR,
    candle_date: str | None = None,
    llm_fn=None,
    timeout: int = 150,
) -> dict:
    """Envia o dossiê ao provedor de LLM configurado no `.env` e grava a resposta em `advisory/`."""
    from crypto_lab.research.loop import detect_llm

    cfg = detect_llm()
    if llm_fn is None and cfg is None:
        raise RuntimeError(
            "Nenhum provedor de IA configurado no .env. "
            "Para rodar a IA direto no fluxo, defina LLM_API_KEY (ou OPENROUTER_API_KEY / OPENAI_API_KEY) e LLM_MODEL no .env, "
            "ou aponte LLM_BASE_URL=http://localhost:11434/v1 para Ollama local.\n"
            "Enquanto isso, seu dossiê completo já está salvo e pronto para anexar/colar na sua IA de preferência!"
        )

    messages = [
        {"role": "system", "content": ADVISOR_SYSTEM_PROMPT},
        {"role": "user", "content": briefing_markdown},
    ]

    if llm_fn is not None:
        answer = llm_fn(messages)
        provider_label = "custom"
        model_label = "mock"
    else:
        assert cfg is not None
        provider_label = cfg["provider"]
        model_label = cfg["model"]
        headers = {"Content-Type": "application/json"}
        if cfg.get("api_key"):
            headers["Authorization"] = f"Bearer {cfg['api_key']}"
        resp = requests.post(
            f"{cfg['base_url']}/chat/completions",
            headers=headers,
            json={"model": cfg["model"], "messages": messages, "temperature": 0.3},
            timeout=timeout,
        )
        if resp.status_code != 200:
            body = resp.text[:300]
            if cfg.get("api_key"):
                body = body.replace(cfg["api_key"], "<REDACTED>")
            raise RuntimeError(f"Falha ao consultar IA ({provider_label} / {model_label}) -> HTTP {resp.status_code}: {body}")
        answer = resp.json()["choices"][0]["message"]["content"]

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    formatted = (
        f"# Orientação da IA — Crypto Trading Lab\n\n"
        f"- **Gerado em:** `{now_utc}`\n"
        f"- **Provedor / Modelo:** `{provider_label}` · `{model_label}`\n"
        f"- **Vela de referência:** `{candle_date or 'última'}`\n\n"
        f"---\n\n"
        f"{answer.strip()}\n"
    )

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    latest_ans = out_dir / "latest_ai_response.md"
    latest_ans.write_text(formatted, encoding="utf-8")
    dated_ans = out_dir / f"ai_response_{candle_date or 'latest'}.md"
    if dated_ans.resolve() != latest_ans.resolve():
        dated_ans.write_text(formatted, encoding="utf-8")

    return {
        "answer": answer.strip(),
        "formatted_markdown": formatted,
        "latest_path": latest_ans,
        "dated_path": dated_ans,
        "provider": provider_label,
        "model": model_label,
    }
