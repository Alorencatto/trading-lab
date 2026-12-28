#!/usr/bin/env python3
"""Atualiza os ledgers locais de paper trading com a mesma vela fechada e cotação spot.

Mantém as quatro carteiras antigas do radar como controle (sem apagar histórico),
acompanha a estratégia congelada de best_spec.json (10.000 USDT e referência de 15 USDT),
acompanha o ensemble padrão em ledger isolado por slug e registra os ledgers prospectivos
de reversão (V1, V3 e V4 20d). Somente simulação local, sem chaves e sem ordens reais.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crypto_lab.data import SYMBOLS, load_ohlcv
from crypto_lab.paper.advisory import generate_advisory_briefing
from crypto_lab.paper.broker import fetch_live_prices
from crypto_lab.paper.lock import LockAlreadyHeldError, file_lock
from crypto_lab.paper.radar import PRIMARY
from crypto_lab.paper.reversal import (
    BTC,
    LEDGER,
    LEDGER_V3,
    LEDGER_V4_20D,
    record_paper,
    record_paper_v3,
    record_paper_v4_20d,
    snapshot_v3_prospective,
    snapshot_v4_20d_prospective,
)
from crypto_lab.paper.runner import STATE_DIR, PaperTrader, resolve_research_spec
from crypto_lab.research.ensemble import load_ensemble

ENSEMBLE_SPEC_PATH = ROOT / "research" / "ensemble_spec.json"
SMALL_CAPITAL_USDT = 15.0


def main():
    if len(sys.argv) != 1:
        raise SystemExit(
            "Uso: .venv/bin/python scripts/daily_local.py (somente simulação local)"
        )
    lock_path = STATE_DIR / "daily_local.lock"
    try:
        with file_lock(lock_path, blocking=False):
            return _run_daily_locked()
    except LockAlreadyHeldError as exc:
        raise SystemExit(str(exc))


def _run_trader(label: str, trader: PaperTrader, data: dict, prices: dict) -> None:
    try:
        report = trader.run_cycle(data=data, prices=prices)
        status = "já processada" if report.already_processed else "processada"
        delay_txt = f" (atraso {report.delay_minutes:.1f} min)" if report.delay_minutes is not None else ""
        print(f"{label} {status}{delay_txt}", flush=True)
    finally:
        trader.store.close()


def _run_daily_locked():
    os.environ["TELEGRAM_BOT_TOKEN"] = ""
    first = generate_advisory_briefing(
        mode_filter="local", user_capital_usdt=SMALL_CAPITAL_USDT, refresh=True
    )
    print(first["latest_path"], first["candle"], flush=True)
    data = {s: load_ohlcv(s, "1d") for s in SYMBOLS}
    expected = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=1)
    if (
        "market" not in first["radar"]
        or first["candle"] != str(expected.date())
        or any(d.index[-1] != expected for d in data.values())
    ):
        raise SystemExit("Verifique as velas antes de processar as carteiras.")
    prices = fetch_live_prices(SYMBOLS)
    observed = pd.Timestamp.now(tz="UTC")
    delay_min = max((observed - (expected + pd.Timedelta(days=1))).total_seconds() / 60.0, 0.0)
    print(f"Ciclo diário local: vela {expected.date()} | atraso após 00:00 UTC: {delay_min:.1f} min", flush=True)

    # 1) Quatro carteiras antigas do radar (mantidas como controle, sem apagar histórico)
    for slug in PRIMARY:
        trader = PaperTrader(mode="local", spec=resolve_research_spec(slug))
        _run_trader(slug, trader, data, prices)

    # 2) Estratégia congelada de best_spec.json (ledger próprio de 10.000 USDT e referência de 15 USDT)
    best_spec = resolve_research_spec("research_best")
    _run_trader(
        f"research_best ({best_spec.slug})",
        PaperTrader(mode="local", spec=best_spec),
        data,
        prices,
    )
    _run_trader(
        f"research_best_15usdt ({best_spec.slug}_cap15)",
        PaperTrader(mode="local", spec=best_spec, capital=SMALL_CAPITAL_USDT, ledger_tag="cap15"),
        data,
        prices,
    )

    # 3) Ensemble padrão em ledger isolado por slug (evita conflito com ensemble antigo)
    if ENSEMBLE_SPEC_PATH.exists():
        ens_spec = load_ensemble(ENSEMBLE_SPEC_PATH)
        _run_trader(
            f"ensemble ({ens_spec.slug})",
            PaperTrader(mode="local", spec=ens_spec),
            data,
            prices,
        )

    # 4) Ledgers prospectivos de reversão (V1, V3 e V4 20d, capital 15 USDT)
    reversal_v1 = record_paper(
        STATE_DIR / LEDGER, first["radar"]["reversal"], prices[BTC], observed
    )
    print("Reversão V1", reversal_v1["side"], flush=True)

    sig_v3 = snapshot_v3_prospective(data)
    reversal_v3 = record_paper_v3(
        STATE_DIR / LEDGER_V3, sig_v3, prices[BTC], observed, initial_capital=SMALL_CAPITAL_USDT
    )
    print("Reversão V3 (prospectivo)", reversal_v3["side"], flush=True)

    sig_v4 = snapshot_v4_20d_prospective(data)
    reversal_v4 = record_paper_v4_20d(
        STATE_DIR / LEDGER_V4_20D, sig_v4, prices, observed, initial_capital=SMALL_CAPITAL_USDT
    )
    print("Reversão V4 20d (prospectivo)", reversal_v4["side"], flush=True)

    subprocess.run(
        [sys.executable, str(ROOT / "scripts/paper_report.py"), "--mode", "local"],
        cwd=ROOT,
        check=True,
    )
    final = generate_advisory_briefing(mode_filter="local", user_capital_usdt=SMALL_CAPITAL_USDT)
    print(final["latest_path"], final["candle"], final["radar"]["status"])
    print(final["latest_path"].with_name("latest_radar.html"))
    return int(bool(final["radar"]["errors"]))


if __name__ == "__main__":
    sys.exit(main())
