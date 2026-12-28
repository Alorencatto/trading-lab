import json
import pytest

from bot import config, main
from bot.exchange import Binance, collect
from bot.research.scorer import rank


def test_env_is_private_and_execution_is_disabled(tmp_path, monkeypatch):
    for prefix in ("BINANCE_", "BINANCE_LIVE_"):
        for suffix in ("API_KEY", "API_SECRET"):
            monkeypatch.delenv(prefix + suffix, raising=False)
    monkeypatch.delenv("EXECUTION_ENABLED", raising=False)
    path = tmp_path / ".env"
    with pytest.raises(ValueError):
        config.load(path)
    path.write_text("BINANCE_LIVE_API_KEY=" + "a"*32 + "\nBINANCE_LIVE_API_SECRET=" + "b"*32)
    creds = config.load(path)
    assert "aaaa" not in repr(creds) and "bbbb" not in repr(creds)
    with pytest.raises(ValueError):
        Binance(creds).get("order")
    monkeypatch.setenv("EXECUTION_ENABLED", "true")
    with pytest.raises(ValueError):
        config.load(path)


@pytest.mark.parametrize("mode", ["live", "paper"])
def test_gate_before_network(mode):
    with pytest.raises(SystemExit) as exc:
        main.main([mode])
    assert exc.value.code == 2


def test_report_no_data_no_secret(tmp_path, monkeypatch):
    creds = config.Credentials("a"*32, "b"*32)
    monkeypatch.setattr(config, "load", lambda: creds)

    def offline(self, endpoint, **params):
        if endpoint == "time":
            return {"serverTime": 1798407323284}
        raise ValueError(creds.secret)

    monkeypatch.setattr(Binance, "get", offline)
    out = tmp_path / "audit.md"
    main.main(["research", "--symbols", "AAPLB,INVALID", "--out", str(out)])
    raw = out.with_suffix(".json").read_text()
    report = json.loads(raw)
    assert report["decision"]["verdict"] == "NO_GO"
    assert len(report["strategies"]) == 4
    assert all(a["gaps"] for a in report["audit"].values())
    assert creds.secret not in raw + out.read_text()


def test_gate_needs_positive_stress():
    def candidate():
        m = dict(trades=25, return_pct=2, drawdown_pct=1, sharpe=1, profit_factor=2)
        return dict(name="x", oos=m, double=m.copy(), gap=m.copy(), gaps=[],
                    symbols=["X"], folds=[{}, {}, {}])
    audit = {"X": dict(gaps=[], standard_taker_bps=10)}
    rows = [candidate() for _ in range(3)]
    assert rank(rows, audit)["verdict"] == "GO_PAPER"
    for row in rows:
        row["double"]["return_pct"] = -1
    assert rank(rows, audit)["verdict"] == "NO_GO"


def test_history_paginates_and_excludes_unclosed_bars(monkeypatch):
    client = Binance(config.Credentials("x", "y"))
    calls = []

    def page(endpoint, **params):
        calls.append(params["startTime"])
        start = params["startTime"]
        count = 1000 if start == 0 else 2
        return [[t, "100", "101", "99", "100", "1", t + 899999]
                for t in range(start, start + count * 900000, 900000)]

    monkeypatch.setattr(client, "get", page)
    history = client.history("AAPLBUSDT", "15m", 0, 1001 * 900000)
    assert len(history) == 1001
    assert calls == [0, 900000000]


def test_mixed_catalog_does_not_drop_valid_symbol(monkeypatch):
    client = Binance(config.Credentials("x", "y"))

    def fake(endpoint, **params):
        return {
            "time": {"serverTime": 1798407323284},
            "exchangeInfo": {"symbols": [dict(symbol="AAPLBUSDT", status="TRADING",
                isSpotTradingAllowed=True, orderTypes=["MARKET"], filters=[
                    dict(filterType="LOT_SIZE", minQty=".01", maxQty="100", stepSize=".01"),
                    dict(filterType="NOTIONAL", minNotional="5")])]},
            "ticker/bookTicker": dict(bidPrice="100", askPrice="101", bidQty="1", askQty="1"),
            "account/commission": {"standardCommission": {"taker": ".001"}},
            "klines": [[params.get("startTime"), 100, 101, 99, 100, 10, params.get("startTime")]],
        }[endpoint]

    monkeypatch.setattr(client, "get", fake)
    data, audit = collect(client, ["INVALIDUSDT", "AAPLBUSDT"], 1)
    assert list(data) == ["AAPLBUSDT"]
    assert audit["INVALIDUSDT"]["gaps"]
    assert audit["AAPLBUSDT"]["standard_taker_bps"] == 10
    assert audit["AAPLBUSDT"]["15m"]["bars"] == 1
