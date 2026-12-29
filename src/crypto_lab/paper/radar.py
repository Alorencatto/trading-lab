"""Contexto diário somente-leitura para as quatro carteiras locais."""

from __future__ import annotations

import json
from html import escape

import numpy as np
import pandas as pd

from crypto_lab.data import SYMBOLS
from crypto_lab.engine import FEE, SLIPPAGE
from crypto_lab.paper.audit import audit_all
from crypto_lab.paper.reversal import LEDGER, evaluate, read_paper
from crypto_lab.paper.runner import resolve_research_spec
from crypto_lab.research.reversal import V2
from crypto_lab.research.reversal_v3 import snapshot as reversal_v3_snapshot
from crypto_lab.research.reversal_v4 import snapshot as reversal_v4_snapshot
from crypto_lab.research.reversal_v5 import snapshot as reversal_v5_snapshot
from crypto_lab.research.signals import _sma_regime_with_hysteresis, generate_targets

PRIMARY = {
    "keltner_50_20_b25_btc_sma200": "Keltner",
    "dual_momentum_30_top2_asset_sma200_atr3": "Dual momentum",
    "ema_10_50_btc_sma200": "EMA 10/50",
    "risk_mom_20_20_top2_btc150_buf2_invvol": "Momentum ajustado ao risco",
}
BTC = "BTC/USDT"


def net_return(entry, exit_price, multiplier=1):
    cost = multiplier * (FEE + SLIPPAGE)
    return 100 * (exit_price * (1 - cost) / (entry * (1 + cost)) - 1)


def stats(values):
    # Células sem evento (NaN) não são observações. No pandas 3, DataFrame.stack()
    # mantém os NaN, e contá-los inflava n e tornava a mediana NaN.
    values = np.asarray(values, dtype=float).ravel()
    values = values[np.isfinite(values)]
    if not len(values):
        return {
            "n": 0,
            "positive_pct": None,
            "median_pct": None,
            "label": "amostra insuficiente",
        }
    return {
        "n": int(len(values)),
        "positive_pct": float(100 * (values > 0).mean()),
        "median_pct": float(np.median(values)),
    }


def cash_study(exposure, opens):
    # Primeira transição para caixa. Descarta janelas sobrepostas e incompletas.
    cash = exposure.max(axis=1).le(1e-9)
    starts = cash & ~cash.shift(1, fill_value=True)
    dates = []
    for i in np.flatnonzero(starts):
        if i >= 200 and i + 8 < len(opens) and (not dates or i - dates[-1] >= 7):
            dates.append(int(i))

    def sample(indices, cost=1):
        return stats(
            [net_return(opens.iloc[i + 1], opens.iloc[i + 8], cost) for i in indices]
        )

    return {
        "events": sample(dates),
        "since_2025": sample([i for i in dates if opens.index[i].year >= 2025]),
        "cash_days": int(cash.iloc[::-1].cumprod().sum()),
        "double_cost": sample(dates, 2),
        "benchmark": sample(range(200, len(opens) - 8, 7)),
        "dates": [str(opens.index[i].date()) for i in dates],
    }


def market(core):
    closes = pd.DataFrame({s: d.close for s, d in core.items()})
    btc = closes[BTC]
    sma = closes.rolling(200).mean()
    mid = closes.rolling(50).mean()
    vol = btc.pct_change().rolling(20).std()
    high = pd.DataFrame({s: d.high for s, d in core.items()})
    opens = pd.DataFrame({s: d.open for s, d in core.items()})
    events = closes > high.rolling(20).max().shift(1)
    # Saída no fechamento t+5. Só entram observações já maturadas.
    gains = net_return(opens.shift(-1), closes.shift(-5)).where(events).iloc[:-5]

    def window(frame):
        return stats(frame.stack().to_numpy())

    assets = []
    for s in core:
        d = core[s]
        # C > (soma dos 199 fechamentos anteriores + C) / 200
        threshold = d.close.tail(199).mean()
        assets.append(
            {
                "symbol": s,
                "close": float(d.close.iloc[-1]),
                "sma_next": float(threshold),
                "gap_pct": float(100 * (threshold / d.close.iloc[-1] - 1)),
                "high20": float(d.high.tail(20).max()),
                "volume_ratio": float(d.volume.iloc[-1] / d.volume.iloc[-21:-1].mean()),
            }
        )
    chart = (
        pd.DataFrame({"BTC": btc, "SMA50": mid[BTC], "SMA200": sma[BTC]})
        .dropna()
        .tail(90)
    )
    risk_on = bool(_sma_regime_with_hysteresis(btc, 150, 0.02).iloc[-1])
    factor = 0.98 if risk_on else 1.02
    return {
        "chart": chart.to_dict("list"),
        "chart_start": str(chart.index[0].date()),
        "risk_on": risk_on,
        "above200": int((closes > sma).iloc[-1].sum()),
        "above50": int((closes > mid).iloc[-1].sum()),
        "positive20": int((closes.pct_change(20).iloc[-1] > 0).sum()),
        "slope_pct": float(sma[BTC].pct_change(20).iloc[-1] * 100),
        "vol_percentile": float(vol.tail(365).rank(pct=True).iloc[-1] * 100),
        "vol_samples": int(vol.tail(365).count()),
        "risk_next": float(factor * btc.tail(149).sum() / (150 - factor)),
        "recent": window(gains.tail(20)),
        "previous": window(gains.iloc[-40:-20]),
        "assets": assets,
        "breadth_series": (closes > mid).sum(axis=1).tail(30).tolist(),
    }


def build_radar(data, candle, views, reports, capital, now=None):
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    errors = []
    result = {
        "candle": str(candle.date()),
        "generated": now.isoformat(),
        "capital": capital,
        "status": "Revisão necessária",
        "errors": errors,
        "models": [],
    }
    if candle != now.normalize() - pd.Timedelta(days=1):
        errors.append("Vela diferente da última diária fechada em UTC.")
    core = {s: data[s].loc[:candle] for s in SYMBOLS if s in data}
    if len(core) != len(SYMBOLS):
        errors.append("Universo principal incompleto.")
        return result
    start = max(d.index.min() for d in core.values())
    index = pd.date_range(start, candle, freq="D")
    for s, d in core.items():
        d = d.loc[start:]
        if (
            len(index) < 220
            or not d.index.equals(index)
            or not np.isfinite(d[["open", "high", "low", "close", "volume"]])
            .all()
            .all()
            or (d[["open", "high", "low", "close"]] <= 0).any().any()
            or (d.volume < 0).any()
            or d.volume.iloc[-21:-1].mean() <= 0
            or (d.high < d[["open", "low", "close"]].max(axis=1)).any()
            or (d.low > d[["open", "close"]].min(axis=1)).any()
        ):
            errors.append(f"{s} com histórico insuficiente ou velas inválidas.")
            return result
        core[s] = d
    result["market"] = market(core)
    if candle == now.normalize() - pd.Timedelta(days=1):
        result["reversal"] = evaluate(core, capital)
        result["reversal_v2"] = evaluate(core, capital, V2)
        result["reversal_v3"] = reversal_v3_snapshot(core)
        result["reversal_v4"] = reversal_v4_snapshot(core)
        result["reversal_v5"] = reversal_v5_snapshot(core, capital)
    exposures = {}
    for slug, name in PRIMARY.items():
        key = "research:" + slug
        matches = [v for v in views if v.strategy_id == key and v.mode == "local"]
        audits = [r for r in reports if r.strategy == key and r.mode == "local"]
        if len(matches) != 1 or len(audits) != 1:
            errors.append(f"{name} sem carteira e auditoria únicas.")
            continue
        view, audit = matches[0], audits[0]
        if (
            audit.audit_status not in ("OK", "WARN")
            or view.kill_switch
            or audit.kill_switch
            or str(audit.last_candle_utc)[:10] != result["candle"]
            or str(view.last_processed_candle)[:10] != result["candle"]
            or set(view.universe_symbols) != set(SYMBOLS)
        ):
            errors.append(
                f"{name} com divergência de universo, ciclo pendente, bloqueio ou falha."
            )
        targets = generate_targets(resolve_research_spec(slug), core)
        exposures[slug] = targets.sum(axis=1)
        if any(
            abs(targets[s].iloc[-1] - view.new_targets.get(s, 0)) > 1e-8
            for s in SYMBOLS
        ):
            errors.append(f"{name} diverge da reprodução histórica.")
        delta = targets.diff().iloc[-1]
        changes = {s: float(x) for s, x in delta.items() if abs(x) > 1e-9}
        result["models"].append(
            {
                "name": name,
                "targets": view.new_targets,
                "changes": changes,
                "exposure": float(exposures[slug].iloc[-1]),
                "audit": audit.audit_status,
                "delay": audit.last_delay_minutes,
                "issues": [i.message for i in audit.issues],
                "cycles": audit.processed_count,
            }
        )
    if len(exposures) == len(PRIMARY):
        result["study"] = cash_study(pd.DataFrame(exposures), core[BTC].open)
        result["start"] = str(start.date())
        if not errors:
            active = sum(m["exposure"] > 1e-9 for m in result["models"])
            result["status"] = (
                f"{active}/4 com exposição-alvo" if active else "4/4 em caixa · alvo"
            )
    return result


def number(x, digits=2):
    return f"{x:,.{digits}f}".translate(str.maketrans(".,", ",."))


def sample_text(sample):
    if not sample["n"]:
        return "Sem eventos concluídos (amostra insuficiente)"
    return (
        f"{sample['n']} casos · {number(sample['positive_pct'], 1)}% positivos"
        f" · mediana {number(sample['median_pct'])}%"
    )


def model_row(m):
    weights = (
        " · ".join(
            f"{s.split('/')[0]} {number(w * 100, 1)}%"
            for s, w in m["targets"].items()
            if w > 1e-9
        )
        or "100% USDT"
    )
    delta = " · ".join(
        f"{s.split('/')[0]} {x * 100:+.2f} pp" for s, x in m["changes"].items()
    )
    delay = "—" if m["delay"] is None else number(m["delay"], 0) + " min"
    return [
        m["name"],
        weights,
        delta or "Sem mudança",
        str(m["cycles"]),
        m["audit"],
        delay,
    ]


def reversal_section(s):
    paper = s.get("paper")
    if paper:
        state = "em BTC e USDT" if paper["qty"] else "em caixa"
        note = (
            f"Carteira experimental {state} em {paper['candle']} · "
            f"{number(paper['equity'])} USDT de 15,00 iniciais."
        )
        if paper["candle"] != s["candle"]:
            note += " Ciclo pendente."
        elif paper["side"] == "WAIT_NEW_ENTRY":
            note += " Aguarda nova entrada, sem reproduzir compras passadas."
        elif paper["side"] == "SKIP_MIN":
            note += " Operação simulada abaixo do mínimo de 5 USDT."
    else:
        note = "Sem ciclo experimental registrado para esta carteira."
    notes = [
        note,
        (
            f"Simulação histórica · {s['action']} · alvo BTC {number(100 * s['target'], 0)}% · "
            f"último sinal de entrada em {s['last_entry'] or 'nenhuma data disponível'}."
        ),
        "Modelo experimental fora do consenso. Não usar como orientação de compra ou venda.",
        (
            f"BTC fechou em {number(s['close'])} USDT · EMA10 em {number(s['ema'])} · "
            f"{s['breadth']}/4 acima da EMA10."
        ),
    ]
    if s.get("entry_context"):
        e = s["entry_context"]
        notes.append(
            f"Na última entrada, BTC fechou a {number(e['close'])} acima da máxima de cinco dias "
            f"({number(e['high5'])}). Queda prévia de {number(-100 * e['drawdown'])}%, volume "
            f"de {number(e['volume_ratio'])}× a mediana e {e['breadth']}/4 acima da EMA10."
        )
    if s["target"]:
        notes.append(
            f"Saída simulada se o fechamento perder a EMA10, atingir o stop móvel "
            f"(hoje {number(s['stop'])} USDT) ou completar 15 dias. A avaliação é diária."
        )
    else:
        notes.append(
            f"Próxima entrada exige queda recente de pelo menos 15% (observada {number(100 * s['next_drawdown'])}%), "
            f"fechamento acima de {number(s['next_resistance'])} USDT e da EMA10, "
            f"volume positivo de pelo menos {number(s['next_volume'])} BTC e 3/4 acima da EMA10."
        )
    notes.append(
        "Retornos históricos após custos. Caixa rende 0%. BTC representa compra e manutenção com 50% ou 100% do capital. "
        "Operações abertas são marcadas a mercado. Amostra exploratória."
    )
    rows = [
        [
            p["start"] + " a " + p["end"],
            str(p["closed"]) + (" + 1 aberta" if p["open"] else ""),
            *[
                number(p[k]) + "%"
                for k in (
                    "return_pct",
                    "double_pct",
                    "drawdown_pct",
                    "half_btc_pct",
                    "btc_pct",
                )
            ],
        ]
        for p in s["periods"]
    ]
    return (
        "Reversão antecipada v1 · BTC",
        notes,
        [
            "Período",
            "Encerradas",
            "Retorno",
            "Custos 2×",
            "Queda máxima",
            "50% BTC",
            "100% BTC",
        ],
        rows,
    )


def v5_sections(v):
    def pct(x):
        return "—" if x is None else number(x * 100) + "%"

    m = v["metrics"]
    p = v["portfolio_risk"]
    notes = [
        f"{v['action']} · {v['asset'] or 'USDT'} · exposição projetada {pct(v['weight'])}. {v['reason']}",
        f"Amplitude {v['breadth']}/3 · meta anual de volatilidade {pct(v['budget'])}. Uma única posição, até 50% na entrada.",
        f"Simulação desde {v['start']} · {number(m['final'])} USDT · retorno {number(m['return_pct'])}% · queda máxima {number(m['dd_pct'])}%.",
        f"Resultado bruto {number(m['gross'], 3)} USDT, taxas {number(m['fees'], 3)}, slippage {number(m['slippage'], 3)} e líquido {number(m['net'], 3)}.",
        "Limites abaixo para o capital de referência, mesmo sem sinal. O Z-Score acima de −0,5 reduz o tamanho em 20%. Zero indica lote inviável.",
        "Pesquisa local fora do consenso. O alvo usa a carteira histórica simulada e preços de fechamento. A execução teórica reavalia o lote na abertura.",
    ]
    yield (
        "Reversão V5 · V3 e V4 20d",
        notes,
        [
            "Ativo",
            "Z 20d",
            "Vol. anual",
            "VaR 95%",
            "VaR 99%",
            "ES 95%",
            "ES 99%",
            "Limite USDT",
        ],
        [
            [
                x["symbol"],
                number(x["z"]) if x["z"] is not None else "—",
                pct(x["vol"]),
                pct(x["var95"]),
                pct(x["var99"]),
                pct(x["es95"]),
                pct(x["es99"]),
                number(x["amount"]),
            ]
            for x in v["risk"]
        ],
    )
    notes = [
        f"Perda diária projetada na carteira · VaR 95% de {pct(p['var95'])}, VaR 99% de {pct(p['var99'])}, ES 95% de {pct(p['es95'])} e ES 99% de {pct(p['es99'])}.",
        "VaR é o quantil da perda diária e ES é a média das piores perdas. Janela de até 180 dias. Choques instantâneos em USDT, sem execução de stop.",
    ]
    mc = v["mc"]
    if mc:
        notes.append(
            f"Monte Carlo · {mc['paths']} trajetórias de 365 dias, blocos de {mc['block']} dias. Retornos P5, mediana e P95 de {number(mc['p05_pct'])}%, {number(mc['median_pct'])}% e {number(mc['p95_pct'])}%. {number(mc['loss_pct'], 1)}% terminaram em perda. Reamostragem histórica, sem garantia futura."
        )
    yield (
        "V5 · risco e cenários",
        notes,
        ["Choque", "Posição atual", "Após sinal", "Referência 50% BTC"],
        [
            [
                k,
                number(v["current_shocks"][k]),
                number(v["planned_shocks"][k]),
                number(v["benchmark_shocks"][k]),
            ]
            for k in v["current_shocks"]
        ],
    )


def sections(r):
    if "btc_risk" in r:
        risk = r["btc_risk"]
        yield "Síntese de risco BTC/USD", risk["summary"], [], []
        yield "Fatos observados e fontes", [], ["Modelo", "Observação"], risk["facts"]
        yield "Interpretação e confiança", risk["interpretation"], [], []
        yield "Condições para revisar a leitura", risk["watch"], [], []
    yield (
        "Carteiras principais",
        [
            "Variação do alvo desde ontem em pontos percentuais. Os ciclos são simulados.",
            "Três modelos usam filtros do BTC. A concordância entre eles não equivale a votos independentes.",
            *r["errors"],
        ],
        ["Modelo", "Alvo", "Variação", "Ciclos", "Auditoria", "Atraso"],
        [model_row(m) for m in r["models"]],
    )
    if "market" not in r:
        return
    a = r["market"]
    if "reversal_v5" in r:
        yield from v5_sections(r["reversal_v5"])
    if "reversal_v4" in r:
        v4 = r["reversal_v4"]
        asset = v4["asset"] or "USDT"
        stop = f" Stop móvel em {number(v4['stop'])} USDT." if v4["target"] else ""
        yield (
            "Reversão v4 · BTC, ETH e BNB",
            [
                f"{v4['action']} · {asset} · exposição simulada de {number(100 * v4['target'], 0)}%.{stop}",
                f"{v4['breadth']}/3 acima da SMA100. Exige ao menos dois. Última entrada histórica em {v4['last_entry'] or 'data indisponível'}.",
                "Candidatos acima da SMA100 com RSI2 abaixo de 15, entre os dois maiores retornos em 30 dias e volume de 0,5× a 1,5× a mediana dos 20 dias anteriores.",
                "Escolhe o mais forte entre os elegíveis e mantém no máximo um ativo. Mesmas saídas da V3. Modelo experimental fora do consenso e sem ordens.",
            ],
            ["Ativo", "Acima da SMA100", "RSI2", "Retorno 30d", "Volume", "Elegível"],
            [
                [
                    x["symbol"],
                    "Sim" if x["above"] else "Não",
                    number(x["rsi"]) if x["rsi"] is not None else "—",
                    number(100 * x["strength"]) + "%"
                    if x["strength"] is not None
                    else "—",
                    number(x["volume"]) + "×" if x["volume"] is not None else "—",
                    "Sim" if x["eligible"] else "Não",
                ]
                for x in v4["assets"]
            ],
        )
    if "reversal_v3" in r:
        v = r["reversal_v3"]
        rsi = number(v["rsi2"]) if v["rsi2"] is not None else "indisponível"
        stop = f" Stop atual em {number(v['stop'])} USDT." if v["target"] else ""
        yield (
            "Reversão v3 · correção em tendência de alta",
            [
                f"{v['action']} · alvo simulado de {number(v['target'] * 100, 0)}% em BTC. Última entrada histórica em {v['last_entry'] or 'data indisponível'}.",
                f"Entrada exige BTC acima da SMA100 e RSI de dois dias abaixo de 15. Fechamento de {number(v['close'])} USDT, SMA100 de {number(v['sma100'])} USDT e RSI de {rsi}.",
                f"Saída ao fechar acima da SMA5 ({number(v['sma5'])} USDT), atingir o stop móvel de 2,5 ATR no fechamento ou completar cinco dias.{stop}",
                "Estudo selecionado entre 20 combinações com dados de 2025–2026. Fora do consenso e sem ordens. Acompanhar em dados novos.",
            ],
            [],
            [],
        )
    if "reversal" in r:
        yield reversal_section(r["reversal"])
    if "reversal_v2" in r:
        v2 = r["reversal_v2"]
        v1 = r["reversal"]
        yield (
            "Reversão v2 · comparação histórica",
            [
                f"{v2['action']} · alvo simulado {number(v2['target'] * 100, 0)}% em BTC. Sem carteira própria e fora do consenso.",
                f"Maior queda observada nos dez dias anteriores contra o pico móvel de 60 dias · {number(-100 * v2['drawdown'])}%. A faixa de entrada é de 15% a 30%.",
                "A v2 também sai se o fechamento voltar ao nível rompido ou abaixo dele, ou se não superar o fechamento do sinal após três dias.",
                "Resultados exploratórios após custos. O período desde 2025 já havia sido examinado para a v1.",
            ],
            [
                "Período",
                "Retorno v1",
                "Retorno v2",
                "Queda máxima v2",
                "Custos 2× v2",
                "Fechadas v2",
            ],
            [
                [
                    p["start"] + " a " + p["end"],
                    number(base["return_pct"]) + "%",
                    number(p["return_pct"]) + "%",
                    number(p["drawdown_pct"]) + "%",
                    number(p["double_pct"]) + "%",
                    str(p["closed"]),
                ]
                for base, p in zip(v1["periods"], v2["periods"])
            ],
        )
    risk_rule = "desliga abaixo de" if a["risk_on"] else "reativa acima de"
    band = "−2%" if a["risk_on"] else "+2%"
    yield (
        "Próximo fechamento diário",
        [
            (
                f"SMA200 do BTC em 20 dias {number(a['slope_pct'])}%. Volatilidade de 20 dias no percentil "
                f"{number(a['vol_percentile'], 0)} das últimas {a['vol_samples']} observações."
            ),
            (
                f"Keltner e EMA exigem BTC acima da SMA200. Dual momentum aplica o filtro por ativo. "
                f"O filtro de risco do BTC {risk_rule} "
                f"{number(a['risk_next'])} USDT (SMA150 {band})."
            ),
            (
                "Limiares aproximados para a próxima vela, recalculados com a média móvel. "
                "Passar no filtro não garante entrada. Volume relativo aos 20 dias anteriores."
            ),
        ],
        [
            "Ativo",
            "Fechamento",
            "Máxima 20d",
            "Limiar SMA200",
            "Até o limiar",
            "Volume",
        ],
        [
            [
                x["symbol"],
                number(x["close"]),
                number(x["high20"]),
                number(x["sma_next"]),
                number(x["gap_pct"]) + "%",
                number(x["volume_ratio"]) + "×",
            ]
            for x in a["assets"]
        ],
    )
    yield (
        "Rompimentos sustentados",
        [
            (
                "Fechamento acima da máxima dos 20 dias anteriores. Entrada na abertura seguinte e saída "
                "no quinto fechamento após o sinal, com custos. Eventos do mesmo dia podem estar correlacionados."
            ),
            "Últimos 20 dias com desfecho conhecido · " + sample_text(a["recent"]),
            "20 dias anteriores · " + sample_text(a["previous"]),
        ],
        [],
        [],
    )
    if "study" in r:
        study = r["study"]
        yield (
            "Quanto custou ficar em caixa?",
            [
                (
                    f"Histórico desde {r['start']}. Retorno hipotético de comprar BTC na abertura após a transição "
                    "dos quatro modelos para caixa e vender sete dias depois, contra USDT sem rendimento."
                ),
                "Após a transição · " + sample_text(study["events"]),
                "Transições desde 2025 · " + sample_text(study["since_2025"]),
                "Com custos dobrados na série completa · "
                + sample_text(study["double_cost"]),
                "Sem filtro, a cada sete dias · " + sample_text(study["benchmark"]),
                (
                    "Janelas completas sem sobreposição dentro de cada série. Custo de 0,15% por ponta. "
                    "Inclui o período de seleção dos modelos. Estudo descritivo, sem validação prospectiva. "
                    "Dias consecutivos em caixa não contam como novas transições."
                ),
            ],
            [],
            [],
        )


def radar_markdown(r):
    from crypto_lab.paper.decisions import (
        _position_text,
        _rule_target_text,
        decision_sheet_markdown,
    )

    lines = []
    if "decision_sheet" in r:
        lines.append(decision_sheet_markdown(r["decision_sheet"]).rstrip("\n"))
        lines.append("")
    lines += [
        "## Radar local · " + r["status"],
        "Se houver pendências, suspenda a conclusão operacional. Diferencie alvo de ordem e de posição real.",
    ]
    if "market" in r:
        a = r["market"]
        lines.append(
            f"Entre os quatro pares principais, {a['above200']}/4 acima da SMA200, "
            f"{a['above50']}/4 acima da SMA50 e {a['positive20']}/4 positivos em 20 dias."
        )
    sheet = r.get("decision_sheet")
    if sheet:
        lines.append("")
        lines.append("### Resumo das carteiras")
        lines.append("")
        lines.append("| Carteira | Alvo da regra | Posição simulada | Estado | Dias prospectivos |")
        lines.append("| --- | --- | --- | --- | --- |")
        for p in sheet["portfolios"]:
            status = p.get("status", "")
            if p.get("present") and p.get("audit"):
                status = f"{status} · auditoria {p['audit']}"
            days = str(p.get("prospective_days", 0)) if p.get("present") else "ausente"
            lines.append(
                f"| {p['name']} | {_rule_target_text(p)} | {_position_text(p)} | {status} | {days} |"
            )
        if sheet.get("triggers"):
            lines.append("")
            lines.append("### Gatilhos do próximo fechamento")
            lines.append("")
            for t in sheet["triggers"]:
                dist = (
                    f", distância {number(t['distance_pct'])}%"
                    if t.get("distance_pct") is not None
                    else ""
                )
                lines.append(f"- {t['trigger']}: nível {number(t['level'])} USDT{dist}")
        lines.append("")
        lines.append("Detalhes do radar abaixo.")
    for title, notes, headers, rows in sections(r):
        lines.extend(["", "### " + title, ""] + ["- " + n for n in notes])
        if headers:
            lines.extend(["", " | ".join(headers), " | ".join(["---"] * len(headers))])
            lines.extend(" | ".join(row) for row in rows)
    lines.extend(
        ["", "### Alertas das carteiras", ""]
        if any(m["issues"] for m in r["models"])
        else []
    )
    lines.extend(
        f"- {m['name']} · {issue}" for m in r["models"] for issue in m["issues"]
    )
    return "\n".join(lines) + "\n\n"


def trend_chart(a):
    series = a["chart"]
    low = min(map(min, series.values()))
    high = max(map(max, series.values()))
    lines = []
    labels = []
    for (name, values), color in zip(series.items(), ["#78e3cb", "#ffcb78", "#a7adff"]):
        points = " ".join(
            f"{i * 780 / (len(values) - 1):.1f},{12 + 130 * (high - x) / (high - low or 1):.1f}"
            for i, x in enumerate(values)
        )
        lines.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{points}"/>'
        )
        labels.append(
            f'<span style="color:{color}">{name} &nbsp; {number(values[-1])}</span>'
        )
    return (
        f"<section><header><strong>BTC / USDT · desde {a['chart_start']}</strong>"
        + "".join(labels)
        + '</header><svg viewBox="0 0 875 160" role="img" '
        'aria-label="Tendência diária do BTC e médias móveis" style="display:block;width:100%">'
        + "".join(lines)
        + f'<g fill="#bed0e0"><text x="790" y="18">{number(high, 0)}</text>'
        f'<text x="790" y="148">{number(low, 0)}</text></g></svg></section>'
    )


def _legacy_parts(r):
    """Conteúdo completo do radar anterior, preservado para as seções recolhidas."""
    body = []
    if "market" in r:
        a = r["market"]
        for label, key in [
            ("Acima da SMA200", "above200"),
            ("Acima da SMA50", "above50"),
            ("Alta em 20 dias", "positive20"),
        ]:
            body.append(
                f'<div class="metric">{label}<b>{a[key]}/4</b><meter max="4" value="{a[key]}"></meter></div>'
            )
    parts = []
    if body:
        parts.append("<aside>" + "".join(body) + "</aside>")
    chart = trend_chart(r["market"]) if "market" in r else ""
    if chart and "btc_risk" not in r:
        parts.append(chart)
    for title, notes, headers, rows in sections(r):
        if title == "Carteiras principais" and "btc_risk" in r and chart:
            parts.append(chart)
        section_class = ' class="risk-facts"' if title == "Fatos observados e fontes" else ""
        parts.append(f"<section{section_class}><h2>{escape(title)}</h2>")
        parts.extend(f"<p>{escape(note)}</p>" for note in notes)
        if headers:
            parts.append('<div class="scroll"><table>')
            for row in [headers] + rows:
                tag = "th" if row is headers else "td"
                parts.append(
                    "<tr>"
                    + "".join(f"<{tag}>{escape(v)}</{tag}>" for v in row)
                    + "</tr>"
                )
            parts.append("</table></div>")
        if title == "Carteiras principais":
            issues = [
                escape(m["name"] + " · " + i) for m in r["models"] for i in m["issues"]
            ]
            if issues:
                parts.append(
                    f"<details><summary>{len(issues)} alertas de auditoria</summary>"
                    + "".join(f"<p>{i}</p>" for i in issues)
                    + "</details>"
                )
        if title == "Síntese de risco BTC/USD":
            parts.extend(
                f'<p><a href="{escape(link)}">{escape(label)}</a></p>'
                for label, link in r["btc_risk"]["reports"]
            )
        parts.append("</section>")
    return parts


def render_html(r):
    from crypto_lab.paper.decisions import (
        decision_sheet_html,
        health_strip_html,
        panel_header_html,
        portfolios_table_html,
        triggers_html,
    )

    parts = [panel_header_html(r)]
    if "decision_sheet" in r:
        parts.append(decision_sheet_html(r["decision_sheet"]))
        parts.append(health_strip_html(r))
        parts.append(portfolios_table_html(r))
        parts.append(triggers_html(r))
    legacy = _legacy_parts(r)
    if legacy:
        parts.append(
            '<details class="legacy" id="detalhes"><summary>Detalhes completos do radar '
            "(modelos, gráficos, estudos e alertas)</summary>"
            + "".join(legacy)
            + "</details>"
        )
    streak = r.get("study", {}).get("cash_days", 0)
    caption = (
        f" · {streak} dias consecutivos com alvo em caixa na simulação histórica"
        if streak and not r["errors"]
        else ""
    )
    return f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Radar cripto · Spot</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;max-width:1100px;padding:4vw 3vw;background:#0a141d;color:#eff6fa;font:15px/1.5 system-ui}}
header,aside{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}}header,small,a{{color:#77dfca}}
h1{{font-size:clamp(26px,4vw,40px);margin:8px 0;letter-spacing:-.03em}}h2{{font-size:20px;margin:0 0 12px}}
section,.metric{{background:#12212e;border:1px solid #253746;border-radius:15px;padding:20px;margin-top:16px}}
.metric{{flex:1;min-width:130px;color:#bed0e0}}b{{display:block;font-size:28px;color:white}}meter{{width:100%}}
p{{margin:7px 0;color:#bfd0db}}.scroll{{overflow:auto}}table{{width:100%;border-collapse:collapse;white-space:nowrap;margin-top:12px}}
td,th{{text-align:right;padding:10px 8px;border-top:1px solid #30414f;font-variant-numeric:tabular-nums}}
th{{color:#9eb8ca;font-size:13px}}td:first-child,th:first-child{{text-align:left}}summary,#stale{{color:#ffcb78;cursor:pointer;margin-top:12px}}
.risk-facts table{{white-space:normal}}.risk-facts td,.risk-facts th{{text-align:left;vertical-align:top}}.risk-facts td:first-child{{min-width:130px}}
.decision-sheet table,.portfolios table{{white-space:normal}}.decision-sheet td,.decision-sheet th,.portfolios td,.portfolios th{{text-align:left;vertical-align:top}}
.decision-sheet li{{color:#bfd0db}}.decision-sheet details summary{{font-size:13px;margin-top:4px}}
.panel-head .kicker{{color:#77dfca;font-weight:600;margin:0}}.panel-head .reasons{{color:#ffcb78}}
.health-row{{display:flex;gap:12px;flex-wrap:wrap}}.health-item{{flex:1;min-width:200px;border-left:4px solid #77dfca;padding:6px 12px;background:#0e1b26;border-radius:8px}}
.health-item.warn{{border-left-color:#ffcb78}}.health-item small{{display:block;color:#9eb8ca}}.health-item span{{color:#eff6fa}}
ul.triggers{{margin:8px 0 0;padding-left:20px;color:#bfd0db}}
details.legacy{{margin-top:20px;border:1px dashed #30414f;border-radius:15px;padding:12px 20px}}details.legacy>summary{{font-size:17px;margin-top:0}}
</style><div id="stale"></div><script>if(new Date().toISOString().slice(0,10)!==new Date(Date.parse('{r["candle"]}T00:00:00Z')+86400000).toISOString().slice(0,10))
document.getElementById('stale').textContent='Vela desatualizada. Gere o radar novamente antes de interpretar os alvos.'</script>
{''.join(parts)}<footer><small>Referência de {number(r["capital"])} USDT{caption} · Sem execução de ordens</small></footer></html>"""


def json_safe(value):
    """Cópia do radar sem NaN nem infinito: valores não finitos viram null, nunca 0."""
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, np.ndarray):
        return [json_safe(v) for v in value.tolist()]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def publish_radar(out_dir, data, candle, views, state_dir, prices, capital):
    reports = audit_all(
        state_dir=state_dir, mode="local", data_by_tf={"1d": data}, live_prices=prices
    )
    radar = build_radar(data, candle, views, reports, capital)
    if "reversal" in radar:
        radar["reversal"]["paper"] = read_paper(state_dir / LEDGER)
    from crypto_lab.paper.decisions import attach_decision_sheet

    attach_decision_sheet(radar, state_dir, data=data, prices=prices)
    payload = json.dumps(json_safe(radar), ensure_ascii=False, indent=2, allow_nan=False)
    (out_dir / "latest_radar.json").write_text(payload, encoding="utf-8")
    (out_dir / "latest_radar.html").write_text(render_html(radar), encoding="utf-8")
    return radar
