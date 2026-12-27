"""Testes do Research Loop."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.research import evaluator as ev  # noqa: E402
from crypto_lab.research import loop as loop_mod  # noqa: E402
from crypto_lab.research.dsl import SpecValidationError, validate_spec  # noqa: E402
from crypto_lab.research.evaluator import GateConfig, evaluate_spec, walk_forward_windows  # noqa: E402
from crypto_lab.research.signals import asset_position, generate_targets  # noqa: E402

SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"]


def base_spec(**kw):
    d = {"name": "t", "hypothesis": "h", "signal_type": "donchian", "params": {"entry_window": 20, "exit_window": 10}}
    d.update(kw)
    return d


def make_data(start="2021-01-01", end="2026-06-30", seed=7):
    idx = pd.date_range(start, end, freq="1D", tz="UTC")
    rng = np.random.default_rng(seed)
    data = {}
    for k, s in enumerate(SYMBOLS):
        rets = rng.normal(0.0012, 0.035, len(idx))
        close = 100 * (1 + k) * np.exp(np.cumsum(rets))
        data[s] = pd.DataFrame(
            {"open": close * (1 + rng.normal(0, 0.002, len(idx))), "high": close * 1.02,
             "low": close * 0.98, "close": close, "volume": 1.0},
            index=idx,
        )
    return data


def test_valid_specs():
    s = validate_spec(base_spec(regime_filter="btc_sma", regime_window=200, atr_stop_mult=3.0, sizing_mode="inv_vol",
                                target_vol=0.5))
    assert s.signal_type == "donchian" and s.atr_stop_mult == 3.0
    assert validate_spec(json.loads(s.to_json())).to_dict() == s.to_dict()
    for st, p in [("ema_cross", {"fast": 10, "slow": 50}),
                  ("rsi_reversion", {"rsi_period": 2, "entry_rsi": 10, "exit_rsi": 60}),
                  ("dual_momentum", {"lookback": 30, "top_k": 2})]:
        assert validate_spec(base_spec(signal_type=st, params=p)).signal_type == st


@pytest.mark.parametrize("bad", [
    base_spec(signal_type="magic"),
    base_spec(params={"entry_window": 5, "exit_window": 3}),          # abaixo do mínimo
    base_spec(params={"entry_window": 20, "exit_window": 30}),        # exit > entry
    base_spec(params={"entry_window": 20.5, "exit_window": 10}),      # não inteiro
    base_spec(params={"entry_window": 20}),                           # faltando
    base_spec(signal_type="ema_cross", params={"fast": 50, "slow": 20}),
    base_spec(regime_filter="moon"),
    base_spec(regime_window=10),
    base_spec(atr_stop_mult=10.0),
    base_spec(sizing_mode="kelly"),
    base_spec(target_vol=5.0),
    base_spec(code="import os"),
    base_spec(name=""),
])
def test_invalid_specs_rejected(bad):
    with pytest.raises(SpecValidationError):
        validate_spec(bad)


def test_atr_stop_no_lookahead():
    data = make_data(end="2023-12-31")
    spec = validate_spec(base_spec(atr_stop_mult=2.0, regime_filter="asset_sma", regime_window=100))
    df = data["BTC/USDT"]
    full = asset_position(df, spec, data["BTC/USDT"])
    cut = 600
    truncated = asset_position(df.iloc[:cut], spec, data["BTC/USDT"].iloc[:cut])
    pd.testing.assert_series_equal(full.iloc[:cut], truncated, check_names=False)

    # Alterar o futuro não muda o passado
    df2 = df.copy()
    df2.iloc[cut:, df2.columns.get_loc("close")] *= 0.3
    df2.iloc[cut:, df2.columns.get_loc("low")] *= 0.3
    changed = asset_position(df2, spec, df2)
    pd.testing.assert_series_equal(full.iloc[:cut], changed.iloc[:cut], check_names=False)


def test_atr_stop_exits_and_waits_new_signal():
    # Alta forte e depois queda brusca: stop deve zerar antes do canal de saída.
    n = 120
    idx = pd.date_range("2022-01-01", periods=n, freq="1D", tz="UTC")
    close = np.concatenate([np.linspace(100, 200, 80), np.linspace(195, 120, 40)])
    df = pd.DataFrame({"open": close, "high": close * 1.005, "low": close * 0.995, "close": close, "volume": 1.0}, index=idx)
    no_stop = asset_position(df, validate_spec(base_spec()))
    stop = asset_position(df, validate_spec(base_spec(atr_stop_mult=2.0)))
    assert stop.sum() < no_stop.sum()
    first_exit_stop = np.where((stop.shift(1) == 1) & (stop == 0))[0][0]
    first_exit_plain = np.where((no_stop.shift(1) == 1) & (no_stop == 0))[0][0]
    assert first_exit_stop <= first_exit_plain


def test_inv_vol_weights_valid():
    data = make_data(end="2022-12-31")
    for st, p in [("donchian", {"entry_window": 20, "exit_window": 10}),
                  ("dual_momentum", {"lookback": 30, "top_k": 2})]:
        spec = validate_spec(base_spec(signal_type=st, params=p, sizing_mode="inv_vol", target_vol=0.5))
        w = generate_targets(spec, data)
        assert (w >= -1e-12).all().all()
        assert (w.sum(axis=1) <= 1 + 1e-9).all()
        assert w.shape[1] == 4


def test_walk_forward_windows():
    last = pd.Timestamp("2026-12-25", tz="UTC")
    w = walk_forward_windows(last)
    assert len(w) == 10
    assert w[0][0] == pd.Timestamp("2022-01-01", tz="UTC")
    assert w[-1][1] == last
    for (s1, e1), (s2, _) in zip(w, w[1:]):
        assert s2 == e1 + pd.Timedelta(days=1)


def test_evaluator_outputs_and_gates():
    data = make_data()
    spec = validate_spec(base_spec())
    r = evaluate_spec(spec, data)
    assert r["status"] in ("APROVADA", "REJEITADA")
    assert (r["status"] == "APROVADA") == (len(r["failed_gates"]) == 0)
    assert r["walk_forward"]["windows"] >= 8
    assert r["ex_sol"]["symbols"] == ["BTC/USDT", "ETH/USDT", "BNB/USDT"]
    # custos 2x nunca melhoram o retorno
    assert r["stress_2x"]["oos"]["total_return_pct"] <= r["oos"]["total_return_pct"] + 1e-9

    strict = evaluate_spec(spec, data, GateConfig(min_trades_full=10**6))
    assert strict["status"] == "REJEITADA"
    assert any("poucos trades" in f for f in strict["failed_gates"])

    loose = evaluate_spec(spec, data, GateConfig(
        min_trades_full=0, min_trades_oos=0, min_train_sharpe=-99, min_full_max_dd=-100,
        min_ex_sol_train_cagr=-1e9, require_oos_beat_btc_return=False, require_oos_beat_btc_dd=False,
        require_ex_sol_oos_beat_btc=False, require_stress_oos_beat_btc=False,
        require_stress_full_positive_cagr=False))
    assert loose["status"] == "APROVADA"


def test_llm_round_mocked(tmp_path):
    data = make_data(end="2026-03-31")
    responses = iter([
        "Claro! ```json\n" + json.dumps(base_spec(name="llm_ok", regime_filter="btc_sma")) + "\n```",
        "isto não é json",
        json.dumps(base_spec(name="llm_bad", params={"entry_window": 500, "exit_window": 10})),
    ])
    calls = []

    def fake_llm(messages):
        calls.append(messages)
        return next(responses)

    out = loop_mod.run_llm_rounds(data, 3, research_dir=tmp_path, llm_fn=fake_llm)
    assert [o["status"] for o in out][0] in ("APROVADA", "REJEITADA")
    assert out[1]["status"] == "INVALIDA"
    assert out[2]["status"] == "INVALIDA"
    lines = (tmp_path / "experiments.jsonl").read_text().splitlines()
    assert len(lines) == 3
    assert json.loads(lines[0])["name"] == "llm_ok"
    # a rodada seguinte recebe o histórico
    assert "llm_ok" in calls[1][1]["content"]


def test_extract_json_plain():
    assert loop_mod.extract_json('texto {"a": 1} fim') == {"a": 1}


# ---------------------------------------------------------------- upgrades
from crypto_lab.research.evaluator import cross_universe_eval  # noqa: E402
from crypto_lab.research.signals import (  # noqa: E402
    keltner_signal,
    supertrend_signal,
    vol_compression_signal,
)

NEW_FAMILIES = {
    "keltner_breakout": {"ema_window": 20, "atr_window": 14, "band_mult": 2.0, "exit_mult": 0.5},
    "supertrend": {"atr_window": 10, "multiplier": 3.0},
    "vol_compression_breakout": {"bb_window": 20, "bb_mult": 2.0, "squeeze_pct": 30,
                                 "squeeze_lookback": 100, "squeeze_recent": 5},
}


def _family_signal(df, st, p):
    if st == "keltner_breakout":
        return keltner_signal(df, p["ema_window"], p["atr_window"], p["band_mult"], p["exit_mult"])
    if st == "supertrend":
        return supertrend_signal(df, p["atr_window"], p["multiplier"])
    return vol_compression_signal(df, p["bb_window"], p["bb_mult"], p["squeeze_pct"],
                                  p["squeeze_lookback"], p["squeeze_recent"])


@pytest.mark.parametrize("st", list(NEW_FAMILIES))
def test_new_families_valid_and_binary(st):
    spec = validate_spec(base_spec(signal_type=st, params=NEW_FAMILIES[st]))
    data = make_data(end="2024-12-31")
    sig = _family_signal(data["BTC/USDT"], st, spec.params)
    assert set(sig.unique()) <= {0.0, 1.0}
    w = generate_targets(spec, data)
    assert (w >= 0).all().all() and (w.sum(axis=1) <= 1 + 1e-9).all()


@pytest.mark.parametrize("st", list(NEW_FAMILIES))
def test_new_families_no_lookahead(st):
    data = make_data(end="2024-12-31")
    df = data["ETH/USDT"]
    p = NEW_FAMILIES[st]
    full = _family_signal(df, st, p)
    cut = 700
    trunc = _family_signal(df.iloc[:cut], st, p)
    pd.testing.assert_series_equal(full.iloc[:cut], trunc, check_names=False)
    df2 = df.copy()
    for col in ("open", "high", "low", "close"):
        df2.iloc[cut:, df2.columns.get_loc(col)] *= 0.4
    changed = _family_signal(df2, st, p)
    pd.testing.assert_series_equal(full.iloc[:cut], changed.iloc[:cut], check_names=False)
    # também no nível do portfólio com regime e stop
    spec = validate_spec(base_spec(signal_type=st, params=p, regime_filter="btc_sma", atr_stop_mult=3.0))
    w_full = generate_targets(spec, data)
    w_trunc = generate_targets(spec, {s: d.iloc[:cut] for s, d in data.items()})
    pd.testing.assert_frame_equal(w_full.iloc[:cut], w_trunc)


@pytest.mark.parametrize("st,bad", [
    ("keltner_breakout", {"ema_window": 20, "atr_window": 14, "band_mult": 9.0, "exit_mult": 0.5}),
    ("supertrend", {"atr_window": 10, "multiplier": 0.5}),
    ("vol_compression_breakout", {"bb_window": 20, "bb_mult": 2.0, "squeeze_pct": 90,
                                  "squeeze_lookback": 100, "squeeze_recent": 5}),
    ("supertrend", {"atr_window": 10}),
])
def test_new_families_reject_invalid(st, bad):
    with pytest.raises(SpecValidationError):
        validate_spec(base_spec(signal_type=st, params=bad))


def test_supertrend_follows_trend():
    n = 200
    idx = pd.date_range("2022-01-01", periods=n, freq="1D", tz="UTC")
    close = np.concatenate([np.linspace(100, 300, 120), np.linspace(295, 120, 80)])
    df = pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1.0}, index=idx)
    sig = supertrend_signal(df, 10, 3.0)
    assert sig.iloc[110] == 1.0
    assert sig.iloc[-1] == 0.0


def test_tighter_positive_oos_gates():
    g = GateConfig()
    assert g.min_oos_return == 0.0 and g.min_stress_oos_return == 0.0 and g.min_ex_sol_oos_return == 0.0
    data = make_data()
    # Queda persistente a partir de 2025 para garantir retornos OOS negativos.
    for s_ in SYMBOLS:
        df = data[s_]
        mask = df.index >= pd.Timestamp("2025-01-01", tz="UTC")
        k = np.arange(mask.sum())
        factor = np.exp(-0.004 * k)
        for col in ("open", "high", "low", "close"):
            df.loc[mask, col] = df.loc[mask, col].to_numpy() * factor
    # Estratégia que perde no OOS deve falhar explicitamente nos novos gates quando o OOS é negativo.
    found = False
    for st, p in [("donchian", {"entry_window": 20, "exit_window": 10}),
                  ("ema_cross", {"fast": 10, "slow": 50}),
                  ("supertrend", {"atr_window": 10, "multiplier": 3.0})]:
        r = evaluate_spec(validate_spec(base_spec(signal_type=st, params=p)), data)
        checks = [
            (r["oos"]["total_return_pct"], "retorno no OOS não é positivo"),
            (r["stress_2x"]["oos"]["total_return_pct"], "retorno no OOS com custos 2x não é positivo"),
            (r["ex_sol"]["oos"]["total_return_pct"], "retorno no OOS sem SOL não é positivo"),
        ]
        for value, msg in checks:
            present = any(f.startswith(msg) for f in r["failed_gates"])
            assert present == (not value > 0)
            found = found or present
        if r["failed_gates"]:
            assert r["status"] == "REJEITADA"
    assert found


def test_cross_universe_eight_pairs():
    data = make_data(end="2026-06-30")
    ext = dict(data)
    rng = np.random.default_rng(3)
    for k, s in enumerate(["LINK/USDT", "AVAX/USDT", "ADA/USDT", "XRP/USDT"]):
        idx = data["BTC/USDT"].index
        close = 10 * (1 + k) * np.exp(np.cumsum(rng.normal(0.001, 0.04, len(idx))))
        ext[s] = pd.DataFrame({"open": close, "high": close * 1.02, "low": close * 0.98, "close": close, "volume": 1.0}, index=idx)
    assert len(ext) == 8
    spec = validate_spec(base_spec(signal_type="dual_momentum", params={"lookback": 30, "top_k": 3}))
    cu = cross_universe_eval(spec, ext)
    assert cu["symbols"] == list(ext.keys())
    for key in ("ext8_train_return", "ext8_oos_return", "ext8_oos_sharpe", "ext8_oos_dd"):
        assert isinstance(cu[key], float)
    assert cu["ext8_oos_dd"] <= 0
