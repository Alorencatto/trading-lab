"""Critérios definidos antes da seleção, sem autorização de execução."""
from math import isfinite

FORMULA = "Retorno OOS − DD OOS + 2 × Sharpe OOS + mínimo(0, retorno 2×, retorno com gap), em pontos percentuais."
GATES = "≥3 famílias com operações, ≥3 janelas, ≥20 trades OOS, retorno e estresses >0, Sharpe ≥0,75, DD ≤10%, PF ≥1,2, sem saldo residual, dados completos e taxa padrão ≤10 bps."


def rank(rows, audit):
    for row in rows:
        m = row["oos"]
        reasons = row["blocks"] = []
        row["score"] = None
        values = [m.get("return_pct"), m.get("drawdown_pct"), m.get("sharpe"),
                  row["double"].get("return_pct"), row["gap"].get("return_pct")]
        if not m.get("trades") or not all(x is not None and isfinite(x) for x in values):
            reasons.append("sem operações ou métricas OOS insuficientes")
            continue
        net, dd, sharpe, double, gap = values
        row["score"] = net - dd + 2 * sharpe + min(0, double, gap)
        for failed, why in [
            (any("posição residual" in g for g in row["gaps"]), "saída incompleta em pelo menos uma janela"),
            (len(row["folds"]) < 3, "menos de 3 janelas"),
            (m["trades"] < 20, "menos de 20 trades"),
            (min(net, double, gap) <= 0, "retorno não positivo na base ou no estresse"),
            (sharpe < .75, "Sharpe abaixo de 0,75"),
            (dd > 10, "drawdown acima de 10%"),
            ((m.get("profit_factor") or 0) < 1.2, "PF ausente ou abaixo de 1,2"),
            (any(audit[s]["gaps"] or audit[s].get("standard_taker_bps", 11) > 10
                 for s in row["symbols"]), "lacunas ou comissão acima da premissa"),
            (any(not row[k].get("trades") for k in ("double", "gap")), "estresse sem trades"),
        ]:
            if failed:
                reasons.append(why)
    valid = [r for r in rows if r["score"] is not None]
    if len(valid) < 3:
        for r in rows:
            r["blocks"].append("menos de 3 famílias avaliáveis")
    rows.sort(key=lambda r: (not r["blocks"], r["score"] is not None, r["score"] or 0),
              reverse=True)
    leader = rows[0] if valid else None
    return {"verdict": "GO_PAPER" if leader and not leader["blocks"] else "NO_GO",
            "candidate": leader["name"] if leader else None,
            "reasons": leader["blocks"] if leader else ["sem amostra OOS comparável"],
            "formula": FORMULA, "gates": GATES}
