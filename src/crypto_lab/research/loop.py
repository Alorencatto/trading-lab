"""Research Loop: bateria sistemática e rodadas com LLM (OpenAI-compatible)."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from crypto_lab.data import EXTENDED_SYMBOLS, SYMBOLS, load_ohlcv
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
    _spec("keltner_20_14_b2_x0", "Rompimento do canal de Keltner captura expansão de volatilidade a favor da tendência.",
          "keltner_breakout", {"ema_window": 20, "atr_window": 14, "band_mult": 2.0, "exit_mult": 0.0}),
    _spec("keltner_50_20_b25_btc_sma200", "Keltner mais lento, só com BTC em alta estrutural.",
          "keltner_breakout", {"ema_window": 50, "atr_window": 20, "band_mult": 2.5, "exit_mult": 0.5},
          regime_filter="btc_sma", regime_window=200),
    _spec("keltner_30_14_b15_asset_sma150_invvol", "Keltner sensível com filtro do próprio ativo e peso inverso à volatilidade.",
          "keltner_breakout", {"ema_window": 30, "atr_window": 14, "band_mult": 1.5, "exit_mult": 1.0},
          regime_filter="asset_sma", regime_window=150, sizing_mode="inv_vol"),
    _spec("keltner_40_20_b2_atr3", "Keltner com stop chandelier de 3 ATR para cortar falsos rompimentos.",
          "keltner_breakout", {"ema_window": 40, "atr_window": 20, "band_mult": 2.0, "exit_mult": 0.0}, atr_stop_mult=3.0),
    _spec("supertrend_10_3", "SuperTrend clássico segue tendências e sai quando o preço cruza a banda ATR.",
          "supertrend", {"atr_window": 10, "multiplier": 3.0}),
    _spec("supertrend_14_35_btc_sma200", "SuperTrend com banda mais larga, apenas em regime de alta do BTC.",
          "supertrend", {"atr_window": 14, "multiplier": 3.5}, regime_filter="btc_sma", regime_window=200),
    _spec("supertrend_20_4_asset_sma200", "SuperTrend lento filtrado pela tendência do próprio ativo, menos whipsaws.",
          "supertrend", {"atr_window": 20, "multiplier": 4.0}, regime_filter="asset_sma", regime_window=200),
    _spec("supertrend_10_25_invvol_tv60", "SuperTrend mais reativo com risco balanceado por volatilidade inversa.",
          "supertrend", {"atr_window": 10, "multiplier": 2.5}, sizing_mode="inv_vol", target_vol=0.60),
    _spec("squeeze_20_2_p30", "Compressão de volatilidade (squeeze de Bollinger) precede rompimentos direcionais.",
          "vol_compression_breakout", {"bb_window": 20, "bb_mult": 2.0, "squeeze_pct": 30, "squeeze_lookback": 100, "squeeze_recent": 5}),
    _spec("squeeze_20_2_p25_btc_sma200_atr3", "Squeeze + rompimento só em regime de alta do BTC, com trailing stop de 3 ATR.",
          "vol_compression_breakout", {"bb_window": 20, "bb_mult": 2.0, "squeeze_pct": 25, "squeeze_lookback": 120, "squeeze_recent": 6},
          regime_filter="btc_sma", regime_window=200, atr_stop_mult=3.0),
    _spec("squeeze_30_25_p40_asset_sma150", "Squeeze mais longo, filtro de tendência do ativo.",
          "vol_compression_breakout", {"bb_window": 30, "bb_mult": 2.5, "squeeze_pct": 40, "squeeze_lookback": 150, "squeeze_recent": 8},
          regime_filter="asset_sma", regime_window=150),
    _spec("squeeze_20_2_p35_invvol", "Squeeze com peso inverso à volatilidade para não concentrar risco em ativos voláteis.",
          "vol_compression_breakout", {"bb_window": 20, "bb_mult": 2.0, "squeeze_pct": 35, "squeeze_lookback": 100, "squeeze_recent": 5},
          sizing_mode="inv_vol"),
    _spec("donchian_20_10_btc_sma100_invvol", "Rompimento clássico com regime BTC rápido e risco balanceado.",
          "donchian", {"entry_window": 20, "exit_window": 10}, regime_filter="btc_sma", regime_window=100, sizing_mode="inv_vol"),
    _spec("ema_20_80_btc_sma150_atr25", "Tendência por médias com regime BTC e stop de 2,5 ATR.",
          "ema_cross", {"fast": 20, "slow": 80}, regime_filter="btc_sma", regime_window=150, atr_stop_mult=2.5),
    _spec("dual_momentum_45_top2_btc_sma200_atr3", "Momentum semanal top 2 com regime BTC e stop ATR.",
          "dual_momentum", {"lookback": 45, "top_k": 2}, regime_filter="btc_sma", regime_window=200, atr_stop_mult=3.0),
    _spec("rsi4_reversion_asset_sma100", "Reversão de curto prazo em ativos acima da própria SMA100.",
          "rsi_reversion", {"rsi_period": 4, "entry_rsi": 20, "exit_rsi": 65}, regime_filter="asset_sma", regime_window=100),
    # Hipóteses estruturais v2: histerese de regime, força relativa vs. BTC e momentum ajustado por volatilidade
    _spec("keltner_50_20_b25_btc200_buf2", "Keltner lento com histerese de ±2% na SMA200 do BTC para evitar violinadas.",
          "keltner_breakout", {"ema_window": 50, "atr_window": 20, "band_mult": 2.5, "exit_mult": 0.5},
          regime_filter="btc_sma", regime_window=200, regime_buffer=0.02),
    _spec("keltner_50_20_b25_btc200_rs_fb", "Keltner lento + redireciona fatia de altcoins fracas para o BTC (fallback_btc).",
          "keltner_breakout", {"ema_window": 50, "atr_window": 20, "band_mult": 2.5, "exit_mult": 0.5},
          regime_filter="btc_sma", regime_window=200, regime_buffer=0.02, rs_filter="fallback_btc", rs_window=30),
    _spec("keltner_40_20_b2_x1_btc200_beat", "Keltner com saída mais larga (EMA - 1 ATR), histerese e só altcoins mais fortes que o BTC.",
          "keltner_breakout", {"ema_window": 40, "atr_window": 20, "band_mult": 2.0, "exit_mult": 1.0},
          regime_filter="btc_sma", regime_window=200, regime_buffer=0.02, rs_filter="beat_btc", rs_window=30),
    _spec("risk_mom_30_30_top2_asset200_atr3", "Momentum semanal ajustado por volatilidade (30d/30d) com filtro SMA200 e stop 3 ATR.",
          "risk_adj_momentum", {"lookback": 30, "vol_lookback": 30, "top_k": 2},
          regime_filter="asset_sma", regime_window=200, atr_stop_mult=3.0),
    _spec("risk_mom_20_20_top2_btc150_buf2_invvol", "Momentum curto ajustado ao risco com histerese no regime BTC e teto de vol 70%.",
          "risk_adj_momentum", {"lookback": 20, "vol_lookback": 20, "top_k": 2},
          regime_filter="btc_sma", regime_window=150, regime_buffer=0.02, sizing_mode="inv_vol", target_vol=0.70),
    _spec("risk_mom_45_30_top2_btc200_rs_fb", "Momentum 45d ajustado por vol 30d com fallback para BTC quando altcoins perdem força relativa.",
          "risk_adj_momentum", {"lookback": 45, "vol_lookback": 30, "top_k": 2},
          regime_filter="btc_sma", regime_window=200, regime_buffer=0.02, rs_filter="fallback_btc", rs_window=30,
          atr_stop_mult=3.0),
    _spec("ema_10_50_btc200_buf2_rs_fb", "Cruzamento EMA 10/50 com histerese na SMA200 do BTC e fallback de força relativa para o BTC.",
          "ema_cross", {"fast": 10, "slow": 50},
          regime_filter="btc_sma", regime_window=200, regime_buffer=0.02, rs_filter="fallback_btc", rs_window=30),
    _spec("supertrend_14_35_btc200_buf2_rs_beat", "SuperTrend em alta estrutural com histerese e filtro de força relativa contra o BTC.",
          "supertrend", {"atr_window": 14, "multiplier": 3.5},
          regime_filter="btc_sma", regime_window=200, regime_buffer=0.02, rs_filter="beat_btc", rs_window=30),
]


def load_data() -> dict[str, pd.DataFrame]:
    return {s: load_ohlcv(s, "1d") for s in SYMBOLS}


def load_extended_data() -> dict[str, pd.DataFrame]:
    return {s: load_ohlcv(s, "1d") for s in EXTENDED_SYMBOLS}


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


def run_systematic(data, research_dir: Path = RESEARCH_DIR, gates: GateConfig | None = None, ext_data=None) -> list[dict]:
    results = []
    log_path = research_dir / "experiments.jsonl"
    for raw in SYSTEMATIC_BATCH:
        spec = validate_spec(raw)
        res = evaluate_spec(spec, data, gates, keep_equity=True, ext_data=ext_data)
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
  "signal_type": "donchian" | "ema_cross" | "rsi_reversion" | "dual_momentum" | "risk_adj_momentum" | "keltner_breakout" | "supertrend" | "vol_compression_breakout",
  "params": {
     donchian: {"entry_window": 10-120, "exit_window": 5-80, exit<=entry}
     ema_cross: {"fast": 3-60, "slow": 10-250, fast<slow}
     rsi_reversion: {"rsi_period": 2-30, "entry_rsi": 5-45, "exit_rsi": 45-90, entry<exit}
     dual_momentum: {"lookback": 10-180, "top_k": 1-3}
     risk_adj_momentum: {"lookback": 10-180, "vol_lookback": 10-120, "top_k": 1-3}
     keltner_breakout: {"ema_window": 10-100, "atr_window": 7-40, "band_mult": 1.0-4.0, "exit_mult": 0.0-4.0}
     supertrend: {"atr_window": 5-40, "multiplier": 1.5-6.0}
  },
  "regime_filter": "none" | "asset_sma" | "btc_sma",
  "regime_window": 50-300,
  "regime_buffer": 0.0-0.10,
  "rs_filter": "none" | "beat_btc" | "fallback_btc",
  "rs_window": 10-180,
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
         "val_return": r["val"]["total_return_pct"], "val_sharpe": r["val"]["sharpe"]}
        for r in ranked[:5]
    ]
    rejected = [
        {"name": r["name"], "spec": r["spec"], "failed_gates": r["failed_gates"]}
        for r in records if r.get("status") == "REJEITADA"
    ][-8:]
    return json.dumps({"top_leaderboard": top, "rejeitadas_recentes": rejected}, ensure_ascii=False)


def run_llm_rounds(data, rounds: int, research_dir: Path = RESEARCH_DIR, gates: GateConfig | None = None,
                   llm_fn=None, ext_data=None) -> list[dict]:
    cfg = detect_llm()
    if llm_fn is None:
        if cfg is None:
            raise RuntimeError(
                "Nenhuma chave de LLM configurada. Defina LLM_API_KEY (ou OPENROUTER_API_KEY / OPENAI_API_KEY) "
                "no .env, ou LLM_BASE_URL apontando para um Ollama local, ou use --mode auto / --mode evolve."
            )
        llm_fn = lambda messages: call_llm(messages, cfg)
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
        res = evaluate_spec(spec, data, gates, keep_equity=True, ext_data=ext_data)
        res["source"] = "llm"
        res["round"] = i + 1
        res["evaluated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        append_experiment(res, log_path)
        results.append(res)
        print(f"Rodada {i + 1}: {res['status']} score={res['research_score']:.3f} {spec.name}")
    return results


# ------------------------------------------------------------------ LLM opcional / auto
LOCAL_HOSTS = ("localhost", "127.0.0.1", "0.0.0.0", "host.docker.internal")


def detect_llm() -> dict | None:
    """Detecta provedor de LLM configurado. Retorna None se não houver.

    Ordem: LLM_API_KEY -> OPENROUTER_API_KEY -> OPENAI_API_KEY -> LLM_BASE_URL local (Ollama).
    """
    base = os.environ.get("LLM_BASE_URL", "").strip().rstrip("/")
    model = os.environ.get("LLM_MODEL", "").strip()
    if os.environ.get("LLM_API_KEY", "").strip():
        return {"provider": "LLM_API_KEY", "api_key": os.environ["LLM_API_KEY"].strip(),
                "base_url": base or "https://openrouter.ai/api/v1",
                "model": model or "openai/gpt-4o-mini"}
    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        return {"provider": "OPENROUTER_API_KEY", "api_key": os.environ["OPENROUTER_API_KEY"].strip(),
                "base_url": base or "https://openrouter.ai/api/v1",
                "model": model or "openai/gpt-4o-mini"}
    if os.environ.get("OPENAI_API_KEY", "").strip():
        obase = base if base and "openrouter" not in base else "https://api.openai.com/v1"
        return {"provider": "OPENAI_API_KEY", "api_key": os.environ["OPENAI_API_KEY"].strip(),
                "base_url": obase, "model": model or "gpt-4o-mini"}
    if base and any(h in base for h in LOCAL_HOSTS):
        return {"provider": "local", "api_key": "", "base_url": base, "model": model or "llama3.1"}
    return None


def choose_auto_mode(cfg: dict | None) -> str:
    return "llm" if cfg else "evolve"


# ------------------------------------------------------------------ evolução local
def _spec_key(spec: StrategySpec) -> str:
    d = spec.to_dict()
    d.pop("name", None)
    d.pop("hypothesis", None)
    return json.dumps(d, sort_keys=True)


def _clamp(v, lo, hi, integer):
    v = max(lo, min(hi, v))
    return int(round(v)) if integer else round(float(v), 2)


def mutate_spec(spec: StrategySpec, rng, tag: str) -> dict:
    """Mutação limitada e determinística (dado o rng) de um spec."""
    from crypto_lab.research.dsl import PARAM_BOUNDS

    d = spec.to_dict()
    bounds = PARAM_BOUNDS[spec.signal_type]
    kind = rng.choice(["param", "regime_window", "regime_buffer", "rs_filter", "atr", "sizing", "regime_filter"])
    if kind == "param":
        k = rng.choice(sorted(bounds))
        lo, hi, typ = bounds[k]
        cur = d["params"][k]
        factor = rng.choice([0.8, 0.9, 1.1, 1.2])
        new = cur * factor
        if typ is int and int(round(new)) == cur:
            new = cur + rng.choice([-1, 1]) * max(1, int(round(cur * 0.1)))
        elif typ is float and abs(new - cur) < 1e-9:
            new = cur + rng.choice([-0.25, 0.25])
        d["params"][k] = _clamp(new, lo, hi, typ is int)
    elif kind == "regime_window":
        if d["regime_filter"] == "none":
            d["regime_filter"] = rng.choice(["btc_sma", "asset_sma"])
            d["regime_window"] = rng.choice([100, 150, 200])
        else:
            d["regime_window"] = _clamp(d["regime_window"] + rng.choice([-50, -25, 25, 50]), 50, 300, True)
    elif kind == "regime_buffer":
        if d["regime_filter"] == "none":
            d["regime_filter"] = "btc_sma"
        opts = [b for b in (0.0, 0.015, 0.02, 0.03) if abs(b - d.get("regime_buffer", 0.0)) > 1e-6]
        d["regime_buffer"] = rng.choice(opts)
    elif kind == "rs_filter":
        opts = [x for x in ("none", "beat_btc", "fallback_btc") if x != d.get("rs_filter", "none")]
        d["rs_filter"] = rng.choice(opts)
        d["rs_window"] = rng.choice([20, 30, 45, 60])
    elif kind == "atr":
        if d["atr_stop_mult"] is None:
            d["atr_stop_mult"] = rng.choice([2.0, 2.5, 3.0, 3.5])
        elif rng.random() < 0.25:
            d["atr_stop_mult"] = None
        else:
            d["atr_stop_mult"] = _clamp(d["atr_stop_mult"] + rng.choice([-0.5, 0.5]), 1.0, 6.0, False)
    elif kind == "sizing":
        if d["sizing_mode"] == "equal":
            d["sizing_mode"] = "inv_vol"
            if rng.random() < 0.5:
                d["target_vol"] = rng.choice([0.5, 0.6, 0.7])
        else:
            d["sizing_mode"] = "equal"
            d["target_vol"] = None
    else:
        opts = [x for x in ("none", "asset_sma", "btc_sma") if x != d["regime_filter"]]
        d["regime_filter"] = rng.choice(opts)

    p = d["params"]
    if spec.signal_type == "donchian" and p["exit_window"] > p["entry_window"]:
        p["exit_window"] = p["entry_window"]
    if spec.signal_type == "ema_cross" and p["fast"] >= p["slow"]:
        p["fast"] = max(3, p["slow"] - 1)
    if spec.signal_type == "rsi_reversion" and p["entry_rsi"] >= p["exit_rsi"]:
        p["entry_rsi"] = p["exit_rsi"] - 1
    d["name"] = (spec.name.split("__evo_")[0] + "__evo_" + tag)[:80]
    d["hypothesis"] = "Mutação local (" + kind + ") de " + spec.name + "."
    return d


def run_evolution(data, n_candidates: int = 12, research_dir: Path = RESEARCH_DIR,
                 gates: GateConfig | None = None, seed: int = 42, ext_data=None) -> list[dict]:
    """Evolução local determinística em torno das melhores estratégias aprovadas."""
    import random

    rng = random.Random(seed)
    log_path = research_dir / "experiments.jsonl"
    history = read_experiments(log_path)
    evaluated = [r for r in history if r.get("status") in ("APROVADA", "REJEITADA") and "spec" in r]
    approved = sorted([r for r in evaluated if r["status"] == "APROVADA"],
                      key=lambda r: r["research_score"], reverse=True)
    parents_src = approved[:3] if approved else sorted(
        evaluated, key=lambda r: r.get("research_score", -1e9), reverse=True)[:3]
    if not parents_src:
        parents_src = [{"spec": s} for s in SYSTEMATIC_BATCH[:3]]
    parents = [validate_spec(r["spec"]) for r in parents_src]

    seen = set()
    for r in evaluated:
        try:
            seen.add(_spec_key(validate_spec(r["spec"])))
        except SpecValidationError:
            pass
    for s in SYSTEMATIC_BATCH:
        seen.add(_spec_key(validate_spec(s)))

    results = []
    attempts = 0
    i = 0
    while len(results) < n_candidates and attempts < n_candidates * 40:
        attempts += 1
        parent = parents[i % len(parents)]
        i += 1
        try:
            cand = validate_spec(mutate_spec(parent, rng, str(seed) + "_" + str(attempts)))
        except SpecValidationError:
            continue
        key = _spec_key(cand)
        if key in seen:
            continue
        seen.add(key)
        res = evaluate_spec(cand, data, gates, keep_equity=True, ext_data=ext_data)
        res["source"] = "evolve"
        res["parent"] = parent.name
        res["evaluated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        append_experiment(res, log_path)
        results.append(res)
        print(res["status"].ljust(9), "score=", res["research_score"], " ", cand.name, " (pai: " + parent.name + ")")
    return results
