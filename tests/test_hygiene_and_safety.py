"""Testes de higiene operacional: retry 429/418, trava de arquivo, capital pequeno, Kronos e V5."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.btc_pullback import SETUP_15M, signal_bars, simulate  # noqa: E402
from crypto_lab.http import parse_retry_after, request_with_rate_limit  # noqa: E402
from crypto_lab.kronos import KRONOS_PAUSED  # noqa: E402
from crypto_lab.paper.lock import LockAlreadyHeldError, file_lock  # noqa: E402
from crypto_lab.paper.runner import filter_small_capital_weights  # noqa: E402
from crypto_lab.research.reversal_v5 import EXPERIMENT_STATUS  # noqa: E402


def _fake_resp(status: int, retry_after: str | None = None):
    r = MagicMock()
    r.status_code = status
    r.headers = {"Retry-After": retry_after} if retry_after is not None else {}
    r.text = ""
    return r


def test_parse_retry_after_seconds_and_cap():
    assert parse_retry_after("7") == pytest.approx(7.0)
    assert parse_retry_after("120", max_seconds=30.0) == pytest.approx(30.0)
    assert parse_retry_after(None, default_seconds=2.5) == pytest.approx(2.5)
    assert parse_retry_after("invalid-date", default_seconds=3.0) == pytest.approx(3.0)


def test_request_with_rate_limit_handles_429_and_418():
    resps = iter([
        _fake_resp(429, "2"),
        _fake_resp(418, "5"),
        _fake_resp(200),
    ])
    slept: list[float] = []
    out = request_with_rate_limit(
        lambda: next(resps),
        max_attempts=4,
        sleep_fn=slept.append,
    )
    assert out.status_code == 200
    assert slept == [2.0, 5.0]


def test_file_lock_blocks_concurrent_and_releases(tmp_path):
    lock_path = tmp_path / "runner.lock"
    with file_lock(lock_path, blocking=False):
        with pytest.raises(LockAlreadyHeldError):
            with file_lock(lock_path, blocking=False):
                pass
    # Após sair do contexto, a trava pode ser adquirida novamente
    with file_lock(lock_path, blocking=False):
        assert lock_path.exists()


def test_small_capital_15_usdt_avoids_sub_5_usdt_weights():
    targets = {"BTC/USDT": 0.25, "ETH/USDT": 0.25, "SOL/USDT": 0.25, "BNB/USDT": 0.25}
    adj, warnings = filter_small_capital_weights(targets, capital_usdt=15.0, min_notional=5.0)
    active = {s: w for s, w in adj.items() if w > 0}
    assert len(active) <= 2
    assert len(warnings) == 1
    for w in active.values():
        assert w * 15.0 >= 5.0
    assert sum(active.values()) == pytest.approx(1.0)

    # Capital abaixo do mínimo fica 100% em caixa
    adj_tiny, w_tiny = filter_small_capital_weights(targets, capital_usdt=4.0, min_notional=5.0)
    assert all(w == 0.0 for w in adj_tiny.values())
    assert len(w_tiny) == 1

    # Capital suficiente mantém todos os 4 pesos intactos
    adj_big, w_big = filter_small_capital_weights(targets, capital_usdt=100.0, min_notional=5.0)
    assert adj_big == targets
    assert w_big == []


def test_kronos_paused_and_v5_archived():
    assert KRONOS_PAUSED is True
    assert EXPERIMENT_STATUS == "ARCHIVED_EXPERIMENT"


def test_btc_pullback_simulate_maker_vs_taker_sensitivity():
    idx = pd.date_range("2025-01-01", periods=10, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [100.0] * 10,
        "high": [103.0] * 10,
        "low": [99.5] * 10,
        "close": [101.0] * 10,
        "volume": [10.0] * 10,
        "stop_distance": [1.0] * 10,
        "signal": [True] + [False] * 9,
    }, index=idx)
    m_zero, _, _ = simulate(df, 1000.0, setup=SETUP_15M, fee=0.0, slippage=0.0)
    m_taker, _, _ = simulate(df, 1000.0, setup=SETUP_15M, fee=0.001, slippage=0.0002)
    assert m_zero["trades"] == 1 and m_taker["trades"] == 1
    assert m_zero["return_pct"] > m_taker["return_pct"]
