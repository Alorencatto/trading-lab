# Portfólio combinado (ensemble)

Pesos-alvo combinados = média ponderada dos pesos-alvo dos componentes, calculada no fechamento de t e executada na abertura de t+1. Custos de 0,10% + 0,05% por lado incidem só sobre o rebalanceamento líquido do portfólio.

| Estratégia | Gates core4 | Treino ret. | Treino Sharpe | Treino DD | OOS ret. | OOS Sharpe | OOS DD | Ex-SOL OOS | Custos 2× OOS | 8 pares OOS ret. | 8 pares OOS Sharpe | 8 pares OOS DD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ensemble_2way | APROVADA | 137,28% | 1,00 | -28,85% | 28,61% | 0,72 | -12,27% | 32,60% | 25,36% | 6,42% | 0,25 | -23,18% |
| ensemble_3way | APROVADA | 157,65% | 1,06 | -29,52% | 28,73% | 0,69 | -13,19% | 36,81% | 25,92% | 6,08% | 0,24 | -23,43% |
| keltner_50_20_b25_btc_sma200 | APROVADA | 152,38% | 1,01 | -25,91% | 27,86% | 0,68 | -11,21% | 45,39% | 26,31% | 6,95% | 0,27 | -15,26% |
| dual_momentum_30_top2_asset_sma200_atr3 | APROVADA | 105,75% | 0,76 | -34,33% | 29,50% | 0,70 | -16,59% | 19,01% | 24,50% | 3,55% | 0,22 | -32,85% |
| ema_10_50_btc_sma200 | APROVADA | 187,61% | 1,01 | -33,25% | 28,86% | 0,61 | -16,85% | 45,18% | 26,99% | 5,41% | 0,24 | -25,60% |
| Buy & Hold BTC | referência | 223,04% | 0,78 | -76,63% | -47,35% | -0,47 | -65,44% | — | — | — | — | — |

Ensemble padrão salvo em `research/ensemble_spec.json`: **ensemble_2way** (critério: maior Sharpe no OOS; desempate pelo drawdown OOS mais raso).

Paper trading: `python scripts/paper_trade.py --strategy ensemble --once`.

Gráfico: `results/ensemble_vs_components.png`.
