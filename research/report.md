# Relatório do Research Loop

Experimentos avaliados (únicos por nome): **50** · Aprovadas: **13** · Rejeitadas: **37**

## Como as estratégias são avaliadas

- Dados: Binance Spot 1d, BTC/ETH/SOL/BNB. Sinal no fechamento de `t`, execução na abertura de `t+1`.
- Custos: 0,10% de taxa + 0,05% de slippage por lado.
- Treino fixo: 2021-01-01 a 2024-12-31. OOS fixo: 2025-01-01 até a última vela fechada.
- Walk-forward: janelas sequenciais de 6 meses a partir de 2022-01-01, parâmetros congelados, cada janela começa em USDT.
- Stress de custos 2×: 0,20% de taxa + 0,10% de slippage.
- Ex-SOL: reavaliação só com BTC, ETH e BNB.

### Gates de promoção (todos obrigatórios)

1. Pelo menos 25 trades no período completo e 8 no OOS.
2. OOS supera Buy & Hold BTC em retorno **e** em drawdown máximo.
3. Sharpe no treino ≥ 0,7.
4. Drawdown máximo do período completo mais raso que -45%.
5. CAGR no treino sem SOL > 10%.
6. OOS sem SOL supera Buy & Hold BTC em retorno.
7. OOS com custos 2× supera Buy & Hold BTC, e CAGR do período completo com custos 2× > 0.
8. Retorno no OOS (2025–2026) estritamente positivo (> 0%).
9. Retorno no OOS com custos 2× estritamente positivo (> 0%).
10. Retorno no OOS sem SOL estritamente positivo (> 0%).

Os gates são decididos no universo core de 4 pares (BTC, ETH, SOL, BNB). A validação cruzada em 8 pares (core + LINK, AVAX, ADA, XRP) é informativa e aparece para todas as aprovadas e o top 5.

O `research_score` combina Sharpe e retorno excedente no OOS, vantagem de drawdown, resultado sem SOL, stress de custos e walk-forward. Ele **não** usa o retorno do treino.

## Ranking

| Estratégia | Status | Score | Treino ret. | Treino Sharpe | Treino DD | OOS ret. | OOS Sharpe | OOS DD | Ex-SOL OOS | Custos 2× OOS | WF % supera BTC | 8 pares OOS ret. | 8 pares OOS Sharpe | 8 pares OOS DD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| dual_momentum_20_top3_btc_sma100_invvol_tv70 | REJEITADA | 4,331 | 191,41% | 0,99 | -46,36% | 46,57% | 0,96 | -13,55% | 42,96% | 41,94% | 60% | 29,24% | 0,58 | -24,23% |
| keltner_50_20_b25_btc_sma200 | APROVADA | 4,001 | 152,38% | 1,01 | -25,91% | 27,86% | 0,68 | -11,21% | 45,39% | 26,31% | 60% | 6,95% | 0,27 | -15,26% |
| keltner_50_20_b25_btc_sma200__evo_42_7 | APROVADA | 3,980 | 155,62% | 1,02 | -25,91% | 26,67% | 0,66 | -11,21% | 47,41% | 24,95% | 60% | 6,09% | 0,25 | -15,26% |
| keltner_50_20_b25_btc_sma200__evo_42_1 | APROVADA | 3,939 | 151,84% | 1,02 | -25,91% | 26,56% | 0,66 | -11,21% | 43,35% | 25,02% | 60% | 6,38% | 0,25 | -15,26% |
| keltner_50_20_b25_btc_sma200__evo_42_10 | APROVADA | 3,724 | 293,94% | 1,40 | -29,16% | 22,66% | 0,61 | -11,21% | 37,30% | 21,18% | 60% | 8,94% | 0,33 | -13,24% |
| dual_momentum_30_top2_asset_sma200_atr3 | APROVADA | 3,654 | 105,75% | 0,76 | -34,33% | 29,50% | 0,70 | -16,59% | 19,01% | 24,50% | 50% | 3,55% | 0,22 | -32,85% |
| ema_10_50_btc_sma200 | APROVADA | 3,625 | 187,61% | 1,01 | -33,25% | 28,86% | 0,61 | -16,85% | 45,18% | 26,99% | 60% | 5,41% | 0,24 | -25,60% |
| dual_momentum_30_top2_asset_sma200_atr3__evo_42_5 | APROVADA | 3,508 | 133,83% | 0,78 | -35,47% | 33,32% | 0,70 | -16,59% | 20,35% | 28,36% | 60% | 1,98% | 0,20 | -32,07% |
| ema_10_50_btc_sma200__evo_42_3 | REJEITADA | 3,483 | 80,92% | 0,70 | -25,69% | 20,92% | 0,51 | -21,31% | 33,86% | 19,00% | 50% | — | — | — |
| ema_10_50_btc_sma200__evo_42_6 | APROVADA | 3,454 | 193,30% | 1,04 | -33,05% | 25,51% | 0,56 | -16,85% | 36,87% | 23,51% | 60% | 3,31% | 0,20 | -25,38% |
| dual_momentum_30_top2_asset_sma200_atr3__evo_42_11 | REJEITADA | 3,417 | -20,80% | -0,10 | -35,73% | 25,64% | 0,65 | -16,53% | 14,13% | 20,61% | 50% | — | — | — |
| dual_momentum_30_top2 | REJEITADA | 3,405 | 4370,90% | 1,64 | -54,70% | 21,81% | 0,45 | -41,75% | 62,17% | 14,18% | 60% | — | — | — |
| keltner_50_20_b25_btc_sma200__evo_42_4 | APROVADA | 3,394 | 447,64% | 1,32 | -40,72% | 17,18% | 0,48 | -15,49% | 34,16% | 15,50% | 60% | 1,24% | 0,14 | -18,25% |
| keltner_30_14_b15_asset_sma150_invvol | APROVADA | 3,280 | 269,97% | 1,42 | -24,94% | 12,50% | 0,45 | -9,84% | 15,12% | 9,85% | 60% | -5,75% | -0,10 | -14,94% |
| squeeze_20_2_p25_btc_sma200_atr3 | REJEITADA | 3,249 | 84,09% | 0,95 | -12,90% | 11,86% | 0,49 | -8,94% | 5,69% | 9,86% | 50% | — | — | — |
| dual_momentum_30_top2_asset_sma200_atr3__evo_42_8 | APROVADA | 3,165 | 1241,99% | 1,40 | -37,91% | 23,87% | 0,49 | -36,90% | 23,90% | 16,09% | 50% | -35,54% | -0,31 | -49,87% |
| rsi2_reversion_asset_sma200 | REJEITADA | 3,020 | 16,46% | 0,35 | -15,28% | 8,79% | 0,41 | -8,20% | 13,87% | 4,51% | 50% | — | — | — |
| donchian_20_10_btc_sma200 | APROVADA | 2,917 | 125,56% | 0,88 | -27,91% | 11,04% | 0,36 | -14,86% | 11,07% | 8,78% | 60% | -6,51% | -0,03 | -24,66% |
| dual_momentum_30_top2_asset_sma200_atr3__evo_42_2 | REJEITADA | 2,884 | 82,96% | 0,65 | -37,11% | 15,50% | 0,45 | -18,81% | 10,57% | 10,72% | 50% | — | — | — |
| ema_10_50_btc_sma200__evo_42_9 | REJEITADA | 2,797 | 508,58% | 1,18 | -48,93% | 12,61% | 0,35 | -33,72% | 31,70% | 10,05% | 50% | — | — | — |
| supertrend_20_4_asset_sma200 | REJEITADA | 2,783 | 92,53% | 0,71 | -38,64% | 9,83% | 0,33 | -13,56% | 24,29% | 8,50% | 60% | — | — | — |
| dual_momentum_60_top2_invvol | REJEITADA | 2,750 | 199,64% | 0,75 | -58,51% | 18,83% | 0,42 | -38,64% | 43,38% | 13,86% | 50% | — | — | — |
| donchian_30_10_btc100_atr25_invvol | REJEITADA | 2,749 | 146,98% | 1,20 | -22,70% | 7,51% | 0,34 | -14,94% | 5,70% | 5,12% | 50% | — | — | — |
| squeeze_30_25_p40_asset_sma150 | REJEITADA | 2,666 | 63,57% | 0,74 | -23,45% | 1,86% | 0,14 | -11,02% | 20,24% | 0,20% | 60% | — | — | — |
| ema_20_100_atr3_invvol | REJEITADA | 2,651 | 85,61% | 0,76 | -27,84% | 8,45% | 0,38 | -9,53% | 6,89% | 7,59% | 60% | — | — | — |
| supertrend_14_35_btc_sma200 | APROVADA | 2,594 | 115,85% | 0,80 | -36,84% | 6,86% | 0,26 | -16,87% | 13,76% | 5,40% | 60% | -7,85% | -0,02 | -28,66% |
| rsi3_reversion_btc_sma150_atr25 | REJEITADA | 2,546 | 25,56% | 0,50 | -14,60% | 3,81% | 0,21 | -15,62% | 18,38% | 0,41% | 50% | — | — | — |
| keltner_20_14_b2_x0 | REJEITADA | 2,500 | 1312,88% | 1,88 | -22,03% | 0,19% | 0,09 | -22,16% | 5,56% | -1,98% | 60% | — | — | — |
| ema_20_100 | REJEITADA | 2,398 | 196,81% | 0,81 | -52,37% | 8,07% | 0,28 | -25,23% | 13,07% | 6,92% | 60% | — | — | — |
| ema_12_60_asset_sma200_tv50 | REJEITADA | 2,377 | 115,58% | 0,89 | -29,89% | 4,63% | 0,22 | -12,61% | 18,98% | 3,27% | 60% | — | — | — |
| ema_30_120_btc_sma200_atr3 | REJEITADA | 2,317 | 53,02% | 0,78 | -16,35% | 0,21% | 0,07 | -10,90% | -0,07% | -0,54% | 60% | — | — | — |
| ema_20_80_btc_sma150_atr25 | REJEITADA | 2,267 | -2,32% | 0,02 | -20,05% | 6,04% | 0,33 | -7,56% | 0,73% | 5,00% | 50% | — | — | — |
| squeeze_20_2_p35_invvol | REJEITADA | 2,263 | 161,36% | 1,09 | -25,38% | -2,51% | 0,00 | -24,02% | -6,77% | -6,01% | 50% | — | — | — |
| donchian_20_10_btc_sma100_invvol | REJEITADA | 2,205 | 117,41% | 0,86 | -32,29% | 0,20% | 0,09 | -20,39% | 1,73% | -2,35% | 60% | — | — | — |
| donchian_40_15_asset_sma150 | REJEITADA | 2,155 | 205,84% | 1,13 | -36,38% | -4,75% | -0,06 | -14,29% | 4,64% | -6,38% | 60% | — | — | — |
| ema_10_50_btc_sma200__evo_42_12 | REJEITADA | 2,148 | 316,80% | 1,31 | -31,78% | 0,31% | 0,10 | -15,23% | 9,12% | -1,13% | 60% | — | — | — |
| squeeze_20_2_p30 | REJEITADA | 2,123 | 178,99% | 1,16 | -33,45% | -4,36% | -0,05 | -26,53% | -6,20% | -7,53% | 50% | — | — | — |
| supertrend_10_3 | REJEITADA | 2,071 | 1692,27% | 1,68 | -41,28% | -5,60% | 0,03 | -34,50% | -5,47% | -7,96% | 60% | — | — | — |
| rsi14_reversion_btc_sma200 | REJEITADA | 1,994 | 29,81% | 0,74 | -8,15% | -3,63% | -0,02 | -17,10% | -3,99% | -4,80% | 50% | — | — | — |
| donchian_100_40_btc_sma200 | REJEITADA | 1,964 | 95,04% | 0,76 | -28,39% | -5,62% | -0,03 | -19,45% | -2,17% | -6,48% | 60% | — | — | — |
| keltner_40_20_b2_atr3 | REJEITADA | 1,958 | 315,24% | 1,17 | -27,89% | -1,68% | 0,04 | -26,56% | 1,19% | -3,59% | 50% | — | — | — |
| donchian_55_20_invvol_tv60 | REJEITADA | 1,957 | 140,93% | 0,85 | -43,04% | -9,66% | -0,12 | -24,82% | 1,30% | -11,55% | 60% | — | — | — |
| rsi4_reversion_asset_sma100 | REJEITADA | 1,913 | -13,12% | -0,18 | -21,27% | -1,50% | -0,04 | -12,24% | 9,23% | -3,77% | 50% | — | — | — |
| supertrend_10_25_invvol_tv60 | REJEITADA | 1,913 | 491,56% | 1,38 | -40,83% | -2,84% | 0,08 | -33,39% | -2,17% | -6,34% | 60% | — | — | — |
| donchian_55_20 | REJEITADA | 1,823 | 267,04% | 1,08 | -45,99% | -13,48% | -0,18 | -25,63% | 1,02% | -14,99% | 60% | — | — | — |
| dual_momentum_45_top2_btc_sma200_atr3 | REJEITADA | 1,592 | 123,37% | 0,78 | -49,83% | -12,43% | -0,16 | -21,51% | -0,76% | -15,93% | 60% | — | — | — |
| donchian_20_10 | REJEITADA | 1,583 | 1171,23% | 1,58 | -40,68% | -9,35% | -0,09 | -32,83% | -9,46% | -12,19% | 50% | — | — | — |
| dual_momentum_90_top1_btc_sma200 | REJEITADA | 1,339 | 320,53% | 0,97 | -40,10% | -18,45% | -0,09 | -45,88% | 7,33% | -22,74% | 50% | — | — | — |
| donchian_20_10_atr3 | REJEITADA | 1,297 | 1209,98% | 1,71 | -34,86% | -13,61% | -0,29 | -34,27% | -12,15% | -16,18% | 50% | — | — | — |
| ema_50_200 | REJEITADA | 0,174 | 505,13% | 1,30 | -54,35% | -39,67% | -0,59 | -52,16% | -29,50% | -40,22% | 60% | — | — | — |
| Baseline Donchian 20/10 1d (portfólio) | referência | — | 1171,23% | 1,58 | -40,68% | -9,35% | -0,09 | -32,83% | -9,46% | -12,19% | 50% | -26,41% | -0,48 | -39,88% |
| Buy & Hold BTC | referência | — | 223,04% | 0,78 | -76,63% | -47,35% | -0,47 | -65,44% | — | — | — | — | — | — |

## Aprovadas

- **keltner_50_20_b25_btc_sma200** (score 4,001): Keltner mais lento, só com BTC em alta estrutural.
- **keltner_50_20_b25_btc_sma200__evo_42_7** (score 3,980): Mutação local (regime_window) de keltner_50_20_b25_btc_sma200.
- **keltner_50_20_b25_btc_sma200__evo_42_1** (score 3,939): Mutação local (param) de keltner_50_20_b25_btc_sma200.
- **keltner_50_20_b25_btc_sma200__evo_42_10** (score 3,724): Mutação local (regime_filter) de keltner_50_20_b25_btc_sma200.
- **dual_momentum_30_top2_asset_sma200_atr3** (score 3,654): Momentum semanal com filtro por ativo e stop de 3 ATR.
- **ema_10_50_btc_sma200** (score 3,625): Cruzamento rápido só a favor do regime de alta do BTC.
- **dual_momentum_30_top2_asset_sma200_atr3__evo_42_5** (score 3,508): Mutação local (regime_filter) de dual_momentum_30_top2_asset_sma200_atr3.
- **ema_10_50_btc_sma200__evo_42_6** (score 3,454): Mutação local (param) de ema_10_50_btc_sma200.
- **keltner_50_20_b25_btc_sma200__evo_42_4** (score 3,394): Mutação local (regime_filter) de keltner_50_20_b25_btc_sma200.
- **keltner_30_14_b15_asset_sma150_invvol** (score 3,280): Keltner sensível com filtro do próprio ativo e peso inverso à volatilidade.
- **dual_momentum_30_top2_asset_sma200_atr3__evo_42_8** (score 3,165): Mutação local (regime_filter) de dual_momentum_30_top2_asset_sma200_atr3.
- **donchian_20_10_btc_sma200** (score 2,917): Rompimentos só funcionam quando o mercado (BTC) está em alta estrutural.
- **supertrend_14_35_btc_sma200** (score 2,594): SuperTrend com banda mais larga, apenas em regime de alta do BTC.

## Rejeitadas e motivos

- **dual_momentum_20_top3_btc_sma100_invvol_tv70**: drawdown do período completo profundo demais: -46.36% < -45.0%; CAGR no treino sem SOL insuficiente: 8.51% <= 10.0%
- **ema_10_50_btc_sma200__evo_42_3**: Sharpe no treino baixo: 0.698 < 0.7
- **dual_momentum_30_top2_asset_sma200_atr3__evo_42_11**: Sharpe no treino baixo: -0.1 < 0.7; CAGR no treino sem SOL insuficiente: 3.2% <= 10.0%; CAGR do período completo com custos 2x não é positivo: -2.26%
- **dual_momentum_30_top2**: drawdown do período completo profundo demais: -54.7% < -45.0%
- **squeeze_20_2_p25_btc_sma200_atr3**: CAGR no treino sem SOL insuficiente: 3.96% <= 10.0%
- **rsi2_reversion_asset_sma200**: Sharpe no treino baixo: 0.347 < 0.7; CAGR no treino sem SOL insuficiente: 3.63% <= 10.0%
- **dual_momentum_30_top2_asset_sma200_atr3__evo_42_2**: Sharpe no treino baixo: 0.653 < 0.7
- **ema_10_50_btc_sma200__evo_42_9**: drawdown do período completo profundo demais: -48.93% < -45.0%
- **supertrend_20_4_asset_sma200**: CAGR no treino sem SOL insuficiente: 0.03% <= 10.0%
- **dual_momentum_60_top2_invvol**: drawdown do período completo profundo demais: -58.51% < -45.0%
- **donchian_30_10_btc100_atr25_invvol**: CAGR no treino sem SOL insuficiente: 4.2% <= 10.0%
- **squeeze_30_25_p40_asset_sma150**: CAGR no treino sem SOL insuficiente: 1.9% <= 10.0%
- **ema_20_100_atr3_invvol**: CAGR no treino sem SOL insuficiente: -1.52% <= 10.0%
- **rsi3_reversion_btc_sma150_atr25**: Sharpe no treino baixo: 0.5 < 0.7; CAGR no treino sem SOL insuficiente: 5.46% <= 10.0%
- **keltner_20_14_b2_x0**: retorno no OOS com custos 2x não é positivo: -1.98% <= 0.0%
- **ema_20_100**: drawdown do período completo profundo demais: -52.37% < -45.0%; CAGR no treino sem SOL insuficiente: 5.33% <= 10.0%
- **ema_12_60_asset_sma200_tv50**: CAGR no treino sem SOL insuficiente: 1.65% <= 10.0%
- **ema_30_120_btc_sma200_atr3**: CAGR no treino sem SOL insuficiente: 0.85% <= 10.0%; retorno no OOS com custos 2x não é positivo: -0.54% <= 0.0%; retorno no OOS sem SOL não é positivo: -0.07% <= 0.0%
- **ema_20_80_btc_sma150_atr25**: Sharpe no treino baixo: 0.017 < 0.7; CAGR no treino sem SOL insuficiente: 2.13% <= 10.0%; CAGR do período completo com custos 2x não é positivo: -0.02%
- **squeeze_20_2_p35_invvol**: retorno no OOS não é positivo: -2.51% <= 0.0%; retorno no OOS com custos 2x não é positivo: -6.01% <= 0.0%; retorno no OOS sem SOL não é positivo: -6.77% <= 0.0%
- **donchian_20_10_btc_sma100_invvol**: retorno no OOS com custos 2x não é positivo: -2.35% <= 0.0%
- **donchian_40_15_asset_sma150**: retorno no OOS não é positivo: -4.75% <= 0.0%; retorno no OOS com custos 2x não é positivo: -6.38% <= 0.0%
- **ema_10_50_btc_sma200__evo_42_12**: retorno no OOS com custos 2x não é positivo: -1.13% <= 0.0%
- **squeeze_20_2_p30**: CAGR no treino sem SOL insuficiente: 6.73% <= 10.0%; retorno no OOS não é positivo: -4.36% <= 0.0%; retorno no OOS com custos 2x não é positivo: -7.53% <= 0.0%; retorno no OOS sem SOL não é positivo: -6.2% <= 0.0%
- **supertrend_10_3**: retorno no OOS não é positivo: -5.6% <= 0.0%; retorno no OOS com custos 2x não é positivo: -7.96% <= 0.0%; retorno no OOS sem SOL não é positivo: -5.47% <= 0.0%
- **rsi14_reversion_btc_sma200**: CAGR no treino sem SOL insuficiente: 4.5% <= 10.0%; retorno no OOS não é positivo: -3.63% <= 0.0%; retorno no OOS com custos 2x não é positivo: -4.8% <= 0.0%; retorno no OOS sem SOL não é positivo: -3.99% <= 0.0%
- **donchian_100_40_btc_sma200**: retorno no OOS não é positivo: -5.62% <= 0.0%; retorno no OOS com custos 2x não é positivo: -6.48% <= 0.0%; retorno no OOS sem SOL não é positivo: -2.17% <= 0.0%
- **keltner_40_20_b2_atr3**: retorno no OOS não é positivo: -1.68% <= 0.0%; retorno no OOS com custos 2x não é positivo: -3.59% <= 0.0%
- **donchian_55_20_invvol_tv60**: CAGR no treino sem SOL insuficiente: 9.0% <= 10.0%; retorno no OOS não é positivo: -9.66% <= 0.0%; retorno no OOS com custos 2x não é positivo: -11.55% <= 0.0%
- **rsi4_reversion_asset_sma100**: Sharpe no treino baixo: -0.183 < 0.7; CAGR no treino sem SOL insuficiente: -7.2% <= 10.0%; CAGR do período completo com custos 2x não é positivo: -3.57%; retorno no OOS não é positivo: -1.5% <= 0.0%; retorno no OOS com custos 2x não é positivo: -3.77% <= 0.0%
- **supertrend_10_25_invvol_tv60**: drawdown do período completo profundo demais: -45.11% < -45.0%; retorno no OOS não é positivo: -2.84% <= 0.0%; retorno no OOS com custos 2x não é positivo: -6.34% <= 0.0%; retorno no OOS sem SOL não é positivo: -2.17% <= 0.0%
- **donchian_55_20**: drawdown do período completo profundo demais: -45.99% < -45.0%; retorno no OOS não é positivo: -13.48% <= 0.0%; retorno no OOS com custos 2x não é positivo: -14.99% <= 0.0%
- **dual_momentum_45_top2_btc_sma200_atr3**: drawdown do período completo profundo demais: -52.12% < -45.0%; CAGR no treino sem SOL insuficiente: 3.62% <= 10.0%; retorno no OOS não é positivo: -12.43% <= 0.0%; retorno no OOS com custos 2x não é positivo: -15.93% <= 0.0%; retorno no OOS sem SOL não é positivo: -0.76% <= 0.0%
- **donchian_20_10**: retorno no OOS não é positivo: -9.35% <= 0.0%; retorno no OOS com custos 2x não é positivo: -12.19% <= 0.0%; retorno no OOS sem SOL não é positivo: -9.46% <= 0.0%
- **dual_momentum_90_top1_btc_sma200**: drawdown do período completo profundo demais: -46.09% < -45.0%; retorno no OOS não é positivo: -18.45% <= 0.0%; retorno no OOS com custos 2x não é positivo: -22.74% <= 0.0%
- **donchian_20_10_atr3**: retorno no OOS não é positivo: -13.61% <= 0.0%; retorno no OOS com custos 2x não é positivo: -16.18% <= 0.0%; retorno no OOS sem SOL não é positivo: -12.15% <= 0.0%
- **ema_50_200**: poucos trades no período completo: 21 < 25; drawdown do período completo profundo demais: -54.35% < -45.0%; retorno no OOS não é positivo: -39.67% <= 0.0%; retorno no OOS com custos 2x não é positivo: -40.22% <= 0.0%; retorno no OOS sem SOL não é positivo: -29.5% <= 0.0%

### Motivos mais frequentes

- retorno no OOS com custos 2x não é positivo: 20
- CAGR no treino sem SOL insuficiente: 18
- retorno no OOS não é positivo: 16
- retorno no OOS sem SOL não é positivo: 11
- drawdown do período completo profundo demais: 10
- Sharpe no treino baixo: 7
- CAGR do período completo com custos 2x não é positivo: 3
- poucos trades no período completo: 1

## Melhor spec para paper trading

`research/best_spec.json` → **keltner_50_20_b25_btc_sma200** (APROVADA).

```bash
python scripts/paper_trade.py --strategy research_best --once
```

Gráfico: `results/research_top_vs_baseline.png`.

Aviso: aprovação nos gates não garante resultado futuro. Continue em paper trading antes de qualquer capital real.
