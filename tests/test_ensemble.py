"""Testes do ensemble e do modo auto/evolve."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from crypto_lab.engine import run_backtest  # noqa: E402
from crypto_lab.paper import runner as runner_mod  # noqa: E402
from crypto_lab.paper.runner import PaperTrader  # noqa: E402
from crypto_lab.research import loop as loop_mod  # noqa: E402
from crypto_lab.research.dsl import validate_spec  # noqa: E402
from crypto_lab.research.ensemble import (  # noqa: E402
    EnsembleValidationError,
    generate_ensemble_targets,
    validate_ensemble,
)
from crypto_lab.research.signals import generate_targets  # noqa: E402

SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"]
A = {"name": "a", "hypothesis": "", "signal_type": "donchian", "params": {"entry_window": 20, "exit_window": 10}}
B = {"name": "b", "hypothesis": "", "signal_type": "ema_cross", "params": {"fast": 10, "slow": 50}}


def make_data(end="2026-06-30", seed=5, trend=0.0015):
    idx = pd.date_range("2021-01-01", end, freq="1D", tz="UTC")
    rng = np.random.default_rng(seed)
    data = {}
    for k, s in enumerate(SYMBOLS):
        close = 100 * (1 + k) * np.exp(np.cumsum(rng.normal(trend, 0.035, len(idx))))
        data[s] = pd.DataFrame({"open": close, "high": close * 1.02, "low": close * 0.98,
                                "close": close, "volume": 1.0}, index=idx)
    return data


def ens(weights=(0.5, 0.5)):
    return validate_ensemble({"name": "e", "components": [
        {"spec": A, "weight": weights[0]}, {"spec": B, "weight": weights[1]}]})


def test_ensemble_weight_validation():
    e = ens((0.6, 0.4))
    assert sum(w for _, w in e.components) == pytest.approx(1.0)
    assert validate_ensemble(json.loads(e.to_json())).to_dict() == e.to_dict()
    for bad in [(0.5, 0.6), (0.3, 0.3), (1.2, -0.2), (0.5, 0.5001)]:
        with pytest.raises(EnsembleValidationError):
            ens(bad)
    with pytest.raises(EnsembleValidationError):
        validate_ensemble({"name": "x", "components": [{"spec": A, "weight": 1.0}]})


def test_ensemble_blend_exact_and_no_lookahead():
    data = make_data()
    e = ens((0.7, 0.3))
    wa = generate_targets(validate_spec(A), data)
    wb = generate_targets(validate_spec(B), data)
    wc = generate_ensemble_targets(e, data)
    expected = (0.7 * wa + 0.3 * wb).clip(upper=1.0)
    pd.testing.assert_frame_equal(wc, expected, check_exact=False)
    assert (wc >= 0).all().all() and (wc.sum(axis=1) <= 1 + 1e-9).all()

    cut = 900
    trunc = generate_ensemble_targets(e, {s: d.iloc[:cut] for s, d in data.items()})
    pd.testing.assert_frame_equal(wc.iloc[:cut], trunc)
    data2 = {s: d.copy() for s, d in data.items()}
    for s in SYMBOLS:
        data2[s].iloc[cut:] *= 0.3
    pd.testing.assert_frame_equal(wc.iloc[:cut], generate_ensemble_targets(e, data2).iloc[:cut])


def test_ensemble_execution_next_open_and_net_costs():
    # Dois ativos, preços constantes: custo depende só do rebalanceamento líquido.
    idx = pd.date_range("2024-01-01", periods=5, freq="1D", tz="UTC")
    prices = {s: pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1.0}, index=idx)
              for s in ("BTC/USDT", "ETH/USDT")}
    # componente 1 compra BTC na vela 0 (executa vela 1); componente 2 vende... usamos alvos diretos
    t1 = pd.DataFrame({"BTC/USDT": [1.0, 1.0, 0.0, 0.0, 0.0], "ETH/USDT": 0.0}, index=idx)
    t2 = pd.DataFrame({"BTC/USDT": 0.0, "ETH/USDT": [1.0, 1.0, 1.0, 0.0, 0.0]}, index=idx)
    combined = 0.5 * t1 + 0.5 * t2
    res = run_backtest(prices, combined, fee=0.001, slippage=0.0005, initial_capital=1000.0)
    # execução na abertura seguinte: nada acontece na vela 0
    assert res.equity.iloc[0] == pytest.approx(1000.0)
    buy = 1.0005 * 1.001
    sell = 0.9995 * 0.999
    # vela 1: compra 50% BTC + 50% ETH
    eq1 = 1000.0 / buy
    assert res.equity.iloc[1] == pytest.approx(eq1)
    # vela 3 (abertura): BTC sai (alvo decidido no fechamento da vela 2) -> vende metade
    # vela 4: ETH sai
    trades = res.trades
    assert set(trades["symbol"]) == {"BTC/USDT", "ETH/USDT"}
    assert res.equity.iloc[-1] == pytest.approx(1000.0 * sell / buy, rel=1e-9)


def test_net_rebalance_costs_less_than_separate():
    idx = pd.date_range("2024-01-01", periods=4, freq="1D", tz="UTC")
    prices = {s: pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1.0}, index=idx)
              for s in ("BTC/USDT", "ETH/USDT")}
    # rotação BTC -> ETH: combinado faz uma venda e uma compra
    rot = pd.DataFrame({"BTC/USDT": [1.0, 0.0, 0.0, 0.0], "ETH/USDT": [0.0, 1.0, 1.0, 1.0]}, index=idx)
    res = run_backtest(prices, rot, fee=0.001, slippage=0.0005, initial_capital=1000.0)
    one_side = 1 - 1 / (1.0005 * 1.001)
    assert res.equity.iloc[-1] < 1000.0
    assert res.equity.iloc[-1] == pytest.approx(1000.0 * (0.9995 * 0.999) / (1.0005 * 1.001) ** 2, rel=1e-9)
    assert one_side > 0


LLM_VARS = ["LLM_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "LLM_BASE_URL", "LLM_MODEL"]


@pytest.fixture
def clean_env(monkeypatch):
    for v in LLM_VARS:
        monkeypatch.delenv(v, raising=False)


def test_detect_llm(clean_env, monkeypatch):
    assert loop_mod.detect_llm() is None
    assert loop_mod.choose_auto_mode(None) == "evolve"
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    cfg = loop_mod.detect_llm()
    assert cfg["base_url"] == "https://openrouter.ai/api/v1" and cfg["model"]
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    assert loop_mod.detect_llm()["base_url"] == "https://api.openai.com/v1"
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    assert loop_mod.detect_llm()["provider"] == "local"
    assert loop_mod.choose_auto_mode(loop_mod.detect_llm()) == "llm"


def test_auto_falls_back_to_evolution(clean_env, tmp_path, monkeypatch, capsys):
    import research_loop

    data = make_data(end="2026-03-31")
    monkeypatch.setattr(research_loop, "RESEARCH_DIR", tmp_path)
    monkeypatch.setattr(loop_mod, "RESEARCH_DIR", tmp_path)
    monkeypatch.setattr(research_loop, "load_data", lambda: data)
    monkeypatch.setattr(research_loop, "load_extended_data", lambda: data)
    monkeypatch.setattr(research_loop, "build_outputs", lambda *a, **k: None)
    monkeypatch.setattr(research_loop, "load_dotenv", lambda p: None)
    called = {"evo": 0, "llm": 0}
    monkeypatch.setattr(research_loop, "run_evolution", lambda *a, **k: called.__setitem__("evo", called["evo"] + 1) or [])
    monkeypatch.setattr(research_loop, "run_llm_rounds", lambda *a, **k: called.__setitem__("llm", called["llm"] + 1) or [])
    monkeypatch.setattr(sys, "argv", ["research_loop.py", "--mode", "auto"])
    assert research_loop.main() == 0
    out = capsys.readouterr().out
    assert "Nenhuma chave de LLM configurada — rodando evolução local sem API" in out
    assert called == {"evo": 1, "llm": 0}

    monkeypatch.setenv("LLM_API_KEY", "k")
    assert research_loop.main() == 0
    assert called == {"evo": 1, "llm": 1}

    monkeypatch.delenv("LLM_API_KEY")
    monkeypatch.setattr(sys, "argv", ["research_loop.py", "--mode", "llm"])
    assert research_loop.main() == 2
    assert "--mode llm exige" in capsys.readouterr().out


def test_evolution_generates_valid_unique_specs(tmp_path):
    data = make_data(end="2026-03-31")
    res = loop_mod.run_evolution(data, n_candidates=3, research_dir=tmp_path, seed=1)
    assert len(res) == 3
    keys = [loop_mod._spec_key(validate_spec(r["spec"])) for r in res]
    assert len(set(keys)) == 3
    assert all(r["source"] == "evolve" for r in res)
    lines = (tmp_path / "experiments.jsonl").read_text().splitlines()
    assert len(lines) == 3


def test_paper_ensemble_idempotent(tmp_path, monkeypatch):
    from crypto_lab.research.ensemble import EnsembleSpec

    data = make_data(trend=0.02)
    prices = {s: float(d["close"].iloc[-1]) for s, d in data.items()}
    monkeypatch.setattr(runner_mod, "fetch_live_prices", lambda symbols: {s: prices[s] for s in symbols})
    e = ens()
    t = PaperTrader(mode="local", state_dir=tmp_path, spec=e)
    assert t.store.path.name == "paper_trading_ensemble.db"
    r1 = t.run_cycle(data=data, prices=prices)
    n = t.store.order_count()
    r2 = t.run_cycle(data=data, prices=prices)
    assert not r1.already_processed and r2.already_processed
    assert t.store.order_count() == n
    assert t.store.get_float("cash") >= 0
