"""Folha de decisões do painel de operação. Somente leitura e consultiva.

Monta, a partir da última vela diária fechada, as decisões do operador e suspende a
conclusão quando a análise está fraca. Não envia ordens, não liga modo live, não usa
chaves e não lê `.env`. Os bancos SQLite são abertos em modo somente leitura.
"""

from __future__ import annotations

import json
import sqlite3
from html import escape
from pathlib import Path

import pandas as pd

from crypto_lab.paper.audit import (
    PROMOTION_MAX_AVG_DELAY_MINUTES,
    PROMOTION_MIN_DAYS,
    PROMOTION_TARGET_MAX_DAYS,
    _read_raw_db,
)
from crypto_lab.paper.reversal import LEDGER, LEDGER_V3, LEDGER_V4_20D, PROSPECTIVE_START

PROSPECTIVE_START_TS = pd.Timestamp(PROSPECTIVE_START, tz="UTC")
FROZEN_SPEC = "keltner_20_14_b2_x0"
LIVE_NOTE = (
    "Cumprir os critérios de promoção não ativa o modo live. O live continua bloqueado "
    "por dupla confirmação explícita (LIVE_ENABLED=1 e --confirm-live) e depende de decisão manual."
)
CONSULTIVE_NOTE = (
    "Folha consultiva e somente leitura. Não envia ordens, não altera carteiras e não liga o modo live. "
    "Diferencie alvo da regra, ledger prospectivo e simulação histórica."
)
LABEL_RULE = "alvo da regra"
LABEL_LEDGER = "ledger prospectivo"
LABEL_HISTORY = "simulação histórica"
LABEL_POSITION = "posição simulada no ledger"

PRIMARY_LABELS = {
    "keltner_50_20_b25_btc_sma200": "Keltner",
    "dual_momentum_30_top2_asset_sma200_atr3": "Dual momentum",
    "ema_10_50_btc_sma200": "EMA 10/50",
    "risk_mom_20_20_top2_btc150_buf2_invvol": "Momentum ajustado ao risco",
}


def number(x, digits=2):
    return f"{x:,.{digits}f}".translate(str.maketrans(".,", ",."))


def pct(x, digits=1):
    return number(100 * x, digits) + "%"


def _day(value) -> str | None:
    if value is None:
        return None
    return str(value)[:10]


def expected_closed_candle(now) -> str:
    now = pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    return str((now.normalize() - pd.Timedelta(days=1)).date())


def prospective_days(processed_days) -> int:
    """Conta velas distintas com abertura >= 2026-12-28 (janela prospectiva congelada)."""
    days = set()
    for value in processed_days:
        day = _day(value)
        if day and day >= PROSPECTIVE_START:
            days.add(day)
    return len(days)


def _read_ledger(path: Path):
    """Última linha e todas as velas de um ledger JSONL, sem escrever nada."""
    if not path.exists():
        return None
    try:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError):
        return None
    return rows or None


def _read_db(path: Path):
    if not path.exists() or path.stat().st_size == 0:
        return None
    raw = _read_raw_db(path)
    if raw is None or raw["meta"].get("initialized") != "1":
        return None
    return raw


def _weights_text(weights: dict) -> str:
    parts = [
        f"{s.split('/')[0]} {pct(float(w))}"
        for s, w in sorted(weights.items())
        if float(w) > 1e-9
    ]
    return " · ".join(parts) if parts else "100% USDT"


def _exposure(weights: dict) -> float:
    return float(sum(float(w) for w in weights.values()))


def _db_portfolio(key, name, role, path: Path, candle: str) -> dict:
    base = {"key": key, "name": name, "role": role, "source": path.name}
    raw = _read_db(path)
    if raw is None:
        return {**base, "present": False, "status": "ausente", "note": f"Sem banco {path.name}."}
    processed = raw["processed"]
    last = _day(processed[-1]["candle_open_utc"]) if processed else None
    targets = {s: float(w) for s, w in raw["targets"].items()}
    held = {s: float(p["qty"]) for s, p in raw["positions"].items()}
    in_position = any(q > 1e-12 for q in held.values())
    item = {
        **base,
        "present": True,
        "last_candle": last,
        "rule_target": {"label": LABEL_RULE, "weights": targets, "exposure": _exposure(targets)},
        "ledger_position": {
            "label": LABEL_POSITION,
            "state": "com posição" if in_position else "em caixa",
            "positions": {s: q for s, q in held.items() if q > 1e-12},
        },
        "capital_initial": float(raw["meta"].get("initial_capital", 0.0)),
        "kill_switch": raw["meta"].get("kill_switch") == "1",
        "prospective_days": prospective_days(p["candle_open_utc"] for p in processed),
        "processed_total": len(processed),
    }
    if last != candle:
        item["status"] = "desatualizada"
        item["note"] = f"Última vela processada {last or 'nenhuma'}, diferente da vela {candle}."
    else:
        item["status"] = "presente"
    return item


def _ledger_portfolio(key, name, path: Path, candle: str, historical: dict | None) -> dict:
    base = {"key": key, "name": name, "role": "reversão exploratória", "source": path.name}
    if historical is not None:
        base["historical_simulation"] = {
            "label": LABEL_HISTORY,
            "action": historical.get("action"),
            "target": historical.get("target"),
            "asset": historical.get("asset"),
        }
    rows = _read_ledger(path)
    if rows is None:
        return {**base, "present": False, "status": "ausente", "note": f"Sem arquivo {path.name}."}
    last = rows[-1]
    qty = float(last.get("qty") or 0.0)
    item = {
        **base,
        "present": True,
        "last_candle": _day(last.get("candle")),
        "ledger": {
            "label": LABEL_LEDGER,
            "state": "com posição" if qty > 1e-12 else "em caixa",
            "side": last.get("side"),
            "target": last.get("target"),
            "held_asset": last.get("held_asset"),
            "equity": last.get("equity"),
            "delay_minutes": last.get("delay_minutes"),
        },
        "prospective_days": prospective_days(r.get("candle") for r in rows),
        "processed_total": len(rows),
        "skipped_min": sum(1 for r in rows if r.get("side") == "SKIP_MIN" and _day(r.get("candle")) >= PROSPECTIVE_START),
    }
    if item["last_candle"] != candle:
        item["status"] = "desatualizada"
        item["note"] = f"Última vela registrada {item['last_candle']}, diferente da vela {candle}."
    else:
        item["status"] = "presente"
    return item


def collect_portfolios(radar: dict, state_dir, best_slug: str = FROZEN_SPEC, ensemble_slug: str | None = "ensemble_diversified") -> list[dict]:
    state_dir = Path(state_dir)
    candle = radar["candle"]
    out = []
    models = {m["name"]: m for m in radar.get("models", [])}
    for slug, name in PRIMARY_LABELS.items():
        item = _db_portfolio(slug, name, "controle", state_dir / f"paper_trading_{slug}.db", candle)
        model = models.get(name)
        if model is not None:
            item["audit"] = model.get("audit")
            item["delay_minutes"] = model.get("delay")
            item["audit_issues"] = list(model.get("issues") or [])
            if item["present"]:
                # O alvo da regra vem do radar, que já confere a reprodução histórica.
                item["rule_target"] = {
                    "label": LABEL_RULE,
                    "weights": dict(model["targets"]),
                    "exposure": _exposure(model["targets"]),
                    "changes": dict(model.get("changes") or {}),
                }
        out.append(item)
    out.append(
        _db_portfolio(
            "best_spec",
            f"best_spec {best_slug} (10.000 USDT)",
            "referência congelada",
            state_dir / f"paper_trading_{best_slug}.db",
            candle,
        )
    )
    out.append(
        _db_portfolio(
            "cap15",
            f"best_spec {best_slug} cap15 (15 USDT)",
            "referência congelada, capital de 15 USDT",
            state_dir / f"paper_trading_{best_slug}_cap15.db",
            candle,
        )
    )
    if ensemble_slug:
        out.append(
            _db_portfolio(
                "ensemble_diversified",
                f"Ensemble {ensemble_slug}",
                "portfólio combinado",
                state_dir / f"paper_trading_{ensemble_slug}.db",
                candle,
            )
        )
    out.append(_ledger_portfolio("reversal_v1", "Reversão v1", state_dir / LEDGER, candle, radar.get("reversal")))
    out.append(_ledger_portfolio("reversal_v3", "Reversão V3", state_dir / LEDGER_V3, candle, radar.get("reversal_v3")))
    out.append(
        _ledger_portfolio("reversal_v4_20d", "Reversão V4 20d", state_dir / LEDGER_V4_20D, candle, radar.get("reversal_v4"))
    )
    return out


def _triggers(data: dict | None, radar: dict) -> list[dict]:
    market = radar.get("market")
    if not market:
        return []
    rows = []
    btc_asset = next((a for a in market["assets"] if a["symbol"] == "BTC/USDT"), None)
    close = btc_asset["close"] if btc_asset else None
    chart = market.get("chart") or {}
    if close and chart.get("SMA200"):
        sma200 = float(chart["SMA200"][-1])
        rows.append({
            "trigger": "BTC contra a SMA200",
            "level": sma200,
            "distance_pct": 100 * (sma200 / close - 1),
            "reading": "BTC abaixo da SMA200" if close < sma200 else "BTC acima da SMA200",
        })
    if close and chart.get("SMA50"):
        sma50 = float(chart["SMA50"][-1])
        rows.append({
            "trigger": "BTC contra a SMA50",
            "level": sma50,
            "distance_pct": 100 * (sma50 / close - 1),
            "reading": "BTC abaixo da SMA50" if close < sma50 else "BTC acima da SMA50",
        })
    band = "+2%" if not market["risk_on"] else "−2%"
    rows.append({
        "trigger": f"Filtro SMA150 do BTC ({'reativa' if not market['risk_on'] else 'desliga'} com faixa {band})",
        "level": float(market["risk_next"]),
        "distance_pct": 100 * (market["risk_next"] / close - 1) if close else None,
        "reading": "filtro ativo" if market["risk_on"] else "filtro inativo",
    })
    if btc_asset:
        rows.append({
            "trigger": "Limiar da SMA200 do BTC no próximo fechamento",
            "level": float(btc_asset["sma_next"]),
            "distance_pct": float(btc_asset["gap_pct"]),
            "reading": "fechamento necessário para o BTC ficar acima da SMA200",
        })
        rows.append({
            "trigger": "Rompimento Donchian 20d do BTC",
            "level": float(btc_asset["high20"]),
            "distance_pct": 100 * (btc_asset["high20"] / close - 1),
            "reading": "máxima dos 20 dias até a vela fechada",
        })
    if data and "BTC/USDT" in data and close:
        btc = data["BTC/USDT"].loc[: pd.Timestamp(radar["candle"], tz="UTC")]
        if len(btc) >= 50:
            ema = btc["close"].ewm(span=50, adjust=False, min_periods=50).mean()
            prev = btc["close"].shift(1)
            tr = pd.concat(
                [btc["high"] - btc["low"], (btc["high"] - prev).abs(), (btc["low"] - prev).abs()], axis=1
            ).max(axis=1)
            atr = tr.ewm(alpha=1 / 20, adjust=False, min_periods=20).mean()
            upper = float((ema + 2.5 * atr).iloc[-1])
            rows.append({
                "trigger": "Canal de Keltner do BTC (EMA50 + 2,5 ATR20, mesmo cálculo do dossiê)",
                "level": upper,
                "distance_pct": 100 * (upper / close - 1),
                "reading": "banda superior na vela fechada",
            })
    for a in market["assets"]:
        if a["symbol"] == "BTC/USDT":
            continue
        rows.append({
            "trigger": f"{a['symbol'].split('/')[0]}: rompimento da máxima 20d",
            "level": float(a["high20"]),
            "distance_pct": 100 * (a["high20"] / a["close"] - 1),
            "reading": f"limiar SMA200 no próximo fechamento {number(a['sma_next'])} ({number(a['gap_pct'])}%)",
        })
    return rows


def _live_context(prices, radar) -> dict | None:
    market = radar.get("market")
    if not prices or not market:
        return None
    out = {}
    for a in market["assets"]:
        px = prices.get(a["symbol"])
        if px is None:
            continue
        out[a["symbol"]] = {
            "live_price": float(px),
            "close": float(a["close"]),
            "diff_pct": 100 * (float(px) / a["close"] - 1),
        }
    if not out:
        return None
    return {
        "label": "contexto",
        "note": "Preço ao vivo é apenas contexto e não entra em nenhuma decisão. As decisões usam só a vela diária fechada.",
        "prices": out,
    }


def _row(key, topic, action, reason, evidence, candle, state):
    return {
        "key": key,
        "topic": topic,
        "action": action,
        "reason": reason,
        "evidence": evidence,
        "candle": candle,
        "state": state,
    }


def build_decision_sheet(radar: dict, portfolios: list[dict], data: dict | None = None, prices=None, now=None) -> dict:
    candle = radar["candle"]
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    expected = expected_closed_candle(now)
    locks: list[str] = []
    if candle != expected:
        locks.append(f"Vela do radar {candle} diferente da última diária fechada esperada {expected}.")
    for err in radar.get("errors", []):
        locks.append(f"Erro do radar: {err}")
    if "market" not in radar:
        locks.append("Componente de mercado ausente no radar.")
    for key in ("reversal", "reversal_v3", "reversal_v4"):
        if key not in radar:
            locks.append(f"Componente {key} ausente no radar.")
    by_key = {p["key"]: p for p in portfolios}
    for slug, name in PRIMARY_LABELS.items():
        p = by_key.get(slug, {})
        model_present = any(m["name"] == name for m in radar.get("models", []))
        if not model_present:
            locks.append(f"{name}: carteira de controle ausente no radar.")
        audit = p.get("audit")
        if model_present and audit != "OK":
            locks.append(f"{name}: auditoria {audit or 'ausente'}, diferente de OK.")
        if p.get("kill_switch"):
            locks.append(f"{name}: kill switch ativo.")
    suspended = bool(locks)
    state = "suspensa" if suspended else "liberada"

    included = [p["name"] for p in portfolios if p.get("present") and p.get("status") == "presente"]
    absent = [p["name"] for p in portfolios if not p.get("present")]
    stale = [p["name"] for p in portfolios if p.get("present") and p.get("status") != "presente"]

    rows = []
    # 1. Alocação do paper
    alloc_evidence = []
    directions = []
    for slug, name in PRIMARY_LABELS.items():
        p = by_key.get(slug, {})
        rt = p.get("rule_target")
        if not p.get("present") or rt is None:
            alloc_evidence.append(f"{name}: ausente.")
            continue
        changes = rt.get("changes") or {}
        delta = sum(changes.values())
        if delta > 1e-9:
            verb = "aumentar"
        elif delta < -1e-9:
            verb = "reduzir"
        else:
            verb = "manter"
        directions.append(verb)
        pos = p.get("ledger_position", {})
        alloc_evidence.append(
            f"{name}: {verb} o {LABEL_RULE} em {_weights_text(rt['weights'])} "
            f"(exposição {pct(rt['exposure'])}); {LABEL_POSITION}: {pos.get('state', 'indisponível')}."
        )
    if not directions:
        alloc_action = "Sem carteira de controle disponível para decidir a alocação."
    elif len(set(directions)) == 1:
        alloc_action = {
            "manter": "Manter a exposição alvo das carteiras de controle.",
            "aumentar": "Aumentar a exposição alvo conforme a regra das carteiras de controle.",
            "reduzir": "Reduzir a exposição alvo conforme a regra das carteiras de controle.",
        }[directions[0]]
    else:
        alloc_action = "Seguir o alvo da regra de cada carteira de controle (há mudanças diferentes entre elas)."
    rows.append(_row(
        "alocacao",
        "Alocação do paper",
        alloc_action,
        "A alocação segue o alvo da regra calculado na vela fechada e já conferido contra a reprodução histórica. "
        "Alvo não é ordem executada nem posição real.",
        alloc_evidence,
        candle,
        state,
    ))

    # Reversões: rótulos separados
    rev_evidence = []
    for key in ("reversal_v1", "reversal_v3", "reversal_v4_20d"):
        p = by_key.get(key, {})
        hist = p.get("historical_simulation")
        hist_txt = (
            f"{LABEL_HISTORY}: {hist.get('action')} · alvo {pct(hist['target'], 0)}"
            + (f" em {hist['asset'].split('/')[0]}" if hist.get("asset") else "")
            if hist and hist.get("target") is not None
            else f"{LABEL_HISTORY}: indisponível"
        )
        if p.get("present"):
            led = p["ledger"]
            led_txt = f"{LABEL_LEDGER}: {led['state']} (última ação {led.get('side')}, vela {p.get('last_candle')})"
        else:
            led_txt = f"{LABEL_LEDGER}: ausente"
        rev_evidence.append(f"{p.get('name', key)}: {led_txt}; {hist_txt}.")
    rows.append(_row(
        "reversoes",
        "Reversões exploratórias",
        "Não usar a simulação histórica das reversões como decisão. Acompanhar apenas o ledger prospectivo.",
        "A simulação histórica pode indicar posição enquanto o ledger prospectivo está em caixa, "
        "por exemplo quando aguarda uma nova entrada. São registros diferentes.",
        rev_evidence,
        candle,
        state,
    ))

    # 2. Promoção
    tracked = [p for p in portfolios if p.get("present")]
    prosp = {p["name"]: p.get("prospective_days", 0) for p in tracked}
    max_days = max(prosp.values()) if prosp else 0
    promo_evidence = [
        f"Janela prospectiva: somente velas >= {PROSPECTIVE_START}. Mínimo de {PROMOTION_MIN_DAYS} dias contínuos "
        f"(meta {PROMOTION_MIN_DAYS} a {PROMOTION_TARGET_MAX_DAYS}).",
        "Dias prospectivos por carteira presente: "
        + ("; ".join(f"{k}: {v}" for k, v in prosp.items()) if prosp else "nenhuma carteira presente")
        + ".",
        f"Atraso médio exigido <= {PROMOTION_MAX_AVG_DELAY_MINUTES:.0f} min após 21:00 BRT, auditoria OK, "
        "nenhuma compra bloqueada pelo mínimo de 5 USDT, drawdown < 25% no paper e resultado líquido positivo "
        "após 0,10% de taxa + 0,05% de slippage, por regime.",
        "Compras abaixo de 5 USDT não ficam gravadas no SQLite; esse critério não é verificável pelo banco.",
        LIVE_NOTE,
    ]
    if candle < PROSPECTIVE_START:
        promo_reason = (
            f"A vela {candle} é anterior ao início da janela prospectiva ({PROSPECTIVE_START}). "
            "Nenhum dado até aqui conta para promoção."
        )
    elif max_days < PROMOTION_MIN_DAYS:
        promo_reason = f"Maior contagem prospectiva: {max_days} de {PROMOTION_MIN_DAYS} dias mínimos."
    else:
        promo_reason = (
            "A contagem mínima foi atingida em alguma carteira, mas a revisão depende de todos os critérios "
            "e de decisão manual."
        )
    rows.append(_row(
        "promocao",
        "Promoção",
        "Não promover nenhuma estratégia.",
        promo_reason,
        promo_evidence,
        candle,
        state,
    ))

    # 3. Estratégia congelada
    rows.append(_row(
        "estrategia_congelada",
        "Estratégia congelada",
        f"Não trocar a best_spec {FROZEN_SPEC}.",
        "A regra congelada proíbe promover ou trocar a estratégia com base no teste cego de 2025 a 2026.",
        ["docs/regra_promocao.md, seções 1 e 2.", f"Referência congelada: {FROZEN_SPEC}."],
        candle,
        state,
    ))

    # 4. Pendência operacional
    delays = [
        (p["name"], p.get("delay_minutes"))
        for p in portfolios
        if p["key"] in PRIMARY_LABELS and p.get("delay_minutes") is not None
    ]
    ledger_delays = [
        (p["name"], p["ledger"].get("delay_minutes"))
        for p in portfolios
        if p.get("ledger") and p["ledger"].get("delay_minutes") is not None
    ]
    late = [(n, d) for n, d in delays + ledger_delays if d > PROMOTION_MAX_AVG_DELAY_MINUTES]
    pend_evidence = [f"{n}: último atraso {number(d, 0)} min após o fechamento." for n, d in delays + ledger_delays]
    if not pend_evidence:
        pend_evidence = ["Sem registro de atraso disponível."]
    pend_evidence.append("Compras abaixo de 5 USDT vão para a lista de ignoradas do ciclo e não ficam gravadas no SQLite.")
    if late:
        pend_action = "Rodar o ciclo diário logo após 21:00 BRT (fechamento de 00:00 UTC)."
        pend_reason = (
            f"{len(late)} registro(s) com atraso acima de {PROMOTION_MAX_AVG_DELAY_MINUTES:.0f} min. "
            "A pontualidade é critério de promoção."
        )
    elif delays or ledger_delays:
        pend_action = "Manter o ciclo diário logo após 21:00 BRT."
        pend_reason = "Nenhum atraso registrado acima do limite de pontualidade."
    else:
        pend_action = "Conferir se o ciclo diário rodou logo após 21:00 BRT."
        pend_reason = "Não há registro de atraso para avaliar a pontualidade."
    rows.append(_row("pendencia_operacional", "Pendência operacional", pend_action, pend_reason, pend_evidence, candle, "liberada"))

    # 5. Curtíssimo prazo
    rows.append(_row(
        "curtissimo_prazo",
        "Curtíssimo prazo",
        "Não retomar pesquisa nem operação intraday ou de curtíssimo prazo.",
        "Os estudos de 15m e 1h ficaram negativos depois dos custos, e o laboratório não tem dados de livro de ofertas.",
        ["docs/decisao_curtissimo_prazo.md: status NÃO PROMOVER."],
        candle,
        "liberada",
    ))

    # 6. Live
    rows.append(_row(
        "live",
        "Modo live",
        "Não ligar o modo live.",
        "O laboratório está em validação prospectiva e o live depende de decisão manual do Augusto.",
        [LIVE_NOTE],
        candle,
        "liberada",
    ))

    # 7. Próximo fechamento
    triggers = _triggers(data, radar)
    trig_evidence = [
        f"{t['trigger']}: nível {number(t['level'])} USDT"
        + (f", distância {number(t['distance_pct'])}%" if t.get("distance_pct") is not None else "")
        + f" ({t['reading']})."
        for t in triggers
    ] or ["Gatilhos indisponíveis: componente de mercado ausente."]
    rows.append(_row(
        "proximo_fechamento",
        "Observar no próximo fechamento",
        "Observar os gatilhos no próximo fechamento diário, sem antecipar entrada.",
        "Distância positiva indica quanto o fechamento precisa subir para atingir o nível. "
        "Passar em um filtro não garante entrada.",
        trig_evidence,
        candle,
        state,
    ))

    if suspended:
        for row in rows:
            if row["state"] == "suspensa":
                row["suspended_action"] = row["action"]
                row["action"] = "Conclusão suspensa. Não usar esta linha como decisão até resolver os motivos."

    return {
        "title": "Folha de decisões",
        "state": state,
        "conclusion": "Conclusão suspensa" if suspended else "Conclusão liberada",
        "candle": candle,
        "expected_candle": expected,
        "quality_lock": {"suspended": suspended, "reasons": locks},
        "decisions": rows,
        "portfolios": portfolios,
        "included": included,
        "absent": absent,
        "stale": stale,
        "prospective": {
            "start": PROSPECTIVE_START,
            "min_days": PROMOTION_MIN_DAYS,
            "days_by_portfolio": prosp,
            "note": LIVE_NOTE,
        },
        "triggers": triggers,
        "live_context": _live_context(prices, radar),
        "labels": {
            "rule_target": LABEL_RULE,
            "prospective_ledger": LABEL_LEDGER,
            "historical_simulation": LABEL_HISTORY,
            "ledger_position": LABEL_POSITION,
        },
        "note": CONSULTIVE_NOTE,
    }


def attach_decision_sheet(radar: dict, state_dir, data=None, prices=None, now=None, **kwargs) -> dict:
    portfolios = collect_portfolios(radar, state_dir, **kwargs)
    radar["decision_sheet"] = build_decision_sheet(radar, portfolios, data=data, prices=prices, now=now)
    return radar["decision_sheet"]


def _portfolio_line(p: dict) -> str:
    parts = [f"{p['name']} ({p['role']}): {p['status']}"]
    if p.get("rule_target"):
        parts.append(f"{LABEL_RULE} {_weights_text(p['rule_target']['weights'])}")
    if p.get("ledger_position"):
        parts.append(f"{LABEL_POSITION} {p['ledger_position']['state']}")
    if p.get("ledger"):
        parts.append(f"{LABEL_LEDGER} {p['ledger']['state']}")
    if p.get("historical_simulation") and p["historical_simulation"].get("target") is not None:
        h = p["historical_simulation"]
        parts.append(f"{LABEL_HISTORY} {h.get('action')} · alvo {pct(h['target'], 0)}")
    if p.get("present"):
        parts.append(f"dias prospectivos {p.get('prospective_days', 0)}")
    if p.get("note"):
        parts.append(p["note"])
    return " · ".join(parts)


def decision_sheet_markdown(sheet: dict) -> str:
    lines = [
        f"## {sheet['title']} · {sheet['conclusion']}",
        "",
        f"Vela fechada usada: {sheet['candle']} (esperada {sheet['expected_candle']}). {sheet['note']}",
        "",
    ]
    if sheet["quality_lock"]["suspended"]:
        lines.append("Motivos da suspensão:")
        lines.extend(f"- {r}" for r in sheet["quality_lock"]["reasons"])
        lines.append("")
    lines.append("| Decisão | Ação | Estado | Motivo | Vela |")
    lines.append("| --- | --- | --- | --- | --- |")
    for d in sheet["decisions"]:
        # Linha suspensa: mostra a ação da regra, com o estado suspensa ao lado.
        lines.append(f"| {d['topic']} | {_shown_action(d)} | {d['state']} | {d['reason']} | {d['candle']} |")
    lines.append("")
    for d in sheet["decisions"]:
        lines.append(f"- Evidência · {d['topic']}: " + " ".join(d["evidence"]))
    lines.append("")
    lines.append("Carteiras:")
    lines.extend(f"- {_portfolio_line(p)}" for p in sheet["portfolios"])
    lines.append(
        "- Entraram na conclusão: " + (", ".join(sheet["included"]) if sheet["included"] else "nenhuma") + "."
    )
    if sheet["absent"]:
        lines.append("- Ausentes: " + ", ".join(sheet["absent"]) + ".")
    if sheet["stale"]:
        lines.append("- Desatualizadas: " + ", ".join(sheet["stale"]) + ".")
    if sheet.get("live_context"):
        ctx = sheet["live_context"]
        lines.append("")
        lines.append("Contexto (não decide): " + ctx["note"] + " " + "; ".join(
            f"{s.split('/')[0]} {number(v['live_price'])} ({number(v['diff_pct'])}% contra o fechamento)"
            for s, v in ctx["prices"].items()
        ))
    return "\n".join(lines) + "\n\n"


DELAY_LIMIT_MINUTES = 10.0


def _shown_action(d: dict) -> str:
    """Ação da regra. Quando a linha está suspensa, mostra a ação original marcada como suspensa."""
    return d.get("suspended_action") or d["action"]


def decision_sheet_html(sheet: dict) -> str:
    """Folha compacta: uma linha por decisão, com evidência em bloco recolhido."""
    suspended = sheet["quality_lock"]["suspended"]
    color = "#ffcb78" if suspended else "#77dfca"
    parts = [
        f'<section class="decision-sheet" id="folha-decisoes" style="border-color:{color}">',
        f'<h2>{escape(sheet["title"])}</h2>',
        '<div class="scroll"><table class="decisions"><tr><th>Decisão</th><th>Ação</th><th>Motivo</th><th>Estado</th></tr>',
    ]
    for d in sheet["decisions"]:
        st_color = "#ffcb78" if d["state"] == "suspensa" else "#77dfca"
        evidence = "".join(f"<li>{escape(e)}</li>" for e in d["evidence"])
        parts.append(
            "<tr>"
            f'<td><strong>{escape(d["topic"])}</strong></td>'
            f'<td>{escape(_shown_action(d))}'
            f'<details><summary>Evidência</summary><p>Motivo completo: {escape(d["reason"])}</p>'
            f'<p>Vela usada: {escape(d["candle"])}</p><ul>{evidence}</ul></details></td>'
            f'<td>{escape(d["reason"])}</td>'
            f'<td style="color:{st_color}">{escape(d["state"])}</td>'
            "</tr>"
        )
    parts.append("</table></div>")
    parts.append(
        '<details class="sheet-extra"><summary>Carteiras consideradas e contexto</summary><ul>'
        + "".join(f"<li>{escape(_portfolio_line(p))}</li>" for p in sheet["portfolios"])
        + "</ul><p>Entraram na conclusão: "
        + escape(", ".join(sheet["included"]) if sheet["included"] else "nenhuma")
        + ".</p>"
    )
    if sheet["absent"]:
        parts.append("<p>Ausentes: " + escape(", ".join(sheet["absent"])) + ".</p>")
    if sheet["stale"]:
        parts.append("<p>Desatualizadas: " + escape(", ".join(sheet["stale"])) + ".</p>")
    parts.append(f'<p>{escape(sheet["note"])}</p>')
    if sheet.get("live_context"):
        ctx = sheet["live_context"]
        parts.append(
            "<p>Contexto (não decide): " + escape(ctx["note"]) + " " + escape("; ".join(
                f"{s.split('/')[0]} {number(v['live_price'])} ({number(v['diff_pct'])}% contra o fechamento)"
                for s, v in ctx["prices"].items()
            )) + "</p>"
        )
    parts.append("</details></section>")
    return "".join(parts)


def panel_header_html(radar: dict) -> str:
    """Cabeçalho curto: vela usada, estado e motivos da suspensão em uma linha."""
    sheet = radar.get("decision_sheet")
    candle = escape(str(radar["candle"]))
    if sheet is None:
        state_txt = escape(str(radar.get("status", "")))
        color = "#77dfca"
        reasons = list(radar.get("errors") or [])
        expected = None
    else:
        suspended = sheet["quality_lock"]["suspended"]
        state_txt = escape(sheet["conclusion"])
        color = "#ffcb78" if suspended else "#77dfca"
        reasons = list(sheet["quality_lock"]["reasons"]) if suspended else []
        expected = sheet["expected_candle"]
    line = f"Vela usada: {candle} UTC"
    if expected:
        line += f" · esperada: {escape(str(expected))}"
    parts = [
        '<section class="panel-head" id="cabecalho">',
        '<p class="kicker">CRYPTO LAB / SPOT · SIMULAÇÃO LOCAL · consultivo, sem execução de ordens</p>',
        f'<h1 style="color:{color}">{state_txt}</h1>',
        f"<p>{line} · Radar: {escape(str(radar.get('status', '')))}</p>",
    ]
    if reasons:
        parts.append(
            '<p class="reasons"><strong>Motivos da suspensão:</strong> '
            + escape(" · ".join(reasons))
            + "</p>"
        )
    parts.append('<p><a href="latest_radar.json">Dados JSON</a></p></section>')
    return "".join(parts)


def _audit_label(p: dict) -> str:
    if not p.get("present"):
        return "ausente"
    return str(p.get("audit") or "sem auditoria")


def health_strip_html(radar: dict) -> str:
    sheet = radar.get("decision_sheet")
    if sheet is None:
        return ""
    used, expected = sheet["candle"], sheet["expected_candle"]
    candle_ok = used == expected
    items = [
        (
            "Vela",
            f"usada {escape(used)} · esperada {escape(expected)}",
            "ok" if candle_ok else "warn",
        )
    ]
    controls = [p for p in sheet["portfolios"] if p.get("role") == "controle"]
    delays = [p.get("delay_minutes") for p in controls if p.get("delay_minutes") is not None]
    if delays:
        worst = max(delays)
        delay_txt = f"maior atraso {number(worst, 0)} min · limite {DELAY_LIMIT_MINUTES:.0f} min"
        delay_state = "ok" if worst <= DELAY_LIMIT_MINUTES else "warn"
    else:
        delay_txt = f"sem registro de atraso · limite {DELAY_LIMIT_MINUTES:.0f} min"
        delay_state = "warn"
    items.append(("Atraso do ciclo", delay_txt, delay_state))
    audits = " · ".join(f"{escape(p['name'])}: {escape(_audit_label(p))}" for p in controls) or "sem carteiras de controle"
    audit_ok = bool(controls) and all(p.get("present") and p.get("audit") == "OK" for p in controls)
    items.append(("Auditoria", audits, "ok" if audit_ok else "warn"))
    cells = "".join(
        f'<div class="health-item {st}"><small>{escape(label)}</small><span>{value}</span></div>'
        for label, value, st in items
    )
    return f'<section class="health" id="saude"><h2>Saúde dos dados</h2><div class="health-row">{cells}</div></section>'


def _rule_target_text(p: dict) -> str:
    if not p.get("present"):
        return "ausente"
    if p.get("rule_target"):
        return _weights_text(p["rule_target"]["weights"])
    hist = p.get("historical_simulation")
    if hist and hist.get("target") is not None:
        asset = f" em {hist['asset'].split('/')[0]}" if hist.get("asset") else ""
        return f"{LABEL_HISTORY}: alvo {pct(hist['target'], 0)}{asset}"
    return "sem alvo registrado"


def _position_text(p: dict) -> str:
    if not p.get("present"):
        return "ausente"
    if p.get("ledger_position"):
        return p["ledger_position"]["state"]
    if p.get("ledger"):
        return p["ledger"]["state"]
    return "sem posição registrada"


def portfolios_table_html(radar: dict) -> str:
    sheet = radar.get("decision_sheet")
    if sheet is None:
        return ""
    rows = []
    for p in sheet["portfolios"]:
        status = p.get("status", "")
        if p.get("present") and p.get("audit"):
            status = f"{status} · auditoria {p['audit']}"
        days = str(p.get("prospective_days", 0)) if p.get("present") else "ausente"
        rows.append(
            "<tr>"
            f"<td>{escape(p['name'])}</td>"
            f"<td>{escape(_rule_target_text(p))}</td>"
            f"<td>{escape(_position_text(p))}</td>"
            f"<td>{escape(status)}</td>"
            f"<td>{escape(days)}</td>"
            "</tr>"
        )
    return (
        '<section class="portfolios" id="carteiras"><h2>Carteiras</h2>'
        f'<p>Alvo da regra e posição simulada no ledger são registros diferentes. Dias prospectivos contam só velas desde {escape(PROSPECTIVE_START)}.</p>'
        '<div class="scroll"><table><tr><th>Carteira</th><th>Alvo da regra</th><th>Posição simulada</th>'
        "<th>Estado</th><th>Dias prospectivos</th></tr>"
        + "".join(rows)
        + "</table></div></section>"
    )


def triggers_html(radar: dict) -> str:
    sheet = radar.get("decision_sheet")
    if sheet is None:
        return ""
    triggers = sheet.get("triggers") or []
    if not triggers:
        body = "<p>Gatilhos indisponíveis: componente de mercado ausente.</p>"
    else:
        body = "<ul class=\"triggers\">" + "".join(
            f"<li>{escape(t['trigger'])}: nível {number(t['level'])} USDT"
            + (f" · distância {number(t['distance_pct'])}%" if t.get("distance_pct") is not None else "")
            + "</li>"
            for t in triggers
        ) + "</ul>"
    return (
        '<section class="triggers-box" id="gatilhos"><h2>Gatilhos do próximo fechamento</h2>'
        "<p>Distância positiva indica quanto o fechamento precisa subir para atingir o nível. Observação, não ordem.</p>"
        + body
        + "</section>"
    )
