# Portfólio combinado (ensemble)

Pesos-alvo combinados = média ponderada dos pesos-alvo dos componentes, calculada no fechamento de t e executada na abertura de t+1. Custos de 0,10% + 0,05% por lado incidem só sobre o rebalanceamento líquido do portfólio.

| Estratégia | Gates core4 | Treino ret. | Treino Sharpe | Treino DD | OOS ret. | OOS Sharpe | OOS DD | Ex-SOL OOS | Custos 2× OOS | 8 pares OOS ret. | 8 pares OOS Sharpe | 8 pares OOS DD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ensemble_2way | REJEITADA | 43,45% | 0,79 | -22,11% | 22,73% | 0,59 | -14,50% | 30,34% | 19,57% | 1,40% | 0,16 | -29,26% |
| ensemble_3way | REJEITADA | 34,03% | 0,67 | -19,31% | 25,11% | 0,62 | -13,52% | 34,98% | 22,35% | 3,37% | 0,20 | -27,53% |
| ensemble_diversified | APROVADA | 135,97% | 1,69 | -17,21% | -0,96% | 0,02 | -14,70% | -0,18% | -3,16% | -4,52% | -0,10 | -16,76% |
| keltner_50_20_b25_btc_sma200 | REJEITADA | 7,93% | 0,25 | -19,50% | 22,29% | 0,56 | -11,75% | 42,10% | 20,71% | 2,94% | 0,18 | -23,15% |
| dual_momentum_30_top2_asset_sma200_atr3 | REJEITADA | 79,83% | 0,98 | -34,24% | 22,90% | 0,57 | -19,66% | 19,01% | 18,16% | -2,48% | 0,13 | -36,76% |
| ema_10_50_btc_sma200 | REJEITADA | 13,24% | 0,33 | -20,89% | 28,86% | 0,61 | -16,85% | 45,18% | 26,99% | 5,41% | 0,24 | -25,60% |
| keltner_20_14_b2_x0 | APROVADA | 608,13% | 1,98 | -22,03% | 0,19% | 0,09 | -22,16% | 5,56% | -1,98% | -6,08% | -0,11 | -21,10% |
| squeeze_20_2_p35_invvol__evo_42_11 | APROVADA | 49,17% | 0,79 | -27,26% | -3,17% | -0,01 | -25,61% | -6,20% | -6,38% | -15,49% | -0,39 | -30,42% |
| rsi14_reversion_btc_sma200 | APROVADA | 15,81% | 0,69 | -8,15% | -3,63% | -0,02 | -17,10% | -3,99% | -4,80% | 4,65% | 0,21 | -18,99% |
| Buy & Hold BTC | referência | 5,20% | 0,37 | -76,63% | -47,41% | -0,47 | -65,44% | — | — | — | — | — |

Ensemble padrão salvo em `research/ensemble_spec.json`: **ensemble_diversified** (critério: maior Sharpe na validação de 2023-07-01 a 2024-12-31 entre os aprovados nos gates; desempate pelo drawdown mais raso na validação).

Paper trading: `python scripts/paper_trade.py --strategy ensemble --once`.

Gráfico: `results/ensemble_vs_components.png`.
