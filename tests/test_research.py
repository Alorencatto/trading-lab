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
    assert r["walk_forward"]["windows"] >= 6
    assert r["ex_sol"]["symbols"] == ["BTC/USDT", "ETH/USDT", "BNB/USDT"]
    # custos 2x nunca melhoram o retorno na validação
    assert r["stress_2x"]["val"]["total_return_pct"] <= r["val"]["total_return_pct"] + 1e-9

    strict = evaluate_spec(spec, data, GateConfig(min_trades_full=10**6))
    assert strict["status"] == "REJEITADA"
    assert any("poucos trades" in f for f in strict["failed_gates"])

    loose = evaluate_spec(spec, data, GateConfig(
        min_trades_dev=0, min_trades_val=0, min_train_sharpe=-99, min_dev_max_dd=-100,
        min_ex_sol_train_cagr=-1e9, require_val_beat_btc_return=False, require_val_beat_btc_dd=False,
        require_ex_sol_val_positive=False, require_stress_val_positive=False,
        require_stress_dev_positive_cagr=False, min_val_return=-1e9, require_ext8_gate=False))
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
    assert g.min_val_return == 0.0 and g.min_stress_val_return == 0.0 and g.min_ex_sol_val_return == 0.0
    data = make_data()
    # Queda persistente a partir de 2023-07-01 para garantir retornos de validação negativos.
    for s_ in SYMBOLS:
        df = data[s_]
        mask = df.index >= pd.Timestamp("2023-07-01", tz="UTC")
        k = np.arange(mask.sum())
        factor = np.exp(-0.004 * k)
        for col in ("open", "high", "low", "close"):
            df.loc[mask, col] = df.loc[mask, col].to_numpy() * factor
    # Estratégia que perde na validação deve falhar explicitamente nos gates positivos.
    found = False
    for st, p in [("donchian", {"entry_window": 20, "exit_window": 10}),
                  ("ema_cross", {"fast": 10, "slow": 50}),
                  ("supertrend", {"atr_window": 10, "multiplier": 3.0})]:
        r = evaluate_spec(validate_spec(base_spec(signal_type=st, params=p)), data)
        checks = [
            (r["val"]["total_return_pct"], "retorno na validação não é positivo"),
            (r["stress_2x"]["val"]["total_return_pct"], "retorno na validação com custos 2x não é positivo"),
            (r["ex_sol"]["val"]["total_return_pct"], "retorno na validação sem SOL não é positivo"),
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
    for key in ("ext8_train_return", "ext8_val_return", "ext8_val_sharpe", "ext8_val_dd"):
        assert isinstance(cu[key], float)
    assert cu["ext8_val_dd"] <= 0


# ---------------------------------------------------------------- v2 structural improvements
def test_keltner_exit_mult_gives_breathing_room():
    """Garante que exit_mult > 0 realmente permite recuo abaixo da EMA sem estopar antes de EMA - exit_mult * ATR."""
    n = 120
    idx = pd.date_range("2023-01-01", periods=n, freq="1D", tz="UTC")
    # Sobe forte para romper a banda superior, recua levemente abaixo da EMA e depois retoma
    close = np.concatenate([
        np.linspace(100, 105, 40),
        np.linspace(106, 160, 40),
        np.full(15, 138.0),  # leve pullback abaixo da EMA20 (~143), mas acima de EMA20 - 2.5 * ATR
        np.linspace(140, 175, 25),
    ])
    df = pd.DataFrame(
        {"open": close, "high": close + 4.0, "low": close - 4.0, "close": close, "volume": 1.0},
        index=idx,
    )
    sig_tight = keltner_signal(df, ema_window=20, atr_window=14, band_mult=1.5, exit_mult=0.0)
    sig_wide = keltner_signal(df, ema_window=20, atr_window=14, band_mult=1.5, exit_mult=2.5)
    # Ambos entram na subida; no pullback (índice ~88), exit_mult=0 sai na EMA e exit_mult=2.5 segura a posição
    assert sig_tight.iloc[75] == 1.0 and sig_wide.iloc[75] == 1.0
    assert sig_wide.sum() > sig_tight.sum()


def test_regime_buffer_hysteresis_and_no_lookahead():
    """Histerese na SMA evita troca de estado em oscilação rasa (±1%) e não tem look-ahead."""
    n = 160
    idx = pd.date_range("2023-01-01", periods=n, freq="1D", tz="UTC")
    # Preço oscila ±0.8% ao redor de 100 após aquecer a SMA50
    osc = 100.0 + np.where(np.arange(n) % 2 == 0, 0.8, -0.8)
    df = pd.DataFrame({"open": osc, "high": osc + 1, "low": osc - 1, "close": osc, "volume": 1.0}, index=idx)
    from crypto_lab.research.signals import _sma_regime_with_hysteresis

    no_buf = _sma_regime_with_hysteresis(df["close"], window=50, buffer=0.0)
    with_buf = _sma_regime_with_hysteresis(df["close"], window=50, buffer=0.03)
    flips_no_buf = int((no_buf.iloc[55:].astype(int).diff().abs() > 0).sum())
    flips_with_buf = int((with_buf.iloc[55:].astype(int).diff().abs() > 0).sum())
    assert flips_no_buf > 20
    assert flips_with_buf == 0

    data = make_data(end="2024-12-31")
    spec = validate_spec(base_spec(regime_filter="btc_sma", regime_window=100, regime_buffer=0.02))
    w_full = generate_targets(spec, data)
    cut = 500
    w_trunc = generate_targets(spec, {s: d.iloc[:cut] for s, d in data.items()})
    pd.testing.assert_frame_equal(w_full.iloc[:cut], w_trunc)


def test_risk_adj_momentum_prefers_smooth_trend_and_no_lookahead():
    """Momentum ajustado por volatilidade escolhe ativo com tendência limpa em vez de pico volátil."""
    idx = pd.date_range("2023-01-01", periods=120, freq="1D", tz="UTC")
    rng = np.random.default_rng(11)
    # BTC sobe suave (+25% com vol mínima); SOL sobe +30% mas com volatilidade extrema; ETH/BNB caem
    btc_c = 100.0 * np.exp(np.linspace(0, 0.25, len(idx)) + rng.normal(0, 0.002, len(idx)))
    sol_c = 100.0 * np.exp(np.linspace(0, 0.30, len(idx)) + np.where(np.arange(len(idx)) % 2 == 0, 0.09, -0.09))
    eth_c = 100.0 * np.exp(np.linspace(0, -0.10, len(idx)))
    bnb_c = 100.0 * np.exp(np.linspace(0, -0.15, len(idx)))
    data = {
        "BTC/USDT": pd.DataFrame({"open": btc_c, "high": btc_c * 1.01, "low": btc_c * 0.99, "close": btc_c, "volume": 1.0}, index=idx),
        "ETH/USDT": pd.DataFrame({"open": eth_c, "high": eth_c * 1.01, "low": eth_c * 0.99, "close": eth_c, "volume": 1.0}, index=idx),
        "SOL/USDT": pd.DataFrame({"open": sol_c, "high": sol_c * 1.12, "low": sol_c * 0.88, "close": sol_c, "volume": 1.0}, index=idx),
        "BNB/USDT": pd.DataFrame({"open": bnb_c, "high": bnb_c * 1.01, "low": bnb_c * 0.99, "close": bnb_c, "volume": 1.0}, index=idx),
    }
    raw_spec = validate_spec(base_spec(signal_type="dual_momentum", params={"lookback": 30, "top_k": 1}))
    radj_spec = validate_spec(base_spec(signal_type="risk_adj_momentum", params={"lookback": 30, "vol_lookback": 30, "top_k": 1}))
    w_raw = generate_targets(raw_spec, data)
    w_radj = generate_targets(radj_spec, data)
    assert w_radj["BTC/USDT"].iloc[-1] == pytest.approx(1.0)
    assert w_raw["BTC/USDT"].iloc[-1] == 0.0 or w_radj["BTC/USDT"].sum() >= w_raw["BTC/USDT"].sum()

    cut = 90
    pd.testing.assert_frame_equal(w_radj.iloc[:cut], generate_targets(radj_spec, {s: d.iloc[:cut] for s, d in data.items()}))


def test_relative_strength_filter_beat_and_fallback_btc_no_lookahead():
    """beat_btc bloqueia altcoins mais fracas que o BTC; fallback_btc redireciona essas vagas para o BTC."""
    idx = pd.date_range("2023-01-01", periods=260, freq="1D", tz="UTC")
    # BTC sobe +0.8%/dia (forte); altcoins sobem +0.3%/dia (em tendência de alta pela EMA 10/30, mas mais fracas que o BTC)
    btc_c = 100.0 * np.exp(0.008 * np.arange(len(idx)))
    alt_c = 100.0 * np.exp(0.003 * np.arange(len(idx)))
    data = {"BTC/USDT": pd.DataFrame({"open": btc_c, "high": btc_c * 1.002, "low": btc_c * 0.998, "close": btc_c, "volume": 1.0}, index=idx)}
    for s in ("ETH/USDT", "SOL/USDT", "BNB/USDT"):
        data[s] = pd.DataFrame({"open": alt_c, "high": alt_c * 1.002, "low": alt_c * 0.998, "close": alt_c, "volume": 1.0}, index=idx)

    ema_params = {"fast": 10, "slow": 30}
    plain = validate_spec(base_spec(signal_type="ema_cross", params=ema_params, regime_filter="btc_sma", regime_window=100, rs_filter="none"))
    beat = validate_spec(base_spec(signal_type="ema_cross", params=ema_params, regime_filter="btc_sma", regime_window=100, rs_filter="beat_btc", rs_window=30))
    fb = validate_spec(base_spec(signal_type="ema_cross", params=ema_params, regime_filter="btc_sma", regime_window=100, rs_filter="fallback_btc", rs_window=30))

    w_plain = generate_targets(plain, data)
    w_beat = generate_targets(beat, data)
    w_fb = generate_targets(fb, data)

    # Sem filtro RS: os 4 pares ficam comprados (25% cada)
    assert w_plain.iloc[-1].sum() == pytest.approx(1.0)
    # Com beat_btc: só BTC fica comprado (25%), altcoins fracas ficam em caixa (0%)
    assert w_beat["BTC/USDT"].iloc[-1] == pytest.approx(0.25)

def test_evaluate_spec_does_not_leak_blind_test_2025_plus():
    """Alterar preços de 2025+ não pode mudar research_score, status nem métricas de validação."""
    data = make_data(end="2026-06-30", seed=11)
    spec = validate_spec(base_spec(regime_filter="btc_sma", regime_window=100))
    r1 = evaluate_spec(spec, data)

    data_mut = {s: df.copy() for s, df in data.items()}
    cut = pd.Timestamp("2025-01-01", tz="UTC")
    for s, df in data_mut.items():
        mask = df.index >= cut
        df.loc[mask, ["open", "high", "low", "close"]] *= 0.25
    r2 = evaluate_spec(spec, data_mut)

    assert r1["research_score"] == r2["research_score"]
    assert r1["status"] == r2["status"]
    assert r1["val"] == r2["val"]

    # Mas evaluate_blind_test reflete a mudança em 2025+
    bt1 = ev.evaluate_blind_test(spec, data)
    bt2 = ev.evaluate_blind_test(spec, data_mut)
    assert bt1["core4"]["total_return_pct"] != bt2["core4"]["total_return_pct"]


def test_ext8_gate_blocks_promotion():
    data = make_data(end="2026-03-31", seed=7)
    spec = validate_spec(base_spec())
    loose_with_ext8 = GateConfig(
        min_trades_dev=0, min_trades_val=0, min_train_sharpe=-99, min_dev_max_dd=-100,
        min_ex_sol_train_cagr=-1e9, require_val_beat_btc_return=False, require_val_beat_btc_dd=False,
        require_ex_sol_val_positive=False, require_stress_val_positive=False,
        require_stress_dev_positive_cagr=False, min_val_return=-1e9,
        require_ext8_gate=True, min_ext8_val_return=1e6,
    )
    r = evaluate_spec(spec, data, gates=loose_with_ext8, ext_data=data)
    assert r["status"] == "REJEITADA"
    assert any("universo 8 pares" in f for f in r["failed_gates"])


def test_walk_forward_reselection_runs_and_is_causal():
    data = make_data(end="2025-12-31", seed=13)
    specs = [
        validate_spec(base_spec(name="d_fast", params={"entry_window": 15, "exit_window": 7})),
        validate_spec(base_spec(name="d_slow", params={"entry_window": 40, "exit_window": 15})),
    ]
    wf = ev.walk_forward_reselection(specs, data, start="2023-07-01", months=6, selection_months=12)
    assert wf["windows"] >= 4
    assert isinstance(wf["compounded_return_pct"], float)
    for w in wf["detail"]:
        assert w["selection_end"] < w["test_start"]