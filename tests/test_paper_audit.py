"""Testes do módulo de auditoria e comparativo do paper trading."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import SYMBOLS  # noqa: E402
from crypto_lab.engine import FEE, SLIPPAGE, run_backtest  # noqa: E402
from crypto_lab.paper.audit import audit_all, audit_db, discover_paper_dbs  # noqa: E402
from crypto_lab.paper.runner import PaperTrader  # noqa: E402
from crypto_lab.research.dsl import validate_spec  # noqa: E402
from crypto_lab.strategies import donchian_targets  # noqa: E402


def make_full_history(n: int = 260, trend: float = 0.015, end: str = "2026-02-10") -> dict[str, pd.DataFrame]:
    idx = pd.date_range(end=end, periods=n, freq="1D", tz="UTC")
    data: dict[str, pd.DataFrame] = {}
    for k, s in enumerate(SYMBOLS):
        asset_trend = trend * (1.0 + 0.05 * k)
        base = 100.0 * (1 + k) * np.exp(asset_trend * np.arange(n))
        open_px = base * 0.998
        close_px = base
        data[s] = pd.DataFrame(
            {
                "open": open_px,
                "high": np.maximum(open_px, close_px) * 1.01,
                "low": np.minimum(open_px, close_px) * 0.99,
                "close": close_px,
                "volume": 1000.0,
            },
            index=idx,
        )
    return data


def write_cache_csvs(data: dict[str, pd.DataFrame], data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    for sym, df in data.items():
        out = df.reset_index().rename(columns={"index": "timestamp"})
        out["timestamp"] = out["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        out.to_csv(data_dir / f"{sym.replace('/', '')}_1d.csv", index=False)


def slice_until(data: dict[str, pd.DataFrame], ts: pd.Timestamp) -> dict[str, pd.DataFrame]:
    return {s: df[df.index <= ts] for s, df in data.items()}


def test_shadow_matches_backtest_and_paper_exact_opens(tmp_path):
    """Quando o paper trading executa exatamente na abertura seguinte (t+1), o desvio vs. engine.py é zero."""
    full = make_full_history(n=250, trend=0.015, end="2026-02-10")
    idx = full[SYMBOLS[0]].index
    state_dir = tmp_path / "state"
    trader = PaperTrader(mode="local", strategy="donchian_1d", state_dir=state_dir)

    # Processa 5 velas seguidas (idx[-6] .. idx[-2]), executando cada uma no open da vela seguinte (idx[-5] .. idx[-1])
    decision_dates = list(idx[-6:-1])
    for j, c_ts in enumerate(decision_dates):
        next_ts = idx[idx.get_indexer([c_ts])[0] + 1]
        exec_open = {s: float(full[s].loc[next_ts, "open"]) for s in SYMBOLS}
        trader.run_cycle(data=slice_until(full, c_ts), prices=exec_open)
        # Ajusta processed_at_utc para 2 minutos após o fechamento (sem atraso)
        close_plus_2m = (c_ts + pd.Timedelta(days=1, minutes=2)).strftime("%Y-%m-%d %H:%M:%S UTC")
        trader.store.conn.execute(
            "UPDATE processed_candles SET processed_at_utc = ? WHERE candle_open_utc = ?",
            (close_plus_2m, c_ts.strftime("%Y-%m-%d %H:%M:%S")),
        )
    trader.store.commit()
    db_path = trader.store.path
    trader.store.close()

    # Marca a mercado no fechamento de idx[-1] (igual ao final de run_backtest(start=idx[-5], end=idx[-1]))
    final_closes = {s: float(full[s].loc[idx[-1], "close"]) for s in SYMBOLS}
    rep = audit_db(db_path, data_by_tf={"1d": full}, live_prices=final_closes)

    bt = run_backtest(
        full,
        donchian_targets(full),
        timeframe="1d",
        fee=FEE,
        slippage=SLIPPAGE,
        initial_capital=10_000.0,
        start=idx[-5].tz_localize(None).isoformat(),
        end=idx[-1].tz_localize(None).isoformat(),
    )

    assert rep.equity == pytest.approx(float(bt.equity.iloc[-1]), rel=1e-9)
    assert rep.shadow_equity == pytest.approx(float(bt.equity.iloc[-1]), rel=1e-9)
    assert rep.tracking_diff_pct == pytest.approx(0.0, abs=1e-9)
    # Único aviso esperado é que idx[-1] (última vela do cache) ainda não foi processada
    fail_codes = [i.code for i in rep.issues if i.severity == "FAIL"]
    assert fail_codes == []
    assert "reconciliacao_contabil" in rep.checks_passed
    assert "acoes_vs_backtest" in rep.checks_passed
    assert "pesos_alvo_atuais" in rep.checks_passed
    assert "alinhamento_posicoes" in rep.checks_passed


def test_day_one_hold_and_research_spec_clean_audit(tmp_path):
    """Audita no Dia 1 (apenas última vela fechada processada) para um spec do Research Loop."""
    full = make_full_history(n=250, trend=-0.01, end="2026-02-10")  # tendência de baixa -> hold em caixa
    spec = validate_spec(
        {
            "name": "keltner_50_20_b25_btc_sma200",
            "hypothesis": "teste",
            "signal_type": "keltner_breakout",
            "params": {"ema_window": 50, "atr_window": 20, "band_mult": 2.5, "exit_mult": 0.5},
            "regime_filter": "btc_sma",
            "regime_window": 200,
            "sizing_mode": "equal",
        }
    )
    state_dir = tmp_path / "state"
    trader = PaperTrader(mode="local", spec=spec, state_dir=state_dir)
    last_ts = full[SYMBOLS[0]].index[-1]
    prices = {s: float(full[s].loc[last_ts, "close"]) for s in SYMBOLS}
    trader.run_cycle(data=full, prices=prices)
    prompt_ts = (last_ts + pd.Timedelta(days=1, minutes=3)).strftime("%Y-%m-%d %H:%M:%S UTC")
    trader.store.conn.execute("UPDATE processed_candles SET processed_at_utc = ?", (prompt_ts,))
    trader.store.commit()
    db_path = trader.store.path
    trader.store.close()

    rep = audit_db(db_path, data_by_tf={"1d": full}, live_prices=prices)
    assert rep.audit_status == "OK"
    assert rep.issues == []
    assert rep.equity == pytest.approx(10_000.0)
    assert rep.shadow_equity == pytest.approx(10_000.0)
    assert rep.tracking_diff_pct == pytest.approx(0.0)


def test_detects_missing_candle_accounting_and_target_tampering(tmp_path):
    """Detecta buraco de velas, adulteração contábil e desalinhamento de pesos/posições."""
    full = make_full_history(n=250, trend=0.015, end="2026-02-10")
    idx = full[SYMBOLS[0]].index
    state_dir = tmp_path / "state"
    trader = PaperTrader(mode="local", strategy="donchian_1d", state_dir=state_dir)

    # Processa idx[-3] e pula idx[-2], indo direto para idx[-1]
    for c_ts in (idx[-3], idx[-1]):
        px = {s: float(full[s].loc[c_ts, "close"]) for s in SYMBOLS}
        trader.run_cycle(data=slice_until(full, c_ts), prices=px)

    # Adultera o caixa salvo e um peso-alvo para forçar falha contábil e de peso
    trader.store.set("cash", 1234.56)
    trader.store.set_target("BTC/USDT", 0.0)
    trader.store.commit()
    db_path = trader.store.path
    trader.store.close()

    prices = {s: float(full[s].iloc[-1]["close"]) for s in SYMBOLS}
    rep = audit_db(db_path, data_by_tf={"1d": full}, live_prices=prices)
    codes = {i.code for i in rep.issues}
    assert rep.audit_status == "FAIL"
    assert "missing_candles_gap" in codes
    assert "accounting_mismatch" in codes
    assert "target_weight_mismatch" in codes


def test_detects_late_execution_and_price_drift_warnings(tmp_path):
    """Detecta atraso > 60 min após fechamento da vela e preço de execução distante da abertura."""
    full = make_full_history(n=250, trend=0.015, end="2026-02-10")
    idx = full[SYMBOLS[0]].index
    state_dir = tmp_path / "state"
    trader = PaperTrader(mode="local", strategy="donchian_1d", state_dir=state_dir)

    c_ts = idx[-2]
    next_ts = idx[-1]
    # Executa com preço 3% acima da abertura real de next_ts (simulando atraso de várias horas)
    drifted_prices = {s: float(full[s].loc[next_ts, "open"]) * 1.03 for s in SYMBOLS}
    trader.run_cycle(data=slice_until(full, c_ts), prices=drifted_prices)
    late_ts = (c_ts + pd.Timedelta(days=1, hours=8)).strftime("%Y-%m-%d %H:%M:%S UTC")
    trader.store.conn.execute("UPDATE processed_candles SET processed_at_utc = ?", (late_ts,))
    trader.store.commit()
    db_path = trader.store.path
    trader.store.close()

    rep = audit_db(db_path, data_by_tf={"1d": full}, live_prices=drifted_prices)
    codes = {i.code for i in rep.issues}
    assert "late_rebalance_execution" in codes
    assert "order_price_drift" in codes
    assert rep.audit_status == "WARN"


def test_cli_end_to_end_offline_and_artifacts(tmp_path):
    """Valida descoberta de múltiplos bancos, execução CLI --offline e geração de CSV/JSON/PNG."""
    full = make_full_history(n=250, trend=0.015, end="2026-02-10")
    data_dir = tmp_path / "data"
    state_dir = tmp_path / "paper_state"
    out_dir = tmp_path / "results"
    write_cache_csvs(full, data_dir)

    last_ts = full[SYMBOLS[0]].index[-1]
    prices = {s: float(full[s].loc[last_ts, "close"]) for s in SYMBOLS}

    for spec_dict in (
        {
            "name": "keltner_50_20_b25_btc_sma200",
            "hypothesis": "teste keltner",
            "signal_type": "keltner_breakout",
            "params": {"ema_window": 50, "atr_window": 20, "band_mult": 2.5, "exit_mult": 0.5},
            "regime_filter": "btc_sma",
            "regime_window": 200,
            "sizing_mode": "equal",
        },
        {
            "name": "dual_momentum_30_top2_asset_sma200_atr3",
            "hypothesis": "teste dual momentum",
            "signal_type": "dual_momentum",
            "params": {"lookback": 30, "top_k": 2},
            "regime_filter": "asset_sma",
            "regime_window": 200,
            "atr_stop_mult": 3.0,
            "sizing_mode": "equal",
        },
    ):
        t = PaperTrader(mode="local", spec=validate_spec(spec_dict), state_dir=state_dir, data_dir=data_dir)
        t.run_cycle(data=full, prices=prices)
        t.store.close()

    dbs = discover_paper_dbs(state_dir)
    assert len(dbs) == 2
    reports = audit_all(state_dir=state_dir, data_dir=data_dir, live_prices=prices)
    assert len(reports) == 2

    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "paper_report.py"),
        "--state-dir",
        str(state_dir),
        "--data-dir",
        str(data_dir),
        "--out-dir",
        str(out_dir),
        "--offline",
        "--strict",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "COMPARATIVO E AUDITORIA DO PAPER TRADING" in proc.stdout
    assert (out_dir / "paper_comparison.csv").exists()
    assert (out_dir / "paper_audit_report.json").exists()
    assert (out_dir / "paper_comparison.png").exists()


def test_ensemble_and_missing_spec_graceful_audit(tmp_path):
    """Resolve ensembles em research/ensembles/*.json e não quebra quando um spec foi removido do disco."""
    import json

    full = make_full_history(n=250, trend=-0.01, end="2026-02-10")
    last_ts = full[SYMBOLS[0]].index[-1]
    prices = {s: float(full[s].loc[last_ts, "close"]) for s in SYMBOLS}

    state_dir = tmp_path / "paper_state"
    research_dir = tmp_path / "research" / "ensembles"
    research_dir.mkdir(parents=True, exist_ok=True)
    ens_payload = {
        "name": "ensemble_custom",
        "description": "teste ensemble",
        "components": [
            {
                "weight": 0.5,
                "spec": {
                    "name": "comp_a",
                    "hypothesis": "a",
                    "signal_type": "donchian",
                    "params": {"entry_window": 20, "exit_window": 10},
                    "regime_filter": "btc_sma",
                    "regime_window": 200,
                },
            },
            {
                "weight": 0.5,
                "spec": {
                    "name": "comp_b",
                    "hypothesis": "b",
                    "signal_type": "ema_cross",
                    "params": {"fast": 10, "slow": 50},
                    "regime_filter": "btc_sma",
                    "regime_window": 200,
                },
            },
        ],
    }
    (research_dir / "ensemble_custom.json").write_text(json.dumps(ens_payload))

    # 1) Banco apontando para research:ensemble_custom
    t = PaperTrader(mode="local", strategy="donchian_1d", state_dir=state_dir)
    t.run_cycle(data=full, prices=prices)
    t.store.set("strategy", "research:ensemble_custom")
    t.store.commit()
    ens_db = t.store.path
    t.store.close()

    rep_ens = audit_db(ens_db, data_by_tf={"1d": full}, live_prices=prices)
    assert "acoes_vs_backtest" in rep_ens.checks_passed
    assert "pesos_alvo_atuais" in rep_ens.checks_passed
    assert rep_ens.shadow_equity == pytest.approx(10_000.0)

    # 2) Banco apontando para um spec removido do disco -> WARN spec_not_found sem exceção
    from shutil import copy2

    orphan_db = state_dir / "paper_trading_orphan.db"
    copy2(ens_db, orphan_db)
    from crypto_lab.paper.store import PaperStore

    st2 = PaperStore(orphan_db)
    st2.set("strategy", "research:inexistente_xyz")
    st2.commit()
    st2.close()

    rep_orphan = audit_db(orphan_db, data_by_tf={"1d": full}, live_prices=prices)
    codes = {i.code for i in rep_orphan.issues}
    assert "spec_not_found" in codes
    assert rep_orphan.audit_status == "WARN"
    assert rep_orphan.btc_equity is not None

    # 3) Banco testnet com saldo pré-existente (airdrop da Testnet sem nenhuma ordem)
    testnet_db = state_dir / "paper_trading_testnet_airdrop.db"
    copy2(ens_db, testnet_db)
    st3 = PaperStore(testnet_db)
    st3.set("mode", "testnet")
    st3.set("strategy", "donchian_1d")
    st3.conn.execute("UPDATE equity_snapshots SET positions_value = 50000.0, equity = 60000.0")
    st3.commit()
    st3.close()

    rep_tn = audit_db(testnet_db, data_by_tf={"1d": full}, live_prices=prices)
    assert "testnet_preexisting_balances" in {i.code for i in rep_tn.issues}
