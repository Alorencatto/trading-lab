"""Research Loop: bateria sistemática e rodadas com LLM (OpenAI-compatible)."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from crypto_lab.data import SYMBOLS, load_ohlcv
from crypto_lab.research.dsl import SpecValidationError, StrategySpec, validate_spec
from crypto_lab.research.evaluator import GateConfig, btc_reference, evaluate_baseline_donchian, evaluate_spec

ROOT = Path(__file__).resolve().parents[3]
RESEARCH_DIR = ROOT / "research"
RESULTS_DIR = ROOT / "results"


def _spec(name, hypothesis, signal_type, params, **kw) -> dict:
    d = {"name": name, "hypothesis": hypothesis, "signal_type": signal_type, "params": params}
    d.update(kw)
    return d


SYSTEMATIC_BATCH: list[dict] = [
    _spec("donchian_20_10", "Baseline de rompimento: comprar força, sair na perda de mínima curta.",
          "donchian", {"entry_window": 20, "exit_window": 10}),
    _spec("donchian_55_20", "Rompimento mais lento (estilo Turtle) reduz ruído e giro.",
          "donchian", {"entry_window": 55, "exit_window": 20}),
    _spec("donchian_20_10_btc_sma200", "Rompimentos só funcionam quando o mercado (BTC) está em alta estrutural.",
          "donchian", {"entry_window": 20, "exit_window": 10}, regime_filter="btc_sma", regime_window=200),
    _spec("donchian_40_15_asset_sma150", "Rompimento médio filtrado pela tendência do próprio ativo.",
          "donchian", {"entry_window": 40, "exit_window": 15}, regime_filter="asset_sma", regime_window=150),
    _spec("donchian_20_10_atr3", "Stop chandelier de 3 ATR corta perdas antes do canal de saída de 10 dias.",
          "donchian", {"entry_window": 20, "exit_window": 10}, atr_stop_mult=3.0),
    _spec("donchian_55_20_invvol_tv60", "Rompimento lento com peso inverso à volatilidade e teto de 60% de vol.",
          "donchian", {"entry_window": 55, "exit_window": 20}, sizing_mode="inv_vol", target_vol=0.60),
    _spec("donchian_30_10_btc100_atr25_invvol", "Rompimento + regime BTC rápido + stop 2,5 ATR + inv-vol.",
          "donchian", {"entry_window": 30, "exit_window": 10}, regime_filter="btc_sma", regime_window=100,
          atr_stop_mult=2.5, sizing_mode="inv_vol"),
    _spec("ema_20_100", "Cruzamento de médias captura tendências persistentes de cripto.",
          "ema_cross", {"fast": 20, "slow": 100}),
    _spec("ema_10_50_btc_sma200", "Cruzamento rápido só a favor do regime de alta do BTC.",
          "ema_cross", {"fast": 10, "slow": 50}, regime_filter="btc_sma", regime_window=200),
    _spec("ema_50_200", "Cruzamento lento clássico, menos trades e menos custo.",
          "ema_cross", {"fast": 50, "slow": 200}),
    _spec("ema_20_100_atr3_invvol", "Tendência por médias com stop de volatilidade e risco balanceado.",
          "ema_cross", {"fast": 20, "slow": 100}, atr_stop_mult=3.0, sizing_mode="inv_vol"),
    _spec("ema_12_60_asset_sma200_tv50", "Tendência média com filtro do ativo e alvo de volatilidade de 50%.",
          "ema_cross", {"fast": 12, "slow": 60}, regime_filter="asset_sma", regime_window=200,
          sizing_mode="inv_vol", target_vol=0.50),
    _spec("rsi2_reversion_asset_sma200", "Pullbacks extremos (RSI2) dentro de tendência de alta revertem rápido.",
          "rsi_reversion", {"rsi_period": 2, "entry_rsi": 10, "exit_rsi": 60}, regime_filter="asset_sma", regime_window=200),
    _spec("rsi14_reversion_btc_sma200", "RSI14 < 35 em regime de alta do BTC, saída em RSI > 55.",
          "rsi_reversion", {"rsi_period": 14, "entry_rsi": 35, "exit_rsi": 55}, regime_filter="btc_sma", regime_window=200),
    _spec("rsi3_reversion_btc_sma150_atr25", "Reversão curta com regime BTC e stop de 2,5 ATR contra quedas contínuas.",
          "rsi_reversion", {"rsi_period": 3, "entry_rsi": 15, "exit_rsi": 70}, regime_filter="btc_sma", regime_window=150,
          atr_stop_mult=2.5),
    _spec("dual_momentum_30_top2", "Momentum relativo + absoluto: top 2 de 30 dias, semanal.",
          "dual_momentum", {"lookback": 30, "top_k": 2}),
    _spec("dual_momentum_90_top1_btc_sma200", "Momentum de 90 dias concentrado no líder, só com BTC acima da SMA200.",
          "dual_momentum", {"lookback": 90, "top_k": 1}, regime_filter="btc_sma", regime_window=200),
    _spec("dual_momentum_60_top2_invvol", "Momentum de 60 dias com peso inverso à volatilidade.",
          "dual_momentum", {"lookback": 60, "top_k": 2}, sizing_mode="inv_vol"),
    _spec("dual_momentum_30_top2_asset_sma200_atr3", "Momentum semanal com filtro por ativo e stop de 3 ATR.",
          "dual_momentum", {"lookback": 30, "top_k": 2}, regime_filter="asset_sma", regime_window=200, atr_stop_mult=3.0),
    _spec("dual_momentum_20_top3_btc_sma100_invvol_tv70", "Momentum curto diversificado em 3 ativos, regime BTC rápido, inv-vol.",
          "dual_momentum", {"lookback": 20, "top_k": 3}, regime_filter="btc_sma", regime_window=100,
          sizing_mode="inv_vol", target_vol=0.70),
    _spec("donchian_100_40_btc_sma200", "Rompimento muito lento com regime BTC: poucas decisões, tendências longas.",
          "donchian", {"entry_window": 100, "exit_window": 40}, regime_filter="btc_sma", regime_window=200),
    _spec("ema_30_120_btc_sma200_atr3", "Tendência por médias com regime BTC e proteção por stop ATR.",
          "ema_cross", {"fast": 30, "slow": 120}, regime_filter="btc_sma", regime_window=200, atr_stop_mult=3.0),
]


def load_data() -> dict[str, pd.DataFrame]:
    return {s: load_ohlcv(s, "1d") for s in SYMBOLS}


def append_experiment(record: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = {k: v for k, v in record.items() if not k.startswith("_")}
    with path.open("a") as f:
        f.write(json.dumps(clean, ensure_ascii=False, default=str) + "\n")


def read_experiments(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def run_systematic(data, research_dir: Path = RESEARCH_DIR, gates: GateConfig | None = None) -> list[dict]:
    results = []
    log_path = research_dir / "experiments.jsonl"
    for raw in SYSTEMATIC_BATCH:
        spec = validate_spec(raw)
        res = evaluate_spec(spec, data, gates, keep_equity=True)
        res["source"] = "systematic"
        res["evaluated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        append_experiment(res, log_path)
        results.append(res)
        print(f"{res['status']:<9} score={res['research_score']:>7.3f}  {spec.name}")
    return results


SYSTEM_PROMPT = """Você é um pesquisador quantitativo de estratégias cripto Spot (long ou caixa).
Proponha UMA estratégia como JSON válido seguindo exatamente este schema:
{
  "name": "texto curto único",
  "hypothesis": "racional econômico curto",
  "signal_type": "donchian" | "ema_cross" | "rsi_reversion" | "dual_momentum",
  "params": {
     donchian: {"entry_window": 10-120, "exit_window": 5-80, exit<=entry}
     ema_cross: {"fast": 3-60, "slow": 10-250, fast<slow}
     rsi_reversion: {"rsi_period": 2-30, "entry_rsi": 5-45, "exit_rsi": 45-90, entry<exit}
     dual_momentum: {"lookback": 10-180, "top_k": 1-3}
  },
  "regime_filter": "none" | "asset_sma" | "btc_sma",
  "regime_window": 50-300,
  "atr_stop_mult": null ou 1.0-6.0,
  "atr_window": 5-50,
  "sizing_mode": "equal" | "inv_vol",
  "target_vol": null ou 0.10-2.00,
  "vol_window": 10-60
}
Responda SOMENTE com o JSON. Use os motivos de rejeição anteriores para propor algo diferente e economicamente justificável."""


def extract_json(text: str) -> dict:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("resposta do LLM não contém JSON")
        text = text[start : end + 1]
    return json.loads(text)


def llm_config() -> dict:
    return {
        "api_key": os.environ.get("LLM_API_KEY", ""),
        "base_url": os.environ.get("LLM_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/"),
        "model": os.environ.get("LLM_MODEL", ""),
    }


def call_llm(messages: list[dict], cfg: dict, timeout: int = 120) -> str:
    if not cfg.get("model"):
        raise RuntimeError("Defina LLM_MODEL (e LLM_API_KEY, exceto para Ollama local).")
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    resp = requests.post(f"{cfg['base_url']}/chat/completions", headers=headers,
                         json={"model": cfg["model"], "messages": messages, "temperature": 0.7}, timeout=timeout)
    if resp.status_code != 200:
        raise RuntimeError(f"LLM HTTP {resp.status_code}: {resp.text[:300]}")
    return resp.json()["choices"][0]["message"]["content"]


def _summary_for_llm(records: list[dict]) -> str:
    ranked = sorted([r for r in records if "research_score" in r], key=lambda r: r["research_score"], reverse=True)
    top = [
        {"name": r["name"], "spec": r["spec"], "status": r["status"], "score": r["research_score"],
         "oos_return": r["oos"]["total_return_pct"], "oos_sharpe": r["oos"]["sharpe"]}
        for r in ranked[:5]
    ]
    rejected = [
        {"name": r["name"], "spec": r["spec"], "failed_gates": r["failed_gates"]}
        for r in records if r.get("status") == "REJEITADA"
    ][-8:]
    return json.dumps({"top_leaderboard": top, "rejeitadas_recentes": rejected}, ensure_ascii=False)


def run_llm_rounds(data, rounds: int, research_dir: Path = RESEARCH_DIR, gates: GateConfig | None = None,
                   llm_fn=None) -> list[dict]:
    cfg = llm_config()
    llm_fn = llm_fn or (lambda messages: call_llm(messages, cfg))
    log_path = research_dir / "experiments.jsonl"
    results = []
    for i in range(rounds):
        history = read_experiments(log_path)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Histórico de experimentos:\n" + _summary_for_llm(history)
             + f"\nRodada {i + 1}/{rounds}. Proponha a próxima estratégia."},
        ]
        try:
            raw = llm_fn(messages)
            spec = validate_spec(extract_json(raw))
        except (ValueError, SpecValidationError, KeyError, RuntimeError, requests.RequestException) as exc:
            record = {
                "source": "llm", "status": "INVALIDA", "round": i + 1,
                "error": f"{type(exc).__name__}: {exc}",
                "evaluated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            }
            append_experiment(record, log_path)
            results.append(record)
            print(f"Rodada {i + 1}: proposta inválida ({exc})")
            continue
        res = evaluate_spec(spec, data, gates, keep_equity=True)
        res["source"] = "llm"
        res["round"] = i + 1
        res["evaluated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        append_experiment(res, log_path)
        results.append(res)
        print(f"Rodada {i + 1}: {res['status']} score={res['research_score']:.3f} {spec.name}")
    return results
