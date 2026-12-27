# Portfólio combinado (ensemble)

Pesos-alvo combinados = média ponderada dos pesos-alvo dos componentes, calculada no fechamento de t e executada na abertura de t+1. Custos de 0,10% + 0,05% por lado incidem só sobre o rebalanceamento líquido do portfólio.

| Estratégia | Gates core4 | Treino ret. | Treino Sharpe | Treino DD | OOS ret. | OOS Sharpe | OOS DD | Ex-SOL OOS | Custos 2× OOS | 8 pares OOS ret. | 8 pares OOS Sharpe | 8 pares OOS DD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ensemble_2way | APROVADA | 147,37% | 1,01 | -28,30% | 25,95% | 0,66 | -12,35% | 30,34% | 22,71% | 4,27% | 0,21 | -27,26% |
| ensemble_3way | APROVADA | 164,41% | 1,05 | -29,22% | 27,20% | 0,66 | -13,14% | 34,98% | 24,39% | 5,26% | 0,23 | -26,20% |
| ensemble_diversified | APROVADA | 267,12% | 1,23 | -31,66% | 40,75% | 0,81 | -14,06% | 55,98% | 37,63% | 5,34% | 0,23 | -27,61% |
| keltner_50_20_b25_btc_sma200 | APROVADA | 174,65% | 1,02 | -25,74% | 22,29% | 0,56 | -11,75% | 42,10% | 20,71% | 2,94% | 0,18 | -23,15% |
| dual_momentum_30_top2_asset_sma200_atr3 | APROVADA | 105,75% | 0,76 | -34,33% | 29,50% | 0,70 | -16,59% | 19,01% | 24,50% | 3,55% | 0,22 | -32,85% |
| ema_10_50_btc_sma200 | APROVADA | 187,61% | 1,01 | -33,25% | 28,86% | 0,61 | -16,85% | 45,18% | 26,99% | 5,41% | 0,24 | -25,60% |
| risk_mom_20_20_top2_btc150_buf2_invvol__evo_42_1 | APROVADA | 487,73% | 1,29 | -40,26% | 71,28% | 1,02 | -19,59% | 86,68% | 64,91% | -4,05% | 0,16 | -45,94% |
| keltner_50_20_b25_btc_sma200__evo_42_5 | APROVADA | 147,14% | 0,99 | -23,18% | 22,20% | 0,59 | -11,16% | 41,76% | 20,33% | 6,72% | 0,26 | -19,68% |
| Buy & Hold BTC | referência | 223,04% | 0,78 | -76,63% | -47,35% | -0,47 | -65,44% | — | — | — | — | — |

Ensemble padrão salvo em `research/ensemble_spec.json`: **ensemble_diversified** (critério: maior Sharpe no OOS; desempate pelo drawdown OOS mais raso).

Paper trading: `python scripts/paper_trade.py --strategy ensemble --once`.

Gráfico: `results/ensemble_vs_components.png`.
