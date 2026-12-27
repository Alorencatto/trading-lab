"""Ciclo de paper trading: dados -> sinal da última vela fechada -> rebalanceamento idempotente."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import requests

from crypto_lab.data import DATA_DIR, EXTENDED_SYMBOLS, SYMBOLS, load_ohlcv, update_cache

PAPER_UNIVERSES = {"core4": SYMBOLS, "ext8": EXTENDED_SYMBOLS}
from crypto_lab.paper.broker import FEE, SLIPPAGE, LocalSimulator, TestnetClient, fetch_live_prices
from crypto_lab.paper.store import PaperStore, utc_now_str
from crypto_lab.strategies import donchian_targets, mean_reversion_targets, momentum_rotation_targets

log = logging.getLogger("paper")

ROOT = Path(__file__).resolve().parents[3]
STATE_DIR = ROOT / "paper_state"

STRATEGIES = {
    "donchian_1d": ("1d", donchian_targets),
    "mean_reversion_1d": ("1d", mean_reversion_targets),
    "momentum_weekly_1d": ("1d", momentum_rotation_targets),
}

WEIGHT_EPS = 1e-9
MIN_TRADE_USDT = 5.0  # ignora ajustes minúsculos no simulador local


def db_path_for(mode: str, state_dir: Path = STATE_DIR, tag: str | None = None) -> Path:
    """Banco padrão (baselines) ou banco separado por estratégia promovida (tag)."""
    suffix = f"_{tag}" if tag else ""
    name = f"paper_trading{suffix}.db" if mode == "local" else f"paper_trading_testnet{suffix}.db"
    return state_dir / name


def resolve_research_spec(ref: str):
    """Resolve 'research_best', um caminho .json ou o nome de um spec salvo em research/specs/."""
    from crypto_lab.research.dsl import load_spec, validate_spec
    from crypto_lab.research.loop import RESEARCH_DIR, read_experiments

    if ref == "research_best":
        path = RESEARCH_DIR / "best_spec.json"
        if not path.exists():
            raise FileNotFoundError("research/best_spec.json não existe. Rode scripts/research_loop.py primeiro.")
        return load_spec(path)
    p = Path(ref)
    if p.suffix == ".json" and p.exists():
        return load_spec(p)
    candidate = RESEARCH_DIR / "specs" / f"{ref}.json"
    if candidate.exists():
        return load_spec(candidate)
    for rec in reversed(read_experiments(RESEARCH_DIR / "experiments.jsonl")):
        if rec.get("name") == ref and "spec" in rec:
            return validate_spec(rec["spec"])
    raise FileNotFoundError(f"Spec não encontrado: {ref}")


def load_dotenv(path: Path) -> None:
    """Carrega .env simples (KEY=VALUE) sem sobrescrever variáveis já definidas."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


def notify(message: str) -> None:
    """Envia para Telegram se TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID existirem; senão, no-op."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": message},
            timeout=10,
        )
    except requests.RequestException as exc:
        log.warning("Falha ao enviar notificação Telegram: %s", exc)


@dataclass
class CycleReport:
    mode: str
    strategy: str
    candle_open_utc: str
    candle_close_utc: str
    already_processed: bool = False
    targets: dict[str, float] = field(default_factory=dict)
    signals: dict[str, str] = field(default_factory=dict)
    prices: dict[str, float] = field(default_factory=dict)
    closes: dict[str, float] = field(default_factory=dict)
    orders: list[dict] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    cash: float = 0.0
    equity: float = 0.0
    peak: float = 0.0
    drawdown: float = 0.0
    kill_switch: bool = False
    kill_triggered_now: bool = False
    positions: dict[str, dict] = field(default_factory=dict)
    initial_capital: float = 0.0


def refresh_data(timeframe: str, data_dir: Path = DATA_DIR, symbols: list[str] | None = None) -> dict[str, pd.DataFrame]:
    symbols = symbols or SYMBOLS
    for s in symbols:
        update_cache(s, timeframe, data_dir)
    return {s: load_ohlcv(s, timeframe, data_dir) for s in symbols}


def latest_common_candle(data: dict[str, pd.DataFrame]) -> pd.Timestamp:
    return min(df.index[-1] for df in data.values())


def compute_targets(strategy: str, data: dict[str, pd.DataFrame], candle: pd.Timestamp, spec=None) -> dict[str, float]:
    SYMBOLS = list(data.keys())
    if spec is not None:
        from crypto_lab.research.ensemble import EnsembleSpec, generate_ensemble_targets
        from crypto_lab.research.signals import generate_targets

        trimmed = {s: df[df.index <= candle] for s, df in data.items()}
        gen = generate_ensemble_targets if isinstance(spec, EnsembleSpec) else generate_targets
        row = gen(spec, trimmed).loc[candle]
        return {s: float(row[s]) for s in SYMBOLS}
    _, fn = STRATEGIES[strategy]
    trimmed = {s: df[df.index <= candle] for s, df in data.items()}
    targets = fn(trimmed)
    row = targets.loc[candle]
    return {s: float(row[s]) for s in SYMBOLS}


class PaperTrader:
    def __init__(
        self,
        mode: str = "local",
        strategy: str = "donchian_1d",
        capital: float = 10_000.0,
        max_drawdown: float = 0.25,
        state_dir: Path = STATE_DIR,
        data_dir: Path = DATA_DIR,
        fee: float = FEE,
        slippage: float = SLIPPAGE,
        testnet: TestnetClient | None = None,
        spec=None,
        universe: str = "core4",
    ):
        if universe not in PAPER_UNIVERSES:
            raise ValueError(f"universe deve ser um de {sorted(PAPER_UNIVERSES)}")
        self.universe = universe
        self.symbols = list(PAPER_UNIVERSES[universe])
        self.spec = spec
        if spec is not None:
            strategy = f"research:{spec.slug}"
        if mode not in ("local", "testnet"):
            raise ValueError("mode deve ser 'local' ou 'testnet'")
        if spec is None and strategy not in STRATEGIES:
            raise ValueError(f"estratégia inválida: {strategy}. Opções: {', '.join(STRATEGIES)}")
        if not 0 < max_drawdown < 1:
            raise ValueError("--max-drawdown deve estar entre 0 e 1 (ex.: 0.25)")
        self.mode = mode
        self.strategy = strategy
        self.timeframe = "1d" if spec is not None else STRATEGIES[strategy][0]
        self.capital = float(capital)
        self.max_drawdown = float(max_drawdown)
        self.data_dir = data_dir
        self.sim = LocalSimulator(fee, slippage)
        self.testnet = testnet
        tag = None
        if spec is not None:
            from crypto_lab.research.ensemble import EnsembleSpec
            tag = "ensemble" if isinstance(spec, EnsembleSpec) else spec.slug
        if universe != "core4":
            tag = f"{tag}_{universe}" if tag else universe
        self.store = PaperStore(db_path_for(mode, state_dir, tag))
        if mode == "testnet" and testnet is None:
            raise RuntimeError("Cliente Testnet não configurado.")

    # ------------------------------------------------------------------ setup
    def ensure_initialized(self) -> None:
        st = self.store
        if not st.initialized:
            st.initialize(self.capital, self.strategy, self.mode, self.max_drawdown, self.symbols)
            st.add_event("init", f"Paper trading iniciado: {self.capital:.2f} USDT, estratégia {self.strategy}, modo {self.mode}")
            st.commit()
            return
        if st.get("strategy") != self.strategy:
            raise RuntimeError(
                f"O estado salvo é da estratégia '{st.get('strategy')}', mas foi pedida '{self.strategy}'. "
                "Use --reset para recomeçar com outra estratégia."
            )
        st.set("max_drawdown", self.max_drawdown)
        st.commit()

    def reset(self) -> None:
        self.store.reset()
        self.ensure_initialized()

    # ------------------------------------------------------------------ valuation
    def _holdings(self) -> tuple[float, dict[str, float]]:
        """Caixa e quantidades. Local: banco. Testnet: saldos reais da conta Testnet."""
        if self.mode == "local":
            pos = self.store.positions()
            return self.store.get_float("cash"), {s: pos.get(s, {}).get("qty", 0.0) for s in self.symbols}
        bal = self.testnet.balances()
        cash = bal.get("USDT", 0.0)
        qty = {s: bal.get(s.split("/")[0], 0.0) for s in self.symbols}
        return cash, qty

    def _prices(self) -> dict[str, float]:
        if self.mode == "local":
            return fetch_live_prices(self.symbols)
        return self.testnet.prices(self.symbols)

    # ------------------------------------------------------------------ cycle
    def run_cycle(self, data: dict[str, pd.DataFrame] | None = None, prices: dict[str, float] | None = None) -> CycleReport:
        self.ensure_initialized()
        st = self.store
        if data is None:
            data = refresh_data(self.timeframe, self.data_dir, self.symbols)
        candle = latest_common_candle(data)
        step = pd.Timedelta(days=1) if self.timeframe == "1d" else pd.Timedelta(hours=4)
        candle_key = candle.strftime("%Y-%m-%d %H:%M:%S")
        close_str = (candle + step - pd.Timedelta(milliseconds=1)).strftime("%Y-%m-%d %H:%M:%S") + " UTC"

        targets = compute_targets(self.strategy, data, candle, self.spec)
        if prices is None:
            prices = self._prices()
        closes = {s: float(data[s].loc[candle, "close"]) for s in self.symbols}

        rep = CycleReport(
            mode=self.mode,
            strategy=self.strategy,
            candle_open_utc=candle.strftime("%Y-%m-%d %H:%M:%S") + " UTC",
            candle_close_utc=close_str,
            targets=targets,
            prices=prices,
            closes=closes,
            initial_capital=st.get_float("initial_capital"),
        )
        rep.signals = {s: ("COMPRADO" if targets[s] > WEIGHT_EPS else "CAIXA") for s in self.symbols}

        if st.is_processed(candle_key):
            rep.already_processed = True
            self._fill_valuation(rep, prices)
            return rep

        cash, qty = self._holdings()
        pos_value = sum(qty[s] * prices[s] for s in self.symbols)
        equity = cash + pos_value
        peak = max(st.get_float("peak_equity", equity), equity)
        dd = equity / peak - 1 if peak > 0 else 0.0
        kill = st.get("kill_switch") == "1"
        max_dd = st.get_float("max_drawdown", self.max_drawdown)
        if not kill and dd <= -max_dd:
            kill = True
            rep.kill_triggered_now = True
            msg = (f"KILL SWITCH acionado: drawdown {dd * 100:.2f}% atingiu o limite de -{max_dd * 100:.2f}% "
                   f"(patrimônio {equity:.2f}, pico {peak:.2f}). Novas compras bloqueadas.")
            st.add_event("kill_switch", msg)
            log.warning(msg)
            notify("[crypto-trading-lab] " + msg)

        prev_targets = st.targets()
        changed = any(abs(targets[s] - prev_targets.get(s, 0.0)) > WEIGHT_EPS for s in self.symbols)

        try:
            st.conn.execute("BEGIN")
            if changed:
                self._rebalance(rep, targets, prices, cash, qty, equity, kill, candle_key)
                for s in self.symbols:
                    st.set_target(s, targets[s])
            # Reavaliação após as ordens
            cash2, qty2 = self._holdings()
            pos_value2 = sum(qty2[s] * prices[s] for s in self.symbols)
            equity2 = cash2 + pos_value2
            peak2 = max(peak, equity2)
            dd2 = equity2 / peak2 - 1 if peak2 > 0 else 0.0
            if not kill and dd2 <= -max_dd:
                kill = True
                rep.kill_triggered_now = True
                st.add_event("kill_switch", f"KILL SWITCH acionado após ordens: drawdown {dd2 * 100:.2f}%")
            st.set("cash", cash2)
            st.set("peak_equity", peak2)
            st.set("kill_switch", "1" if kill else "0")
            st.mark_processed(candle_key, "rebalance" if changed else "hold")
            st.add_snapshot(candle_key, cash2, pos_value2, equity2, peak2, dd2, kill)
            st.conn.execute("COMMIT")
        except Exception:
            st.conn.execute("ROLLBACK")
            raise

        rep.cash, rep.equity, rep.peak, rep.drawdown, rep.kill_switch = cash2, equity2, peak2, dd2, kill
        rep.positions = self._position_view(qty2, prices)
        if rep.orders:
            lines = [f"{o['side']} {o['qty']:.6f} {o['symbol']} @ {o['fill_price']:.4f}" for o in rep.orders]
            notify("[crypto-trading-lab] Ordens paper: " + "; ".join(lines))
        return rep

    def _rebalance(self, rep, targets, prices, cash, qty, equity, kill, candle_key) -> None:
        st = self.store
        desired_qty = {s: targets[s] * equity / prices[s] for s in self.symbols}

        # 1) Vendas (sempre permitidas, inclusive com kill switch)
        for s in self.symbols:
            if targets[s] <= WEIGHT_EPS and qty[s] > 0:
                q_sell = qty[s]
            elif qty[s] > desired_qty[s] * (1 + 1e-9) and (qty[s] - desired_qty[s]) * prices[s] >= MIN_TRADE_USDT:
                q_sell = qty[s] - desired_qty[s]
            else:
                continue
            self._execute(rep, s, "SELL", q_sell, prices[s], candle_key)

        cash, qty = self._holdings()

        # 2) Compras
        buys = []
        for s in self.symbols:
            if targets[s] > WEIGHT_EPS and desired_qty[s] > qty[s] * (1 + 1e-9):
                q_buy = desired_qty[s] - qty[s]
                if q_buy * prices[s] < MIN_TRADE_USDT:
                    continue
                if kill:
                    rep.skipped.append(f"{s}: compra bloqueada pelo kill switch")
                    continue
                buys.append([s, q_buy])
        if self.mode == "local":
            total_cost = sum(q * self.sim.buy_cost_per_unit(prices[s]) for s, q in buys)
            scale = min(1.0, cash / total_cost) if total_cost > 0 else 1.0
        else:
            total_cost = sum(q * prices[s] * (1 + FEE) for s, q in buys)
            scale = min(1.0, cash / total_cost) if total_cost > 0 else 1.0
        for s, q_buy in buys:
            q_buy *= scale
            if q_buy <= 0:
                continue
            self._execute(rep, s, "BUY", q_buy, prices[s], candle_key)

    def _execute(self, rep, symbol, side, qty, ref_price, candle_key) -> None:
        st = self.store
        if self.mode == "local":
            fill = self.sim.sell(symbol, qty, ref_price) if side == "SELL" else self.sim.buy(symbol, qty, ref_price)
            cash = st.get_float("cash") + fill.cash_delta
            pos = st.positions().get(symbol, {"qty": 0.0, "cost_basis": 0.0})
            if side == "BUY":
                new_qty = pos["qty"] + fill.qty
                new_cost = pos["cost_basis"] + (-fill.cash_delta)
            else:
                frac = fill.qty / pos["qty"] if pos["qty"] > 0 else 1.0
                new_qty = max(pos["qty"] - fill.qty, 0.0)
                new_cost = pos["cost_basis"] * (1 - frac)
                if new_qty <= 1e-12:
                    new_qty, new_cost = 0.0, 0.0
            if cash < -1e-6:
                raise RuntimeError("Caixa negativo: rebalanceamento abortado.")
            st.set("cash", max(cash, 0.0))
            st.set_position(symbol, new_qty, new_cost)
            rec = dict(candle_open_utc=candle_key, symbol=symbol, side=side, qty=fill.qty, ref_price=ref_price,
                       fill_price=fill.fill_price, gross=fill.gross, fee=fill.fee, cash_after=max(cash, 0.0),
                       mode="local", note="simulado")
            st.add_order(**rec)
            rep.orders.append(rec)
            return

        # Testnet
        adj, why = self.testnet.adjust_qty(symbol, qty, ref_price)
        if adj <= 0:
            rep.skipped.append(f"{symbol} {side}: {why}")
            return
        cid = f"pt{candle_key.replace('-', '').replace(' ', '').replace(':', '')}{symbol.split('/')[0]}{side[0]}"
        resp = self.testnet.market_order(symbol, side, adj, client_order_id=cid)
        fills = resp.get("fills", [])
        exec_qty = float(resp.get("executedQty", adj))
        quote = float(resp.get("cummulativeQuoteQty", exec_qty * ref_price))
        avg = quote / exec_qty if exec_qty else ref_price
        fee_usdt = 0.0
        for f in fills:
            commission = float(f.get("commission", 0.0))
            asset = f.get("commissionAsset")
            if asset == "USDT":
                fee_usdt += commission
            elif asset == symbol.split("/")[0]:
                fee_usdt += commission * float(f.get("price", avg))
        cash_after, _ = self._holdings()
        rec = dict(candle_open_utc=candle_key, symbol=symbol, side=side, qty=exec_qty, ref_price=ref_price,
                   fill_price=avg, gross=quote, fee=fee_usdt, cash_after=cash_after, mode="testnet",
                   note=f"orderId={resp.get('orderId')} status={resp.get('status')}")
        st.add_order(**rec)
        rep.orders.append(rec)

    def _position_view(self, qty: dict[str, float], prices: dict[str, float]) -> dict[str, dict]:
        pos = self.store.positions()
        out = {}
        for s in self.symbols:
            q = qty.get(s, 0.0)
            cost = pos.get(s, {}).get("cost_basis", 0.0)
            value = q * prices[s]
            out[s] = {
                "qty": q,
                "price": prices[s],
                "value": value,
                "cost_basis": cost,
                "pnl": (value - cost) if (self.mode == "local" and q > 0) else None,
            }
        return out

    def _fill_valuation(self, rep: CycleReport, prices: dict[str, float]) -> None:
        st = self.store
        cash, qty = self._holdings()
        pos_value = sum(qty[s] * prices[s] for s in self.symbols)
        equity = cash + pos_value
        peak = max(st.get_float("peak_equity", equity), equity)
        rep.cash, rep.equity, rep.peak = cash, equity, peak
        rep.drawdown = equity / peak - 1 if peak > 0 else 0.0
        rep.kill_switch = st.get("kill_switch") == "1"
        rep.positions = self._position_view(qty, prices)
        rep.initial_capital = st.get_float("initial_capital")

    def status(self, prices: dict[str, float] | None = None) -> dict:
        st = self.store
        if not st.initialized:
            return {"initialized": False}
        if prices is None:
            prices = self._prices()
        cash, qty = self._holdings()
        pos_value = sum(qty[s] * prices[s] for s in self.symbols)
        equity = cash + pos_value
        peak = max(st.get_float("peak_equity", equity), equity)
        initial = st.get_float("initial_capital")
        return {
            "initialized": True,
            "mode": st.get("mode"),
            "strategy": st.get("strategy"),
            "created_at_utc": st.get("created_at_utc"),
            "initial_capital": initial,
            "cash": cash,
            "positions_value": pos_value,
            "equity": equity,
            "pnl": equity - initial,
            "pnl_pct": (equity / initial - 1) * 100 if initial else 0.0,
            "peak_equity": peak,
            "drawdown_pct": (equity / peak - 1) * 100 if peak else 0.0,
            "max_drawdown_limit_pct": -st.get_float("max_drawdown", self.max_drawdown) * 100,
            "kill_switch": st.get("kill_switch") == "1",
            "last_processed_candle_open_utc": st.last_processed(),
            "targets": st.targets(),
            "positions": self._position_view(qty, prices),
            "orders": st.orders(limit=10),
            "events": st.events(limit=5),
            "prices": prices,
        }
