"""Ciclo de paper trading: dados -> sinal da última vela fechada -> rebalanceamento idempotente."""
from __future__ import annotations

from crypto_lab.paper.lock import LockAlreadyHeldError, file_lock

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

MIN_SPOT_NOTIONAL_USDT = 5.0


def filter_small_capital_weights(
    targets: dict[str, float],
    capital_usdt: float,
    min_notional: float = MIN_SPOT_NOTIONAL_USDT,
    buffer: float = 1.04,
) -> tuple[dict[str, float], list[str]]:
    """Evita carteira multiativo onde um peso fique abaixo do mínimo nocional da Binance (5 USDT).

    Com capital pequeno (ex.: 15 USDT), se uma estratégia propõe 4 ativos a 25% (3,75 USDT cada),
    mantém apenas os maiores pesos que cabem acima de `min_notional * buffer` (ex.: até 2 ativos
    com 15 USDT) e redistribui o peso total ativo proporcionalmente entre eles. Se o capital total
    não atingir o mínimo nem para 1 ativo, mantém 100% em caixa.
    """
    threshold = min_notional * buffer
    out = {s: 0.0 for s in targets}
    active = [(s, float(w)) for s, w in targets.items() if float(w) > WEIGHT_EPS]
    if not active or capital_usdt <= 0:
        return dict(targets), []

    # Se todos os pesos ativos já atendem ao mínimo nocional, mantém intacto.
    if all(w * capital_usdt >= threshold for _, w in active):
        return dict(targets), []

    warnings: list[str] = []
    max_slots = int(capital_usdt // threshold)
    if max_slots <= 0:
        warnings.append(
            f"Capital ({capital_usdt:.2f} USDT) abaixo do mínimo operacional ({threshold:.2f} USDT); mantendo 100% em caixa."
        )
        return out, warnings

    total_active_weight = min(1.0, sum(w for _, w in active))
    ranked = sorted(active, key=lambda kv: kv[1], reverse=True)
    # Reduz número de ativos até que cada fatia fique >= threshold
    chosen = ranked[:max_slots]
    while chosen:
        sum_w = sum(w for _, w in chosen)
        scaled = [(s, total_active_weight * (w / sum_w)) for s, w in chosen]
        if all(sw * capital_usdt >= threshold for _, sw in scaled):
            for s, sw in scaled:
                out[s] = sw
            dropped = [s for s, _ in ranked[len(chosen):]]
            if dropped:
                warnings.append(
                    f"Capital pequeno ({capital_usdt:.2f} USDT): carteira concentrada em {len(chosen)} ativo(s) "
                    f"para respeitar mínimo de {min_notional:.2f} USDT (ignorados: {', '.join(dropped)})."
                )
            return out, warnings
        chosen = chosen[:-1]

    warnings.append(
        f"Capital ({capital_usdt:.2f} USDT) insuficiente para alocar acima de {threshold:.2f} USDT; mantendo 100% em caixa."
    )
    return out, warnings
LEDGER_VERSION = "2"  # Testnet: caixa/posições vêm do ledger da estratégia, não do saldo total da conta
MIN_TRADE_USDT = 5.0  # ignora ajustes minúsculos no simulador local


def db_path_for(mode: str, state_dir: Path = STATE_DIR, tag: str | None = None) -> Path:
    """Banco padrão (baselines) ou banco separado por estratégia promovida (tag)."""
    suffix = f"_{tag}" if tag else ""
    prefixes = {
        "local": "paper_trading",
        "testnet": "paper_trading_testnet",
        "live_dryrun": "paper_trading_live_dryrun",
        "live": "paper_trading_live",
    }
    if mode not in prefixes:
        raise ValueError(f"mode inválido para banco: {mode!r}")
    return state_dir / f"{prefixes[mode]}{suffix}.db"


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
    from crypto_lab.paper.telegram import TelegramClient, redact_token

    client = TelegramClient.from_env(require_chat_id=True)
    if client is None:
        return
    try:
        client.send_message(message)
    except Exception as exc:
        log.warning("Falha ao enviar notificação Telegram: %s", redact_token(str(exc), client.token))


def notify_error(context: str, error: BaseException | str) -> None:
    """Envia alerta de falha operacional para o Telegram (se configurado)."""
    from crypto_lab.paper.telegram import format_error_notification

    notify(format_error_notification(context, error))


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
    delay_minutes: float | None = None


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
        live=None,
        spec=None,
        universe: str = "core4",
        ledger_tag: str | None = None,
    ):
        if universe not in PAPER_UNIVERSES:
            raise ValueError(f"universe deve ser um de {sorted(PAPER_UNIVERSES)}")
        self.universe = universe
        self.symbols = list(PAPER_UNIVERSES[universe])
        self.spec = spec
        if spec is not None:
            strategy = f"research:{spec.slug}"
        if mode == "live" and live is not None and getattr(live, "dry_run", False):
            mode = "live_dryrun"
        if mode not in ("local", "testnet", "live", "live_dryrun"):
            raise ValueError("mode deve ser 'local', 'testnet', 'live' ou 'live_dryrun'")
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
        self.live = live
        self.broker = live if mode in ("live", "live_dryrun") else testnet
        tag = None
        if spec is not None:
            # Cada estratégia ou ensemble recebe ledger próprio pelo slug, evitando conflito entre versões de ensemble.
            tag = spec.slug
        if universe != "core4":
            tag = f"{tag}_{universe}" if tag else universe
        if ledger_tag:
            clean_tag = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in str(ledger_tag).strip())
            if clean_tag:
                tag = f"{tag}_{clean_tag}" if tag else clean_tag
        self.store = PaperStore(db_path_for(mode, state_dir, tag))
        if mode == "testnet" and testnet is None:
            raise RuntimeError("Cliente Testnet não configurado.")
        if mode in ("live", "live_dryrun") and live is None:
            raise RuntimeError("Cliente Live não configurado.")

    # ------------------------------------------------------------------ setup
    def _validate_live_preflight(self, cap_to_check: float, max_dd_to_check: float) -> None:
        from crypto_lab.paper.live import check_capital_feasibility, min_active_slot_weight

        self.live.safety.assert_allowed_to_start(cap_to_check)
        self.live.verify_key_restrictions()
        min_slot = min_active_slot_weight(self.strategy, self.symbols, self.spec)
        min_notional = self.live.max_min_notional(self.symbols)
        check_capital_feasibility(cap_to_check, max_dd_to_check, min_slot, min_notional, self.strategy)

    def ensure_initialized(self) -> None:
        st = self.store
        if not st.initialized:
            if self.mode == "testnet":
                self._check_testnet_capital()
            elif self.mode in ("live", "live_dryrun"):
                self._validate_live_preflight(self.capital, self.max_drawdown)
                if self.mode == "live":
                    self._check_live_capital()
            st.initialize(self.capital, self.strategy, self.mode, self.max_drawdown, self.symbols)
            st.add_event("init", f"Operação iniciada: {self.capital:.2f} USDT, estratégia {self.strategy}, modo {self.mode}")
            if self.mode in ("testnet", "live", "live_dryrun"):
                st.set("ledger_version", LEDGER_VERSION)
                scope_kind = "testnet_scope" if self.mode == "testnet" else "live_scope"
                st.add_event(scope_kind, self._foreign_assets_message())
            st.commit()
            return
        if self.mode == "testnet" and st.get("ledger_version") != LEDGER_VERSION:
            self._migrate_to_ledger()
        if self.mode in ("live", "live_dryrun"):
            saved_cap = st.get_float("initial_capital", self.capital)
            self._validate_live_preflight(saved_cap, self.max_drawdown)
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
    # ------------------------------------------------------------------ ledger (Testnet)
    def _check_testnet_capital(self) -> None:
        free = self.testnet.balances().get("USDT", 0.0)
        if free + 1e-9 < self.capital:
            raise RuntimeError(
                f"A conta Testnet tem apenas {free:.2f} USDT livres, menos que o capital da estratégia "
                f"({self.capital:.2f}). Use --capital menor ou recarregue a conta Testnet."
            )

    def _check_live_capital(self) -> None:
        from crypto_lab.paper.live import LiveSafetyError

        free = self.live.balances().get("USDT", 0.0)
        if free + 1e-9 < self.capital:
            raise LiveSafetyError(
                f"A conta Binance Spot tem apenas {free:.2f} USDT livres, menos que o capital configurado "
                f"({self.capital:.2f} USDT). Deposite/converta USDT ou reduza --capital."
            )

    def _foreign_assets_message(self) -> str:
        bal = self.broker.balances()
        label = "Testnet" if self.mode == "testnet" else "Binance Spot"
        bases = {s.split("/")[0] for s in self.symbols}
        others = {a: q for a, q in bal.items() if a != "USDT" and q > 0}
        listed = ", ".join(f"{q:g} {a}" + ("" if a in bases else " (fora do universo)") for a, q in sorted(others.items()))
        kind = "testnet_scope" if self.mode == "testnet" else "live_scope"
        _ = kind
        return (
            f"Escopo {label}: a estratégia controla somente {self.capital:.2f} USDT e as posições das "
            f"próprias ordens. Saldos pré-existentes na conta (ignorados): USDT livre {bal.get('USDT', 0.0):.2f}"
            + (f"; {listed}" if listed else "")
        )

    def _migrate_to_ledger(self) -> None:
        """Bancos Testnet antigos usavam o saldo total da conta; recomeça o ledger próprio com o capital inicial."""
        st = self.store
        if st.order_count() > 0:
            raise RuntimeError(
                "Este banco Testnet foi criado com a contabilidade antiga (saldo total da conta) e já tem ordens. "
                "Rode --reset para recomeçar com o capital próprio da estratégia."
            )
        cap = st.get_float("initial_capital")
        with st.conn:
            st.set("cash", cap)
            st.set("peak_equity", cap)
            st.set("kill_switch", "0")
            st.set("ledger_version", LEDGER_VERSION)
            st.conn.execute("DELETE FROM equity_snapshots")
            st.add_event(
                "migration",
                "Migrado para ledger próprio: caixa/pico/snapshots antigos (baseados no saldo total da conta) "
                f"foram descartados; capital da estratégia = {cap:.2f} USDT.",
            )
            st.add_event("testnet_scope", self._foreign_assets_message())

    def _apply_ledger(self, symbol: str, side: str, qty: float, cash_delta: float) -> float:
        """Aplica um fill real ao ledger da estratégia e devolve o caixa resultante."""
        st = self.store
        cash = st.get_float("cash") + cash_delta
        pos = st.positions().get(symbol, {"qty": 0.0, "cost_basis": 0.0})
        if side == "BUY":
            new_qty = pos["qty"] + qty
            new_cost = pos["cost_basis"] + (-cash_delta)
        else:
            frac = qty / pos["qty"] if pos["qty"] > 0 else 1.0
            new_qty = max(pos["qty"] - qty, 0.0)
            new_cost = pos["cost_basis"] * (1 - frac)
            if new_qty <= 1e-12:
                new_qty, new_cost = 0.0, 0.0
        if cash < -1e-6:
            raise RuntimeError("Caixa do ledger negativo: rebalanceamento abortado.")
        st.set("cash", max(cash, 0.0))
        st.set_position(symbol, new_qty, new_cost)
        return max(cash, 0.0)

    def _holdings(self) -> tuple[float, dict[str, float]]:
        """Caixa e quantidades da ESTRATÉGIA (ledger próprio), nunca o saldo total da conta."""
        pos = self.store.positions()
        return self.store.get_float("cash"), {s: pos.get(s, {}).get("qty", 0.0) for s in self.symbols}

    def exchange_reconciliation(self) -> dict:
        """Compara o ledger com a corretora (Testnet ou Binance Spot): saldos externos e possíveis faltas."""
        bal = self.broker.balances()
        cash, qty = self._holdings()
        warnings: list[str] = []
        usdt_free = bal.get("USDT", 0.0)
        if self.mode != "live_dryrun" and usdt_free + 1e-6 < cash:
            warnings.append(f"USDT livre na conta ({usdt_free:.2f}) menor que o caixa do ledger ({cash:.2f})")
        elif self.mode == "live_dryrun" and usdt_free + 1e-6 < cash:
            warnings.append(f"[dry-run] Conta real tem {usdt_free:.2f} USDT livres (simulação usa ledger de {cash:.2f} USDT)")
        foreign: dict[str, float] = {}
        for s in self.symbols:
            base = s.split("/")[0]
            have = bal.get(base, 0.0)
            if self.mode != "live_dryrun" and have + 1e-8 < qty[s]:
                warnings.append(f"{base} na conta ({have:g}) menor que o ledger ({qty[s]:g})")
            extra = have - qty[s]
            if extra > 1e-12:
                foreign[base] = extra
        bases = {s.split("/")[0] for s in self.symbols}
        for a, q in bal.items():
            if a != "USDT" and a not in bases and q > 0:
                foreign[a] = q
        return {"usdt_free": usdt_free, "foreign_assets": foreign, "warnings": warnings}

    def _prices(self) -> dict[str, float]:
        if self.mode == "local":
            return fetch_live_prices(self.symbols)
        return self.broker.prices(self.symbols)

    # ------------------------------------------------------------------ cycle
    def run_cycle(self, data: dict[str, pd.DataFrame] | None = None, prices: dict[str, float] | None = None) -> CycleReport:
        lock_path = self.store.path.with_suffix(".lock")
        with file_lock(lock_path, blocking=False):
            return self._run_cycle_locked(data=data, prices=prices)

    def _run_cycle_locked(self, data: dict[str, pd.DataFrame] | None = None, prices: dict[str, float] | None = None) -> CycleReport:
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

        candle_close_ts = candle + step
        delay_min = max((pd.Timestamp.now(tz="UTC") - candle_close_ts).total_seconds() / 60.0, 0.0)
        rep = CycleReport(
            mode=self.mode,
            strategy=self.strategy,
            candle_open_utc=candle.strftime("%Y-%m-%d %H:%M:%S") + " UTC",
            candle_close_utc=close_str,
            targets=targets,
            prices=prices,
            closes=closes,
            initial_capital=st.get_float("initial_capital"),
            delay_minutes=round(delay_min, 2),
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

        targets, small_cap_warnings = filter_small_capital_weights(targets, equity)
        for warn_msg in small_cap_warnings:
            log.warning(warn_msg)
            st.add_event("small_capital_filter", warn_msg)
        rep.targets = targets
        rep.signals = {s: ("COMPRADO" if targets[s] > WEIGHT_EPS else "CAIXA") for s in self.symbols}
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
        from crypto_lab.paper.telegram import format_cycle_notification

        cycle_msg = format_cycle_notification(rep)
        if cycle_msg:
            notify(cycle_msg)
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
            if q_buy * prices[s] < MIN_SPOT_NOTIONAL_USDT:
                rep.skipped.append(
                    f"{s}: compra de {q_buy * prices[s]:.2f} USDT ignorada por ficar abaixo do mínimo de {MIN_SPOT_NOTIONAL_USDT:.2f} USDT"
                )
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

        # Testnet / Live: só mexe no que pertence à estratégia (ledger), nunca no saldo total da conta.
        base = symbol.split("/")[0]
        bal = self.broker.balances()
        ledger_cash, ledger_qty = self._holdings()
        if side == "SELL":
            qty = min(qty, ledger_qty[symbol])
            if self.mode != "live_dryrun":
                free = bal.get(base, 0.0)
                if free + 1e-12 < qty:
                    msg = f"{symbol} SELL: saldo na conta ({free:g} {base}) menor que o ledger; vendendo só o disponível"
                    rep.skipped.append(msg)
                    st.add_event("reconcile", msg)
                    qty = free
        else:
            max_cost = ledger_cash if self.mode == "live_dryrun" else min(bal.get("USDT", 0.0), ledger_cash)
            est = qty * ref_price * (1 + FEE)
            if est > max_cost:
                qty = max(max_cost, 0.0) / (ref_price * (1 + FEE)) * 0.999
        adj, why = self.broker.adjust_qty(symbol, qty, ref_price)
        if adj <= 0:
            rep.skipped.append(f"{symbol} {side}: {why}")
            return
        prefix = "lv" if self.mode in ("live", "live_dryrun") else "pt"
        cid = f"{prefix}{candle_key.replace('-', '').replace(' ', '').replace(':', '')}{base}{side[0]}"
        if self.mode in ("live", "live_dryrun"):
            resp = self.live.market_order(symbol, side, adj, ref_price=ref_price, client_order_id=cid)
        else:
            resp = self.testnet.market_order(symbol, side, adj, client_order_id=cid)
        fills = resp.get("fills", [])
        exec_qty = float(resp.get("executedQty", adj))
        if exec_qty <= 0:
            rep.skipped.append(f"{symbol} {side}: ordem sem execução (status={resp.get('status')})")
            return
        quote = float(resp.get("cummulativeQuoteQty", exec_qty * ref_price))
        avg = quote / exec_qty
        fee_usdt = 0.0  # taxa paga em USDT (debitada do caixa)
        fee_base = 0.0  # taxa paga no próprio ativo (reduz a quantidade recebida)
        fee_other = 0.0  # taxa em outro ativo (ex.: BNB)
        for f in fills:
            commission = float(f.get("commission", 0.0))
            asset = f.get("commissionAsset")
            if asset == "USDT":
                fee_usdt += commission
            elif asset == base:
                fee_base += commission
            elif commission > 0:
                if asset == "BNB" and hasattr(self.broker, "price_of"):
                    try:
                        fee_other += commission * float(self.broker.price_of("BNB/USDT"))
                        continue
                    except Exception:
                        pass
                fee_other += float(f.get("qty", 0.0)) * float(f.get("price", avg)) * FEE
        fee_usdt += fee_other
        if side == "BUY":
            ledger_delta_qty = exec_qty - fee_base
            cash_delta = -(quote + fee_usdt)
        else:
            ledger_delta_qty = exec_qty + fee_base
            cash_delta = quote - fee_usdt
        cash_after = self._apply_ledger(symbol, side, ledger_delta_qty, cash_delta)
        note = f"orderId={resp.get('orderId')} status={resp.get('status')}"
        if fee_base:
            note += f" taxa_em_{base}={fee_base:g}"
        if fee_other:
            note += f" taxa_externa={fee_other:.4f}USDT"
        rec = dict(candle_open_utc=candle_key, symbol=symbol, side=side, qty=ledger_delta_qty, ref_price=ref_price,
                   fill_price=avg, gross=quote, fee=fee_usdt, cash_after=cash_after, mode=self.mode, note=note)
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
                "pnl": (value - cost) if q > 0 else None,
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
        if self.mode == "testnet":
            self.ensure_initialized()  # aplica a migração do ledger em bancos antigos
        if prices is None:
            prices = self._prices()
        cash, qty = self._holdings()
        pos_value = sum(qty[s] * prices[s] for s in self.symbols)
        equity = cash + pos_value
        peak = max(st.get_float("peak_equity", equity), equity)
        initial = st.get_float("initial_capital")
        out = {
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
        if self.mode in ("testnet", "live", "live_dryrun"):
            out["exchange"] = self.exchange_reconciliation()
        return out
