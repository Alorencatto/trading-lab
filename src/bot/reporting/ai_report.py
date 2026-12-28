"""Um mesmo objeto alimenta o documento e o JSON de auditoria."""
import json


def fmt(x):
    return "—" if x is None else f"{x:.3f}"


def breakdown(values):
    return ", ".join(f"{k} {fmt(v)}%" for k, v in values.items()) or "sem observações"


def markdown(report):
    d, rows = report["decision"], report["strategies"]
    lines = [f"# {d['verdict']} · Pesquisa de bStocks no Binance Spot", ""]
    if d["candidate"]:
        best = rows[0]
        m = best["oos"]
        lines += [f"**Candidata líder** — {best['name']} ({best['timeframe']}) · {', '.join(best['symbols'])}",
                  "", f"Retorno líquido OOS {fmt(m['return_pct'])}%, drawdown {fmt(m['drawdown_pct'])}%, "
                  f"{m['trades']} operações fechadas e score {fmt(best['score'])}.", "",
                  best["params"], ""]
    else:
        lines += ["Nenhuma candidata com evidência suficiente.", ""]
    lines += ["**Decisão** — " + (", ".join(d["reasons"]) or "critérios de simulação atendidos") + ".",
              "", "Para avançar a paper, exigir " + d["gates"],
              "Live permanece bloqueado. Exigir aprovação humana independente após pelo menos "
              "30 dias e 30 operações paper reconciliadas, resultado líquido positivo e DD ≤10%.",
              "", "## Coleta e Data Gaps", "",
              f"{report['timestamp']} · últimos {report['days']} dias UTC completos · "
              f"capital por teste {report['capital_usdt']:g} USDT. REST Spot v3, relógio do servidor, "
              "exchangeInfo, ticker/bookTicker, klines e account/commission.", "",
              "| Token | Status | 15m | 1d | Mín / passo / máx | Mín USDT | Spread bps | Taker padrão bps | Lacunas |",
              "|---|---|---|---|---|---|---|---|---|"]
    for s, info in report["audit"].items():
        def coverage(tf):
            v = info.get(tf)
            return f"{v['bars']}/{v['expected']} ({v['zero_volume']} sem volume)" if v else "—"
        lots = " / ".join(str(info.get(k, "—")) for k in ("min_qty", "step", "max_qty"))
        lines.append(f"| {s} | {info.get('status', '—')} | {coverage('15m')} | {coverage('1d')} | "
                     f"{lots} | {info.get('min_notional', '—')} | {fmt(info.get('spread_bps'))} | "
                     f"{fmt(info.get('standard_taker_bps'))} | {', '.join(info['gaps']) or '—'} |")
    lines += ["", "## Matriz comparativa", "",
              "IS mostra o treino expansivo disponível antes de cada janela. OOS compõe testes consecutivos "
              "sem sobreposição, cada um iniciado com o capital informado. Seleção por Sharpe IS com pelo menos três trades, "
              "senão usa o primeiro conjunto. Sharpe e Sortino anualizados em 365 dias, referência zero. "
              "Custos somados como percentual do capital inicial. Traço indica dado indefinido.", "",
              "| Estratégia | Série | Ret. % | DD % | Sharpe | Sortino | Acerto % | PF | Horas | Trades | Custo % | 2× % | Gap % | Score |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        for key, label in (("is_metrics", "IS"), ("oos", "OOS")):
            m = r[key]
            values = [m[k] for k in ("return_pct", "drawdown_pct", "sharpe", "sortino",
                                      "win_pct", "profit_factor", "hours", "trades", "cost_pct")]
            values += ([r["double"]["return_pct"], r["gap"]["return_pct"], r["score"]]
                       if key == "oos" else [None] * 3)
            lines.append(f"| {r['name']} · {r['timeframe']} | {label} | " + " | ".join(map(fmt, values)) + " |")
    lines += ["", "Score = " + d["formula"] + " Candidatas aprovadas têm prioridade.",
              "", "## Regimes, hipóteses e risco de cauda", "",
              "Cada retorno de conta OOS é atribuído ao regime conhecido antes do intervalo. Regime vem "
              "da média do momentum de 20 dias dos tokens no fechamento anterior. Alta supera +5%, baixa "
              "fica abaixo de −5%, e o restante é lateral. Grupos sem observações são omitidos. "
              "Retornos compostos por grupo não somam o retorno total."]
    for r in rows:
        lines += ["", "### " + r["name"], "", r["hypothesis"], "",
                  "Regimes OOS — " + breakdown(r["regimes"]) + ".",
                  "Sessões OOS — " + (breakdown(r.get("sessions", {})) if r["timeframe"] == "15m"
                                     else "candles diários UTC não isolam abertura e fechamento de Nova York."),
                  "", r["params"] or "Sem ajuste.", ""]
        for fold in r["folds"]:
            lines.append(f"- {fold['oos_start'][:10]} a {fold['oos_end'][:10]} · "
                         f"{fold['params']} · IS {fmt(fold['is_metrics']['return_pct'])}% · OOS {fmt(fold['oos']['return_pct'])}%")
        lines += ["- " + gap for gap in r["gaps"] + r["blocks"]]
    lines += ["", "## Evidências, premissas e interrupção", "",
              "Medidos agora — filtros, estado do símbolo e spread pontual. Histórico medido — OHLCV. "
              "A comissão padrão é uma referência atual, sem impostos, promoções ou descontos. "
              "Não há série histórica do livro ou de suspensões nesta coleta. O spread atual é uma "
              "aproximação constante e pode subestimar custos de abertura. O token pode divergir da ação.",
              "", "Simulação — a coluna 2× duplica taxa, slippage e spread. O cenário de gap representa "
              "execução adversa. Em baixa liquidez a saída pode ser parcial e o saldo residual fica "
              "marcado a mercado. Cada janela é independente, então o relatório bloqueia aprovação se "
              "houver saldo residual na abertura do teste.",
              "", "Kill switch proposto — suspender entradas se DD atingir 10%, spread passar de 20 bps, "
              "livro ficar vazio, candle faltar ou status deixar de ser TRADING. Reconciliar saldos e "
              "exigir revisão antes de retomar.", "", "## Payload de decisão para IA", "", "~~~json",
              json.dumps({"decision": d, "evidence": [
                  dict(name=r["name"], oos=r["oos"], double_pct=r["double"]["return_pct"],
                       gap_pct=r["gap"]["return_pct"], blocks=r["blocks"]) for r in rows]},
                         ensure_ascii=False, indent=2, allow_nan=False), "~~~", "",
              "Conteste o veredito com foco em sobreajuste, seleção entre famílias no próprio OOS, "
              "liquidez, sessões e viés das premissas. Diferencie fatos de hipóteses, indique evidência "
              "faltante e proponha um teste independente. Não autorize ordens.", ""]
    return "\n".join(lines)


def export(report, path):
    raw = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    document = markdown(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".json").write_text(raw + "\n", encoding="utf-8")
    path.write_text(document, encoding="utf-8")
