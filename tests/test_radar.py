import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from crypto_lab.data import SYMBOLS
from crypto_lab.paper.radar import (
    BTC,
    PRIMARY,
    build_radar,
    cash_study,
    market,
    net_return,
    render_html,
)
from crypto_lab.paper.runner import resolve_research_spec
from crypto_lab.research.signals import generate_targets


def history(n=410):
    idx = pd.date_range("2024-01-01", periods=n, tz="UTC")
    close = pd.Series(range(100, n + 100), index=idx, dtype=float)
    return {
        s: pd.DataFrame(
            {
                "open": close,
                "close": close,
                "high": close + 1,
                "low": close - 1,
                "volume": 10.0,
            }
        )
        for s in SYMBOLS
    }


def test_thresholds_use_next_close_and_exclude_future():
    data = history()
    m = market(data)
    c = data[BTC].close
    level = m["assets"][0]["sma_next"]
    assert level == pytest.approx((c.tail(199).sum() + level) / 200)
    risk = m["risk_next"]
    assert m["risk_on"]
    assert risk == pytest.approx(0.98 * (c.tail(149).sum() + risk) / 150)
    candle = c.index[-2]
    r = build_radar(data, candle, [], [], 15, c.index[-1])
    assert r["market"]["assets"][0]["close"] == c.iloc[-2]
    assert r["errors"] and "Revisão" in render_html(r)


def test_only_mature_breakouts_count():
    d = history()
    for df in d.values():
        df.iloc[-6, df.columns.get_loc("close")] += 5
        df.iloc[-1, df.columns.get_loc("close")] += 10
    assert market(d)["recent"]["n"] == 4
    assert market(d)["previous"]["n"] == 0


def test_cash_counts_transition_once_and_requires_exit_open():
    idx = pd.date_range("2024-01-01", periods=230, tz="UTC")
    weights = pd.DataFrame(1.0, index=idx, columns=list(PRIMARY))
    weights.iloc[201:204] = 0
    weights.iloc[205] = 0
    weights.iloc[222:] = 0
    opens = pd.Series(100.0, index=idx)
    opens.iloc[209] = 110
    study = cash_study(weights, opens)
    assert study["events"]["n"] == 1
    assert study["events"]["median_pct"] == pytest.approx(net_return(100, 110))
    assert study["double_cost"]["median_pct"] < study["events"]["median_pct"]


def test_block_stale_missing_day_and_kill_switch():
    data = history()
    t = data[BTC].index[-1]
    views, audits = [], []
    for slug in PRIMARY:
        key = "research:" + slug
        targets = generate_targets(resolve_research_spec(slug), data).iloc[-1].to_dict()
        views.append(
            SimpleNamespace(
                strategy_id=key,
                mode="local",
                last_processed_candle=t,
                new_targets=targets,
                universe_symbols=SYMBOLS,
                kill_switch=False,
            )
        )
        audits.append(
            SimpleNamespace(
                strategy=key,
                mode="local",
                last_candle_utc=t,
                audit_status="OK",
                kill_switch=False,
                last_delay_minutes=0,
                issues=[],
                processed_count=2,
            )
        )

    def check(days=1):
        return build_radar(data, t, views, audits, 15, t + pd.Timedelta(days=days))

    assert not check()["errors"]
    assert check(2)["errors"]
    audits[0].kill_switch = True
    assert check()["errors"]
    audits[0].kill_switch = False
    data[BTC] = data[BTC].drop(data[BTC].index[-5])
    assert "market" not in check()
