"""Auditoria e comparativo dos bancos de paper trading contra o motor de backtest e o Buy & Hold BTC."""
from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from crypto_lab.data import DATA_DIR, EXTENDED_SYMBOLS, SYMBOLS, load_ohlcv
from crypto_lab.engine import FEE, SLIPPAGE, max_drawdown
from crypto_lab.paper.runner import (
    STATE_DIR,
    STRATEGIES,
    WEIGHT_EPS,
    filter_small_capital_weights,
    resolve_research_spec,
)

CASH_TOL = 1e-3
QTY_TOL = 1e-7
WEIGHT_TOL = 1e-6
DELAY_WARN_MINUTES = 60.0
PRICE_DRIFT_WARN_PCT = 1.0
PROMOTION_MIN_DAYS = 60
PROMOTION_TARGET_MAX_DAYS = 90
PROMOTION_MAX_AVG_DELAY_MINUTES = 10.0
PROSPECTIVE_START = "2026-12-28"


@dataclass
class AuditIssue:
    severity: str  # "WARN" | "FAIL"
    code: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class StrategyAuditReport:
    db_path: str
    db_name: str
    mode: str
    strategy: str
    timeframe: str
    universe_label: str
    symbols: list[str]
    created_at_utc: str | None
    initial_capital: float
    cash: float
    positions_value: float
    equity: float
    return_pct: float
    peak_equity: float
    current_drawdown_pct: float
    max_drawdown_pct: float
    kill_switch: bool
    processed_count: int
    first_candle_utc: str | None
    last_candle_utc: str | None
    orders_count: int
    buys_count: int
    sells_count: int
    total_fees_usdt: float
    exposure_pct: float
    avg_delay_minutes: float | None
    max_delay_minutes: float | None
    last_delay_minutes: float | None
    max_abs_price_drift_pct: float | None
    shadow_equity: float | None = None
    shadow_return_pct: float | None = None
    shadow_max_drawdown_pct: float | None = None
    tracking_diff_pct: float | None = None
    btc_equity: float | None = None
    btc_return_pct: float | None = None
    btc_gross_return_pct: float | None = None
    btc_max_drawdown_pct: float | None = None
    alpha_vs_btc_pct: float | None = None
    audit_status: str = "OK"  # "OK" | "WARN" | "FAIL"
    checks_passed: list[str] = field(default_factory=list)
    issues: list[AuditIssue] = field(default_factory=list)
    positions_detail: list[dict] = field(default_factory=list)
    snapshots_curve: list[dict] = field(default_factory=list)
    readiness: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


def _parse_utc(value: str) -> pd.Timestamp:
    clean = value.strip()
    if clean.endswith(" UTC"):
        clean = clean[:-4].strip()
    ts = pd.Timestamp(clean)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    else:
        ts = ts.tz_convert("UTC")
    return ts


def _step_for(timeframe: str) -> pd.Timedelta:
    return pd.Timedelta(days=1) if timeframe == "1d" else pd.Timedelta(hours=4)


def _universe_label(symbols: list[str]) -> str:
    if set(symbols) == set(SYMBOLS) and len(symbols) == len(SYMBOLS):
        return "core4"
    if set(symbols) == set(EXTENDED_SYMBOLS) and len(symbols) == len(EXTENDED_SYMBOLS):
        return "ext8"
    return f"{len(symbols)}pares"


def _order_symbols(raw_symbols: list[str]) -> list[str]:
    rank = {s: i for i, s in enumerate(EXTENDED_SYMBOLS)}
    return sorted(raw_symbols, key=lambda s: (rank.get(s, 999), s))


def discover_paper_dbs(state_dir: Path = STATE_DIR, mode: str = "all") -> list[Path]:
    """Lista os arquivos SQLite inicializados em `state_dir` sem modificá-los."""
    if not state_dir.exists():
        return []
    found: list[Path] = []
    for path in sorted(state_dir.glob("*.db")):
        if not path.is_file() or path.stat().st_size == 0:
            continue
        info = _read_raw_db(path)
        if info is None or info["meta"].get("initialized") != "1":
            continue
        db_mode = info["meta"].get("mode", "local")
        if mode != "all" and db_mode != mode:
            continue
        found.append(path)
    return found


def _read_raw_db(db_path: Path) -> dict | None:
    """Lê todas as tabelas relevantes do banco em modo somente leitura (`mode=ro`)."""
    uri = f"file:{Path(db_path).resolve()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        required = {"meta", "positions", "orders", "equity_snapshots", "processed_candles", "target_weights"}
        if not required.issubset(tables):
            conn.close()
            return None
        meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta").fetchall()}
        positions = {
            r["symbol"]: {"qty": float(r["qty"]), "cost_basis": float(r["cost_basis"])}
            for r in conn.execute("SELECT symbol, qty, cost_basis FROM positions").fetchall()
        }
        targets = {
            r["symbol"]: float(r["weight"])
            for r in conn.execute("SELECT symbol, weight FROM target_weights").fetchall()
        }
        processed = [
            dict(r)
            for r in conn.execute(
                "SELECT candle_open_utc, processed_at_utc, action FROM processed_candles ORDER BY candle_open_utc ASC"
            ).fetchall()
        ]
        orders = [
            dict(r)
            for r in conn.execute("SELECT * FROM orders ORDER BY id ASC").fetchall()
        ]
        snapshots = [
            dict(r)
            for r in conn.execute("SELECT * FROM equity_snapshots ORDER BY id ASC").fetchall()
        ]
        conn.close()
        return {
            "meta": meta,
            "positions": positions,
            "targets": targets,
            "processed": processed,
            "orders": orders,
            "snapshots": snapshots,
        }
    except sqlite3.Error:
        return None


def _try_load_ensemble_targets(slug: str, data: dict[str, pd.DataFrame], extra_research_dirs: list[Path]) -> pd.DataFrame | None:
    """Resolve um portfólio combinado (ensemble) em `research/ensembles/<slug>.json` ou `research/ensemble_spec.json`."""
    import json
    from crypto_lab.research.dsl import validate_spec
    from crypto_lab.research.loop import RESEARCH_DIR
    from crypto_lab.research.signals import generate_targets

    dirs = []
    for d in [RESEARCH_DIR] + extra_research_dirs:
        if d not in dirs and d.exists():
            dirs.append(d)

    candidates: list[Path] = []
    for d in dirs:
        candidates.append(d / "ensembles" / f"{slug}.json")
        candidates.append(d / "ensemble_spec.json")

    for path in candidates:
        if not path.exists():
            continue
        raw = json.loads(path.read_text())
        if not isinstance(raw, dict) or "components" not in raw:
            continue
        ens_name = str(raw.get("name", "")).strip().lower()
        if path.name == "ensemble_spec.json" and ens_name and ens_name != slug.lower() and slug != "ensemble":
            continue
        combined = None
        for comp in raw["components"]:
            ref = comp["spec"]
            w = float(comp["weight"])
            if isinstance(ref, dict):
                comp_spec = validate_spec(ref)
            else:
                comp_spec = None
                for d in dirs:
                    cp = d / "specs" / f"{ref}.json"
                    if cp.exists():
                        comp_spec = validate_spec(json.loads(cp.read_text()))
                        break
                if comp_spec is None:
                    comp_spec = resolve_research_spec(str(ref))
            t = generate_targets(comp_spec, data) * w
            combined = t if combined is None else combined.add(t, fill_value=0.0)
        if combined is not None:
            combined = combined.reindex(columns=list(data.keys())).fillna(0.0).clip(lower=0.0)
            total = combined.sum(axis=1)
            over = total > 1.0
            if over.any():
                combined.loc[over] = combined.loc[over].div(total[over], axis=0)
            return combined
    return None


def resolve_strategy_targets(
    strategy_name: str,
    data: dict[str, pd.DataFrame],
    extra_research_dirs: list[Path] | None = None,
) -> tuple[str, pd.DataFrame]:
    """Reconstrói o timeframe e a matriz completa de pesos-alvo teóricos para a estratégia."""
    extra_dirs = list(extra_research_dirs or [])
    if strategy_name.startswith("research:"):
        slug = strategy_name.split(":", 1)[1]
        from crypto_lab.research.dsl import load_spec
        from crypto_lab.research.signals import generate_targets

        try:
            spec = resolve_research_spec(slug)
            return "1d", generate_targets(spec, data)
        except FileNotFoundError:
            for d in extra_dirs:
                cand = d / "specs" / f"{slug}.json"
                if cand.exists():
                    return "1d", generate_targets(load_spec(cand), data)
            ens_targets = _try_load_ensemble_targets(slug, data, extra_dirs)
            if ens_targets is not None:
                return "1d", ens_targets
            raise
    if strategy_name in STRATEGIES:
        tf, fn = STRATEGIES[strategy_name]
        return tf, fn(data)
    raise ValueError(f"Estratégia desconhecida no banco: {strategy_name!r}")


def _align_data(data: dict[str, pd.DataFrame], symbols: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    opens = pd.DataFrame({s: data[s]["open"] for s in symbols}).sort_index()
    closes = pd.DataFrame({s: data[s]["close"] for s in symbols}).sort_index()
    mask = opens.notna().all(axis=1) & closes.notna().all(axis=1)
    return opens[mask], closes[mask]


def simulate_shadow_window(
    opens: pd.DataFrame,
    closes: pd.DataFrame,
    targets: pd.DataFrame,
    symbols: list[str],
    t0: pd.Timestamp,
    tk: pd.Timestamp,
    current_prices: dict[str, float],
    initial_capital: float,
    fee: float = FEE,
    slippage: float = SLIPPAGE,
) -> dict:
    """Simula a carteira teórica do backtest na exata janela `[t0 .. tk]` + marcação atual.

    Para cada vela fechada `t` em `[t0 .. tk]`:
    - O sinal decidido no fechamento de `t` executa na abertura da vela seguinte (`open(t+1)`),
      igual ao `engine.py`.
    - Se `t` for a última vela fechada do cache (ainda não existe `t+1` fechada), usa `close(t)`
      como abertura teórica da vela atual em formação e marca a mercado em `current_prices`.
    """
    idx = opens.index
    decision_bars = idx[(idx >= t0) & (idx <= tk)]
    cash = float(initial_capital)
    qty = {s: 0.0 for s in symbols}
    executed_target = {s: 0.0 for s in symbols}
    buy_mult = (1.0 + slippage) * (1.0 + fee)
    sell_mult = (1.0 - slippage) * (1.0 - fee)

    curve_points: list[tuple[pd.Timestamp, float]] = []

    for ts in decision_bars:
        pos_in_idx = int(idx.get_indexer([ts])[0])
        if pos_in_idx + 1 < len(idx):
            exec_prices = {s: float(opens.iloc[pos_in_idx + 1][s]) for s in symbols}
        else:
            exec_prices = {s: float(closes.loc[ts, s]) for s in symbols}

        raw_desired = {s: float(targets.loc[ts, s]) for s in symbols}
        equity_mark = cash + sum(qty[s] * exec_prices[s] for s in symbols)
        desired, _ = filter_small_capital_weights(raw_desired, equity_mark)
        changed = any(abs(desired[s] - executed_target[s]) > 1e-12 for s in symbols)
        if changed:
            equity_open = cash + sum(qty[s] * exec_prices[s] for s in symbols)
            desired_qty = {s: desired[s] * equity_open / exec_prices[s] for s in symbols}

            for s in symbols:
                if desired[s] <= 1e-15 and qty[s] > 0:
                    q_sell = qty[s]
                elif qty[s] > desired_qty[s] + 1e-15:
                    q_sell = qty[s] - desired_qty[s]
                else:
                    continue
                cash += q_sell * exec_prices[s] * sell_mult
                qty[s] = max(qty[s] - q_sell, 0.0)
                if qty[s] <= 1e-12:
                    qty[s] = 0.0

            buys = []
            for s in symbols:
                if desired_qty[s] > qty[s] + 1e-15 and desired[s] > 0:
                    q_buy = desired_qty[s] - qty[s]
                    cost = q_buy * exec_prices[s] * buy_mult
                    buys.append((s, q_buy, cost))
            total_cost = sum(b[2] for b in buys)
            scale = min(1.0, max(cash, 0.0) / total_cost) if total_cost > cash and total_cost > 0 else 1.0
            for s, q_buy, cost in buys:
                q_buy *= scale
                cost *= scale
                if q_buy <= 0:
                    continue
                cash -= cost
                qty[s] += q_buy
            if abs(cash) < 1e-9:
                cash = 0.0
            executed_target = desired

        snap_eq = cash + sum(qty[s] * exec_prices[s] for s in symbols)
        curve_points.append((ts, snap_eq))

    final_equity = cash + sum(qty[s] * current_prices[s] for s in symbols)
    eq_values = [p[1] for p in curve_points] + [final_equity]
    eq_series = pd.Series(eq_values, dtype=float)
    mdd = max_drawdown(eq_series, initial_capital)
    return {
        "equity": final_equity,
        "return_pct": (final_equity / initial_capital - 1.0) * 100.0 if initial_capital else 0.0,
        "max_drawdown_pct": mdd * 100.0,
        "curve": {ts.strftime("%Y-%m-%d %H:%M:%S"): val for ts, val in curve_points},
        "qty": qty,
        "cash": cash,
    }


def simulate_btc_benchmark(
    btc_df: pd.DataFrame,
    t0: pd.Timestamp,
    tk: pd.Timestamp,
    current_btc_price: float,
    initial_capital: float,
    fee: float = FEE,
    slippage: float = SLIPPAGE,
) -> dict:
    """Simula Buy & Hold de BTC/USDT entrando na abertura seguinte a `t0` (com custo de entrada)."""
    idx = btc_df.index
    if t0 not in idx:
        pos = int(idx.searchsorted(t0))
        pos = min(max(pos, 0), len(idx) - 1)
    else:
        pos = int(idx.get_indexer([t0])[0])

    if pos + 1 < len(idx):
        entry_ref = float(btc_df.iloc[pos + 1]["open"])
    else:
        entry_ref = float(btc_df.iloc[pos]["close"])

    buy_mult = (1.0 + slippage) * (1.0 + fee)
    btc_qty = initial_capital / (entry_ref * buy_mult)

    window = btc_df.loc[(btc_df.index >= t0) & (btc_df.index <= tk)]
    curve: dict[str, float] = {}
    eq_points: list[float] = []
    for ts in window.index:
        p_idx = int(idx.get_indexer([ts])[0])
        px = float(btc_df.iloc[p_idx + 1]["open"]) if p_idx + 1 < len(idx) else float(btc_df.loc[ts, "close"])
        val = btc_qty * px
        curve[ts.strftime("%Y-%m-%d %H:%M:%S")] = val
        eq_points.append(val)

    final_eq = btc_qty * current_btc_price
    eq_points.append(final_eq)
    mdd = max_drawdown(pd.Series(eq_points, dtype=float), initial_capital)
    return {
        "entry_ref_price": entry_ref,
        "current_price": current_btc_price,
        "equity": final_eq,
        "return_pct": (final_eq / initial_capital - 1.0) * 100.0 if initial_capital else 0.0,
        "gross_return_pct": (current_btc_price / entry_ref - 1.0) * 100.0 if entry_ref else 0.0,
        "max_drawdown_pct": mdd * 100.0,
        "curve": curve,
    }


def audit_db(
    db_path: Path,
    data_by_tf: dict[str, dict[str, pd.DataFrame]] | None = None,
    live_prices: dict[str, float] | None = None,
    data_dir: Path = DATA_DIR,
    delay_warn_minutes: float = DELAY_WARN_MINUTES,
    price_drift_warn_pct: float = PRICE_DRIFT_WARN_PCT,
) -> StrategyAuditReport:
    """Executa todas as verificações de auditoria e comparativo em um banco SQLite."""
    raw = _read_raw_db(db_path)
    if raw is None or raw["meta"].get("initialized") != "1":
        raise ValueError(f"Banco inválido ou não inicializado: {db_path}")

    meta = raw["meta"]
    mode = meta.get("mode", "local")
    strategy = meta["strategy"]
    initial_capital = float(meta.get("initial_capital", 10_000.0))
    stored_cash = float(meta.get("cash", initial_capital))
    stored_peak = float(meta.get("peak_equity", initial_capital))
    kill_switch = meta.get("kill_switch") == "1"
    created_at_utc = meta.get("created_at_utc")

    symbols = _order_symbols(list(raw["positions"].keys()) or list(raw["targets"].keys()) or list(SYMBOLS))
    tf_guess = "1d" if strategy.startswith("research:") else STRATEGIES.get(strategy, ("1d", None))[0]

    if data_by_tf is not None and tf_guess in data_by_tf:
        tf_data = {s: data_by_tf[tf_guess][s] for s in symbols}
        btc_df = data_by_tf[tf_guess].get("BTC/USDT")
    else:
        tf_data = {s: load_ohlcv(s, tf_guess, data_dir) for s in symbols}
        btc_df = tf_data.get("BTC/USDT") if "BTC/USDT" in tf_data else load_ohlcv("BTC/USDT", tf_guess, data_dir)

    extra_research = [Path(db_path).resolve().parent.parent / "research"]
    opens, closes = _align_data(tf_data, symbols)
    theo_targets: pd.DataFrame | None = None
    spec_missing_msg: str | None = None
    try:
        timeframe, raw_targets = resolve_strategy_targets(strategy, tf_data, extra_research_dirs=extra_research)
        theo_targets = raw_targets.reindex(opens.index).reindex(columns=symbols).fillna(0.0).astype(float)
    except (FileNotFoundError, ValueError) as exc:
        timeframe = tf_guess
        spec_missing_msg = str(exc)

    prices = {}
    for s in symbols:
        if live_prices and s in live_prices:
            prices[s] = float(live_prices[s])
        else:
            prices[s] = float(closes[s].iloc[-1])
    btc_price = (
        float(live_prices["BTC/USDT"])
        if (live_prices and "BTC/USDT" in live_prices)
        else float(btc_df["close"].iloc[-1])
    )

    processed = raw["processed"]
    orders = raw["orders"]
    snapshots = raw["snapshots"]
    stored_positions = raw["positions"]
    stored_targets = raw["targets"]

    issues: list[AuditIssue] = []
    checks_passed: list[str] = []

    # Testnet com ledger próprio (v2) é auditada como o modo local; bancos legados usavam o saldo total da conta.
    ledger_mode = mode == "local" or meta.get("ledger_version") == "2"

    # Avaliação atual de carteira
    if ledger_mode:
        qty_now = {s: stored_positions.get(s, {}).get("qty", 0.0) for s in symbols}
        pos_value = sum(qty_now[s] * prices[s] for s in symbols)
        cash = stored_cash
        equity = cash + pos_value
    else:
        # No modo testnet, a tabela `positions` local não guarda os saldos da corretora;
        # usamos o último snapshot registrado quando não consultamos a conta Testnet.
        qty_now = {s: stored_positions.get(s, {}).get("qty", 0.0) for s in symbols}
        issues.append(
            AuditIssue(
                "WARN",
                "legacy_testnet_accounting",
                "Banco Testnet com contabilidade antiga (saldo total da conta, incluindo airdrop). "
                "Rode paper_trade.py --mode testnet --status para migrar ou --reset.",
            )
        )
        if snapshots:
            first_snap = snapshots[0]
            first_candle_orders = [o for o in orders if o["candle_open_utc"] <= first_snap["candle_open_utc"]]
            if not first_candle_orders and float(first_snap["positions_value"]) > 10.0:
                issues.append(
                    AuditIssue(
                        "WARN",
                        "testnet_preexisting_balances",
                        f"Conta Testnet já possuía {float(first_snap['positions_value']):,.2f} USDT em ativos "
                        f"pré-existentes (airdrop da Testnet), distorcendo o retorno sobre {initial_capital:,.2f} USDT.",
                    )
                )
            last_snap = snapshots[-1]
            cash = float(last_snap["cash"])
            pos_value = float(last_snap["positions_value"])
            equity = float(last_snap["equity"])
        else:
            cash = stored_cash
            pos_value = 0.0
            equity = cash

    peak_equity = max(stored_peak, equity)
    current_dd_pct = (equity / peak_equity - 1.0) * 100.0 if peak_equity > 0 else 0.0
    snap_equities = [float(s["equity"]) for s in snapshots] + [equity]
    mdd_pct = max_drawdown(pd.Series(snap_equities, dtype=float), initial_capital) * 100.0
    return_pct = (equity / initial_capital - 1.0) * 100.0 if initial_capital else 0.0
    exposure_pct = (pos_value / equity * 100.0) if equity > 0 else 0.0

    buys_count = sum(1 for o in orders if o["side"] == "BUY")
    sells_count = sum(1 for o in orders if o["side"] == "SELL")
    total_fees = sum(float(o["fee"]) for o in orders)

    if kill_switch:
        issues.append(AuditIssue("WARN", "kill_switch_active", "Kill switch está ATIVO (novas compras bloqueadas)."))

    if not processed:
        issues.append(AuditIssue("WARN", "no_processed_candles", "Nenhuma vela foi processada ainda neste banco."))
        status = _overall_status(issues)
        return StrategyAuditReport(
            db_path=str(db_path),
            db_name=db_path.name,
            mode=mode,
            strategy=strategy,
            timeframe=timeframe,
            universe_label=_universe_label(symbols),
            symbols=symbols,
            created_at_utc=created_at_utc,
            initial_capital=initial_capital,
            cash=cash,
            positions_value=pos_value,
            equity=equity,
            return_pct=return_pct,
            peak_equity=peak_equity,
            current_drawdown_pct=current_dd_pct,
            max_drawdown_pct=mdd_pct,
            kill_switch=kill_switch,
            processed_count=0,
            first_candle_utc=None,
            last_candle_utc=None,
            orders_count=len(orders),
            buys_count=buys_count,
            sells_count=sells_count,
            total_fees_usdt=total_fees,
            exposure_pct=exposure_pct,
            avg_delay_minutes=None,
            max_delay_minutes=None,
            last_delay_minutes=None,
            max_abs_price_drift_pct=None,
            audit_status=status,
            checks_passed=checks_passed,
            issues=issues,
        )

    # 1) Continuidade de velas processadas
    proc_ts = [_parse_utc(r["candle_open_utc"]) for r in processed]
    t0, tk = proc_ts[0], proc_ts[-1]
    expected_in_range = list(opens.index[(opens.index >= t0) & (opens.index <= tk)])
    proc_set = set(proc_ts)
    missing_between = [ts for ts in expected_in_range if ts not in proc_set]
    if missing_between:
        sample = ", ".join(ts.strftime("%Y-%m-%d") for ts in missing_between[:5])
        issues.append(
            AuditIssue(
                "FAIL",
                "missing_candles_gap",
                f"Faltam {len(missing_between)} vela(s) entre {t0:%Y-%m-%d} e {tk:%Y-%m-%d} (ex.: {sample}).",
            )
        )
    else:
        checks_passed.append("continuidade_velas")

    latest_data_candle = opens.index[-1]
    if tk < latest_data_candle:
        pending_n = int(((opens.index > tk) & (opens.index <= latest_data_candle)).sum())
        issues.append(
            AuditIssue(
                "WARN",
                "pending_latest_candle",
                f"Há {pending_n} vela(s) fechada(s) no cache ainda não processada(s) (última no cache: {latest_data_candle:%Y-%m-%d}).",
            )
        )

    # 2) Reconciliação contábil de caixa e posições (modo local)
    if ledger_mode:
        replay_cash = initial_capital
        replay_qty = {s: 0.0 for s in symbols}
        accounting_errors: list[str] = []
        if stored_cash < -CASH_TOL:
            accounting_errors.append(f"caixa negativo ({stored_cash:.4f})")
        for s, q in qty_now.items():
            if q < -QTY_TOL:
                accounting_errors.append(f"posição negativa em {s} ({q:.8f})")

        for o in orders:
            sym = o["symbol"]
            side = o["side"]
            q = float(o["qty"])
            gross = float(o["gross"])
            fee_val = float(o["fee"])
            cash_after = float(o["cash_after"])
            if side == "BUY":
                replay_cash -= gross + fee_val
                replay_qty[sym] = replay_qty.get(sym, 0.0) + q
            elif side == "SELL":
                replay_cash += gross - fee_val
                replay_qty[sym] = max(replay_qty.get(sym, 0.0) - q, 0.0)
                if replay_qty[sym] <= 1e-12:
                    replay_qty[sym] = 0.0
            if abs(max(replay_cash, 0.0) - cash_after) > CASH_TOL:
                accounting_errors.append(
                    f"ordem #{o['id']} cash_after={cash_after:.4f} difere do replay={replay_cash:.4f}"
                )

        if abs(max(replay_cash, 0.0) - stored_cash) > CASH_TOL:
            accounting_errors.append(f"caixa salvo ({stored_cash:.4f}) difere da soma das ordens ({replay_cash:.4f})")
        for s in symbols:
            if abs(replay_qty[s] - qty_now[s]) > QTY_TOL:
                accounting_errors.append(
                    f"qtd salva de {s} ({qty_now[s]:.8f}) difere da soma das ordens ({replay_qty[s]:.8f})"
                )

        if accounting_errors:
            issues.append(
                AuditIssue("FAIL", "accounting_mismatch", "Divergência contábil: " + "; ".join(accounting_errors[:3]))
            )
        else:
            checks_passed.append("reconciliacao_contabil")

    # 3) Aderência das ações por vela (hold vs rebalance) ao motor teórico
    positions_detail: list[dict] = []
    if spec_missing_msg is not None or theo_targets is None:
        issues.append(
            AuditIssue(
                "WARN",
                "spec_not_found",
                f"Não foi possível reconstruir os sinais teóricos ({spec_missing_msg}); auditoria de sinais ignorada.",
            )
        )
        for s in symbols:
            val = qty_now[s] * prices[s]
            eff_w = (val / equity) if equity > 0 else 0.0
            positions_detail.append(
                {
                    "symbol": s,
                    "qty": qty_now[s],
                    "price": prices[s],
                    "value_usdt": val,
                    "effective_weight_pct": eff_w * 100.0,
                    "target_weight_pct": stored_targets.get(s, 0.0) * 100.0,
                    "stored_target_pct": stored_targets.get(s, 0.0) * 100.0,
                }
            )
    else:
        prev_theo = {s: 0.0 for s in symbols}
        action_mismatches: list[str] = []
        missing_in_cache: list[str] = []
        snap_eq_by_candle = {s["candle_open_utc"]: float(s["equity"]) for s in snapshots}
        prev_eq_est = initial_capital
        for row, ts in zip(processed, proc_ts):
            if ts not in theo_targets.index:
                missing_in_cache.append(row["candle_open_utc"])
                continue
            raw_theo = {s: float(theo_targets.loc[ts, s]) for s in symbols}
            cur_theo, _ = filter_small_capital_weights(raw_theo, prev_eq_est)
            changed = any(abs(cur_theo[s] - prev_theo[s]) > WEIGHT_EPS for s in symbols)
            expected_action = "rebalance" if changed else "hold"
            if row["action"] != expected_action:
                action_mismatches.append(f"{ts:%Y-%m-%d}: gravado={row['action']!r}, esperado={expected_action!r}")
            if changed:
                prev_theo = cur_theo
            prev_eq_est = snap_eq_by_candle.get(row["candle_open_utc"], prev_eq_est)

        if missing_in_cache:
            issues.append(
                AuditIssue(
                    "WARN",
                    "candle_not_in_cache",
                    f"{len(missing_in_cache)} vela(s) do banco não estão no cache local de dados (rode com --refresh).",
                )
            )
        elif action_mismatches:
            issues.append(
                AuditIssue(
                    "FAIL",
                    "action_drift",
                    "Ação gravada diverge do backtest em: " + "; ".join(action_mismatches[:3]),
                )
            )
        else:
            checks_passed.append("acoes_vs_backtest")

        # 4) Pesos-alvo salvos vs. sinal teórico da última vela processada
        if tk in theo_targets.index:
            raw_last = {s: float(theo_targets.loc[tk, s]) for s in symbols}
            expected_last, _ = filter_small_capital_weights(raw_last, equity)
            target_diffs = [
                f"{s}: banco={stored_targets.get(s, 0.0) * 100:.2f}% vs backtest={expected_last[s] * 100:.2f}%"
                for s in symbols
                if abs(stored_targets.get(s, 0.0) - expected_last[s]) > WEIGHT_TOL
            ]
            if target_diffs:
                issues.append(
                    AuditIssue(
                        "FAIL",
                        "target_weight_mismatch",
                        "Pesos-alvo salvos divergem do backtest na última vela: " + "; ".join(target_diffs),
                    )
                )
            else:
                checks_passed.append("pesos_alvo_atuais")

            # 5) Alinhamento das posições atuais com os pesos-alvo (modo local)
            pos_misaligned: list[str] = []
            for s in symbols:
                val = qty_now[s] * prices[s]
                eff_w = (val / equity) if equity > 0 else 0.0
                tgt_w = expected_last[s]
                positions_detail.append(
                    {
                        "symbol": s,
                        "qty": qty_now[s],
                        "price": prices[s],
                        "value_usdt": val,
                        "effective_weight_pct": eff_w * 100.0,
                        "target_weight_pct": tgt_w * 100.0,
                        "stored_target_pct": stored_targets.get(s, 0.0) * 100.0,
                    }
                )
                if ledger_mode:
                    if tgt_w <= WEIGHT_EPS and qty_now[s] > QTY_TOL:
                        pos_misaligned.append(f"{s} deveria estar em CAIXA (0%), mas tem qtd={qty_now[s]:.6f}")
                    elif tgt_w > WEIGHT_EPS and qty_now[s] <= QTY_TOL:
                        if kill_switch:
                            issues.append(
                                AuditIssue("WARN", "kill_blocked_position", f"{s} sem posição por bloqueio do kill switch.")
                            )
                        elif tgt_w * equity >= 5.0:
                            pos_misaligned.append(f"{s} deveria estar COMPRADO ({tgt_w * 100:.1f}%), mas está zerado")
            if ledger_mode:
                if pos_misaligned:
                    issues.append(AuditIssue("FAIL", "position_misaligned", "; ".join(pos_misaligned)))
                else:
                    checks_passed.append("alinhamento_posicoes")

    # 6) Atraso entre fechamento da vela e execução do ciclo
    step = _step_for(timeframe)
    delays_min: list[float] = []
    rebalance_late: list[str] = []
    for row, ts in zip(processed, proc_ts):
        candle_close_ts = ts + step
        proc_at = _parse_utc(row["processed_at_utc"])
        delay_m = max((proc_at - candle_close_ts).total_seconds() / 60.0, 0.0)
        delays_min.append(delay_m)
        if row["action"] == "rebalance" and delay_m > delay_warn_minutes:
            rebalance_late.append(f"{ts:%Y-%m-%d} (+{delay_m:.0f} min)")

    avg_delay = float(np.mean(delays_min)) if delays_min else None
    max_delay = float(np.max(delays_min)) if delays_min else None
    last_delay = delays_min[-1] if delays_min else None
    if rebalance_late:
        issues.append(
            AuditIssue(
                "WARN",
                "late_rebalance_execution",
                f"Rebalanceamento executado com atraso > {delay_warn_minutes:.0f} min após o fechamento: "
                + ", ".join(rebalance_late[:3]),
            )
        )
    elif last_delay is not None and last_delay > delay_warn_minutes:
        issues.append(
            AuditIssue(
                "WARN",
                "late_cycle_execution",
                f"Último ciclo rodou {last_delay:.0f} min após o fechamento da vela (verifique sleep/horário às 21:00 BRT).",
            )
        )
    else:
        checks_passed.append("pontualidade_execucao")

    # 7) Desvio de preço das ordens vs. abertura teórica do backtest
    drifts_pct: list[float] = []
    large_drifts: list[str] = []
    for o in orders:
        ots = _parse_utc(o["candle_open_utc"])
        sym = o["symbol"]
        ref_px = float(o["ref_price"])
        if sym not in opens.columns or ots not in opens.index:
            continue
        p_idx = int(opens.index.get_indexer([ots])[0])
        theo_px = float(opens.iloc[p_idx + 1][sym]) if p_idx + 1 < len(opens.index) else float(closes.loc[ots, sym])
        if theo_px > 0:
            drift = (ref_px / theo_px - 1.0) * 100.0
            drifts_pct.append(drift)
            if abs(drift) > price_drift_warn_pct:
                large_drifts.append(f"#{o['id']} {sym} {o['side']} ({drift:+.2f}%)")
    max_abs_drift = float(max((abs(d) for d in drifts_pct), default=0.0)) if drifts_pct else None
    if large_drifts:
        issues.append(
            AuditIssue(
                "WARN",
                "order_price_drift",
                f"Ordens com preço > {price_drift_warn_pct:.1f}% distante da abertura teórica: "
                + ", ".join(large_drifts[:3]),
            )
        )
    elif orders:
        checks_passed.append("preco_execucao_vs_abertura")

    # 8) Simulação Sombra (Backtest na mesma janela) + Benchmark Buy & Hold BTC
    shadow_eq = shadow_ret = shadow_dd = tracking_diff = None
    btc_eq = btc_ret = btc_gross = btc_dd = alpha_btc = None
    snapshots_curve: list[dict] = []

    if t0 in opens.index and tk in opens.index:
        btc = simulate_btc_benchmark(
            btc_df=btc_df,
            t0=t0,
            tk=tk,
            current_btc_price=btc_price,
            initial_capital=initial_capital,
        )
        btc_eq = btc["equity"]
        btc_ret = btc["return_pct"]
        btc_gross = btc["gross_return_pct"]
        btc_dd = btc["max_drawdown_pct"]
        alpha_btc = return_pct - btc_ret

        shadow_curve: dict[str, float] = {}
        if theo_targets is not None:
            shadow = simulate_shadow_window(
                opens=opens,
                closes=closes,
                targets=theo_targets,
                symbols=symbols,
                t0=t0,
                tk=tk,
                current_prices=prices,
                initial_capital=initial_capital,
            )
            shadow_eq = shadow["equity"]
            shadow_ret = shadow["return_pct"]
            shadow_dd = shadow["max_drawdown_pct"]
            tracking_diff = return_pct - shadow_ret
            shadow_curve = shadow["curve"]

        for snap in snapshots:
            ck = snap["candle_open_utc"]
            snapshots_curve.append(
                {
                    "candle_open_utc": ck,
                    "paper_equity": float(snap["equity"]),
                    "shadow_equity": shadow_curve.get(ck),
                    "btc_equity": btc["curve"].get(ck),
                }
            )
        snapshots_curve.append(
            {
                "candle_open_utc": "AGORA",
                "paper_equity": equity,
                "shadow_equity": shadow_eq,
                "btc_equity": btc_eq,
            }
        )

    status = _overall_status(issues)
    continuity_ok = "continuidade_velas" in checks_passed
    days_accumulated = int(len(processed)) if timeframe == "1d" else int(len(processed) // 6)
    # Janela prospectiva congelada em docs/regra_promocao.md: só velas >= 2026-12-28.
    # Campo adicional; days_accumulated continua contando todas as velas processadas.
    prospective_days = len(
        {
            str(row["candle_open_utc"])[:10]
            for row in processed
            if str(row["candle_open_utc"])[:10] >= PROSPECTIVE_START
        }
    )
    delay_ok = avg_delay is not None and avg_delay <= PROMOTION_MAX_AVG_DELAY_MINUTES
    audit_ok = status == "OK"
    pending_criteria: list[str] = []
    if days_accumulated < PROMOTION_MIN_DAYS:
        pending_criteria.append(
            f"acumular histórico ({days_accumulated}/{PROMOTION_MIN_DAYS} dias mínimos; meta {PROMOTION_MIN_DAYS} a {PROMOTION_TARGET_MAX_DAYS} dias)"
        )
    if not continuity_ok:
        pending_criteria.append("manter continuidade de velas sem lacunas")
    if not delay_ok:
        delay_txt = f"{avg_delay:.1f} min" if avg_delay is not None else "indisponível"
        pending_criteria.append(
            f"reduzir atraso médio para <= {PROMOTION_MAX_AVG_DELAY_MINUTES:.0f} min (atual: {delay_txt})"
        )
    if not audit_ok:
        pending_criteria.append(f"auditoria sem falhas ou avisos (status atual: {status})")
    readiness = {
        "days_accumulated": days_accumulated,
        "prospective_start": PROSPECTIVE_START,
        "prospective_days": prospective_days,
        "prospective_note": (
            "Somente velas >= 2026-12-28 contam para promoção. "
            "Cumprir os critérios não ativa o modo live."
        ),
        "min_days_required": PROMOTION_MIN_DAYS,
        "target_days_max": PROMOTION_TARGET_MAX_DAYS,
        "avg_delay_minutes": round(avg_delay, 2) if avg_delay is not None else None,
        "max_avg_delay_minutes": PROMOTION_MAX_AVG_DELAY_MINUTES,
        "continuity_ok": continuity_ok,
        "delay_ok": delay_ok,
        "audit_ok": audit_ok,
        "ready_for_promotion_review": len(pending_criteria) == 0,
        "pending_criteria": pending_criteria,
    }
    return StrategyAuditReport(
        db_path=str(db_path),
        db_name=db_path.name,
        mode=mode,
        strategy=strategy,
        timeframe=timeframe,
        universe_label=_universe_label(symbols),
        symbols=symbols,
        created_at_utc=created_at_utc,
        initial_capital=initial_capital,
        cash=cash,
        positions_value=pos_value,
        equity=equity,
        return_pct=return_pct,
        peak_equity=peak_equity,
        current_drawdown_pct=current_dd_pct,
        max_drawdown_pct=mdd_pct,
        kill_switch=kill_switch,
        processed_count=len(processed),
        first_candle_utc=processed[0]["candle_open_utc"],
        last_candle_utc=processed[-1]["candle_open_utc"],
        orders_count=len(orders),
        buys_count=buys_count,
        sells_count=sells_count,
        total_fees_usdt=total_fees,
        exposure_pct=exposure_pct,
        avg_delay_minutes=avg_delay,
        max_delay_minutes=max_delay,
        last_delay_minutes=last_delay,
        max_abs_price_drift_pct=max_abs_drift,
        shadow_equity=shadow_eq,
        shadow_return_pct=shadow_ret,
        shadow_max_drawdown_pct=shadow_dd,
        tracking_diff_pct=tracking_diff,
        btc_equity=btc_eq,
        btc_return_pct=btc_ret,
        btc_gross_return_pct=btc_gross,
        btc_max_drawdown_pct=btc_dd,
        alpha_vs_btc_pct=alpha_btc,
        audit_status=status,
        checks_passed=checks_passed,
        issues=issues,
        positions_detail=positions_detail,
        snapshots_curve=snapshots_curve,
        readiness=readiness,
    )


def _overall_status(issues: list[AuditIssue]) -> str:
    if any(i.severity == "FAIL" for i in issues):
        return "FAIL"
    if any(i.severity == "WARN" for i in issues):
        return "WARN"
    return "OK"


def audit_all(
    state_dir: Path = STATE_DIR,
    db_paths: list[Path] | None = None,
    mode: str = "all",
    data_by_tf: dict[str, dict[str, pd.DataFrame]] | None = None,
    live_prices: dict[str, float] | None = None,
    data_dir: Path = DATA_DIR,
) -> list[StrategyAuditReport]:
    """Audita todos os bancos descobertos (ou a lista explícita `db_paths`) e ordena por retorno."""
    paths = list(db_paths) if db_paths else discover_paper_dbs(state_dir, mode=mode)
    reports = [
        audit_db(p, data_by_tf=data_by_tf, live_prices=live_prices, data_dir=data_dir)
        for p in paths
    ]
    reports.sort(key=lambda r: (r.return_pct, -r.max_drawdown_pct), reverse=True)
    return reports


def plot_comparison_chart(reports: list[StrategyAuditReport], png_path: Path) -> Path:
    """Gera o gráfico PNG comparando as curvas normalizadas (base 100) vs. backtest sombra e B&H BTC."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    def _short(name: str, width: int = 32) -> str:
        clean = name.replace("research:", "")
        return clean if len(clean) <= width else clean[: width - 1] + "…"

    png_path = Path(png_path)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(12, 6.5), dpi=150)
    valid = [r for r in reports if r.snapshots_curve and r.initial_capital > 0]
    all_candles = sorted(
        {p["candle_open_utc"] for r in valid for p in r.snapshots_curve if p["candle_open_utc"] != "AGORA"}
    )
    has_now = any(p["candle_open_utc"] == "AGORA" for r in valid for p in r.snapshots_curve)
    x_keys = ["INICIO"] + all_candles + (["AGORA"] if has_now else [])
    x_labels = [
        "Início" if k == "INICIO" else ("Agora" if k == "AGORA" else k[:10])
        for k in x_keys
    ]
    key_idx = {k: i for i, k in enumerate(x_keys)}
    marker = "o" if len(x_keys) <= 20 else None

    for r in valid:
        pts = [
            (key_idx[p["candle_open_utc"]], p["paper_equity"] / r.initial_capital * 100.0, p)
            for p in r.snapshots_curve
            if p["candle_open_utc"] in key_idx
        ]
        if not pts:
            continue
        start_x = max(pts[0][0] - 1, 0)
        xs = [start_x] + [pt[0] for pt in pts]
        ys = [100.0] + [pt[1] for pt in pts]
        line = ax.plot(
            xs,
            ys,
            label=f"{_short(r.strategy, 32)} ({r.mode})",
            linewidth=2.0,
            marker=marker,
        )[0]
        if all(pt[2].get("shadow_equity") is not None for pt in pts):
            shadow_ys = [100.0] + [pt[2]["shadow_equity"] / r.initial_capital * 100.0 for pt in pts]
            ax.plot(
                xs,
                shadow_ys,
                linestyle=":",
                linewidth=1.3,
                color=line.get_color(),
                alpha=0.75,
                label=f"{_short(r.strategy, 28)} [backtest]",
            )

    if valid:
        longest = max(valid, key=lambda r: len(r.snapshots_curve))
        b_pts = [
            (key_idx[p["candle_open_utc"]], p["btc_equity"] / longest.initial_capital * 100.0)
            for p in longest.snapshots_curve
            if p["candle_open_utc"] in key_idx and p.get("btc_equity") is not None
        ]
        if b_pts and len(b_pts) == len(longest.snapshots_curve):
            b_start = max(b_pts[0][0] - 1, 0)
            ax.plot(
                [b_start] + [pt[0] for pt in b_pts],
                [100.0] + [pt[1] for pt in b_pts],
                linestyle="--",
                linewidth=1.6,
                color="#7f7f7f",
                marker=marker,
                label="Buy & Hold BTC/USDT (mesma janela)",
            )

    if x_keys:
        tick_step = max(1, len(x_keys) // 14)
        ticks = list(range(0, len(x_keys), tick_step))
        if ticks[-1] != len(x_keys) - 1:
            ticks.append(len(x_keys) - 1)
        ax.set_xticks(ticks)
        ax.set_xticklabels([x_labels[i] for i in ticks], rotation=30, ha="right")

    ax.axhline(100.0, color="black", linewidth=0.8, alpha=0.4)
    ax.set_title("Paper Trading vs. Backtest Sombra e Buy & Hold BTC (base 100)", fontsize=12)
    ax.set_ylabel("Patrimônio normalizado (início = 100)")
    ax.grid(True, alpha=0.3)
    handles, _ = ax.get_legend_handles_labels()
    if handles:
        ax.legend(loc="best", frameon=True, fontsize=9)
    fig.tight_layout()
    fig.savefig(png_path)
    plt.close(fig)
    return png_path
