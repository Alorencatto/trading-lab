# Relatório do Research Loop

Experimentos avaliados (únicos por nome): **58** · Aprovadas: **13** · Rejeitadas: **45**

## Separação temporal anti-overfitting

- **Treino:** 2021-01-01 a 2023-06-30 (2,5 anos: bull 2021, bear 2022 e recuperação H1 2023).
- **Validação:** 2023-07-01 a 2024-12-31 (1,5 ano: lateralização H2 2023 e bull 2024). Usada para gates, pontuação (`research_score`), evolução e rodadas com LLM.
- **Teste cego:** 2025-01-01 até a última vela fechada (~2 anos, incluindo drawdown severo do BTC). Tocado uma única vez depois de congelar os candidatos.
- **Gate de 8 pares:** o universo estendido (BTC, ETH, SOL, BNB, LINK, AVAX, ADA, XRP) é verificado na validação antes de aprovar qualquer candidato e antes de promover `best_spec.json`.
- Custos padrão: 0,10% de taxa + 0,05% de slippage por lado. Stress 2x: 0,20% + 0,10%.

## Ranking na Validação (2023-07-01 a 2024-12-31)

| Estratégia | Status | Score | Treino ret. | Treino Sharpe | Val ret. | Val Sharpe | Val DD | Ex-SOL Val | Custos 2x Val | WF % pos. | 8p Val ret. | 8p Val Sharpe | 8p Val DD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| dual_momentum_90_top1_btc_sma200 | REJEITADA | 6,640 | -5,98% | 0,04 | 346,59% | 1,73 | -40,10% | 114,37% | 330,15% | 33% | 435,88% | 1,77 | -40,94% |
| risk_mom_20_20_top2_btc150_buf2_invvol | REJEITADA | 6,454 | 28,16% | 0,49 | 244,63% | 2,10 | -37,30% | 76,25% | 224,13% | 50% | 315,42% | 2,27 | -41,56% |
| ema_50_200 | REJEITADA | 6,144 | 91,38% | 0,89 | 216,22% | 1,85 | -30,72% | 122,87% | 214,53% | 67% | 146,76% | 1,53 | -33,87% |
| keltner_50_20_b25_btc_sma200 | REJEITADA | 5,770 | 7,93% | 0,25 | 154,36% | 1,86 | -25,74% | 98,82% | 151,21% | 50% | 208,34% | 2,08 | -23,03% |
| keltner_50_20_b25_btc200_buf2 | REJEITADA | 5,697 | 77,33% | 1,00 | 151,66% | 1,84 | -25,74% | 98,82% | 148,54% | 50% | 202,18% | 2,04 | -24,45% |
| squeeze_20_2_p35_invvol__evo_42_8 | REJEITADA | 5,526 | 5,63% | 0,24 | 106,69% | 1,96 | -12,95% | 34,99% | 101,34% | 67% | 116,36% | 2,29 | -12,07% |
| dual_momentum_30_top2 | REJEITADA | 5,440 | 1375,42% | 1,69 | 202,61% | 1,62 | -42,60% | 115,52% | 186,04% | 50% | 408,14% | 1,89 | -46,76% |
| keltner_20_14_b2_x0 | APROVADA | 5,433 | 608,13% | 1,98 | 99,45% | 1,77 | -19,24% | 47,40% | 94,66% | 67% | 193,06% | 2,44 | -19,84% |
| squeeze_20_2_p30 | REJEITADA | 5,420 | 36,48% | 0,65 | 104,37% | 1,86 | -13,00% | 26,20% | 99,29% | 83% | 109,09% | 1,96 | -16,96% |
| donchian_55_20 | REJEITADA | 5,366 | 53,45% | 0,66 | 139,08% | 1,76 | -23,64% | 97,01% | 136,29% | 67% | 154,55% | 1,75 | -30,02% |
| squeeze_20_2_p35_invvol__evo_42_11 | APROVADA | 5,266 | 49,17% | 0,79 | 100,14% | 1,81 | -13,00% | 22,77% | 94,87% | 83% | 101,70% | 1,86 | -19,04% |
| donchian_20_10_btc_sma200 | REJEITADA | 5,233 | -7,02% | -0,05 | 142,52% | 1,80 | -27,91% | 67,69% | 136,79% | 50% | 223,47% | 2,18 | -28,73% |
| keltner_20_14_b2_x0__evo_42_7 | APROVADA | 5,194 | 581,29% | 1,94 | 97,32% | 1,74 | -21,46% | 46,58% | 92,44% | 67% | 179,90% | 2,35 | -21,05% |
| squeeze_20_2_p35_invvol | APROVADA | 5,168 | 34,68% | 0,63 | 94,02% | 1,75 | -12,95% | 24,01% | 88,17% | 83% | 93,29% | 1,88 | -18,02% |
| donchian_20_10_btc_sma100_invvol | REJEITADA | 5,159 | -3,23% | 0,05 | 124,57% | 1,77 | -25,74% | 73,50% | 118,80% | 50% | 224,22% | 2,29 | -27,20% |
| squeeze_20_2_p35_invvol__evo_42_2 | REJEITADA | 5,142 | 5,63% | 0,24 | 99,80% | 1,85 | -12,95% | 30,85% | 94,76% | 67% | 107,57% | 2,13 | -15,64% |
| keltner_20_14_b2_x0__evo_42_13 | APROVADA | 5,049 | 508,68% | 1,90 | 77,22% | 1,59 | -19,71% | 46,05% | 72,35% | 67% | 170,09% | 2,48 | -19,79% |
| keltner_20_14_b2_x0__evo_42_1 | APROVADA | 5,049 | 343,45% | 1,99 | 77,22% | 1,59 | -19,71% | 46,05% | 72,35% | 67% | 158,55% | 2,46 | -19,79% |
| squeeze_20_2_p35_invvol__evo_42_5 | APROVADA | 4,936 | 35,44% | 0,69 | 74,86% | 1,92 | -11,34% | 19,12% | 69,85% | 67% | 46,79% | 1,55 | -15,81% |
| donchian_55_20_invvol_tv60 | REJEITADA | 4,913 | 14,95% | 0,34 | 109,49% | 1,66 | -24,95% | 94,57% | 106,79% | 67% | 117,58% | 1,75 | -26,71% |
| donchian_100_40_btc_sma200 | REJEITADA | 4,873 | -15,51% | -0,39 | 130,83% | 1,62 | -22,16% | 88,72% | 129,31% | 50% | 153,11% | 1,72 | -22,62% |
| ema_10_50_btc_sma200 | REJEITADA | 4,870 | 13,24% | 0,33 | 153,84% | 1,75 | -33,25% | 74,91% | 148,58% | 33% | 205,71% | 1,94 | -31,79% |
| donchian_40_15_asset_sma150 | REJEITADA | 4,769 | 43,77% | 0,73 | 112,63% | 1,64 | -24,52% | 74,75% | 109,43% | 50% | 215,81% | 2,17 | -26,62% |
| supertrend_10_3 | REJEITADA | 4,763 | 665,08% | 1,74 | 134,08% | 1,62 | -35,09% | 51,34% | 129,22% | 67% | 152,77% | 1,64 | -44,76% |
| donchian_20_10 | REJEITADA | 4,682 | 465,13% | 1,58 | 124,87% | 1,64 | -30,80% | 50,87% | 119,07% | 67% | 184,67% | 1,93 | -36,74% |
| squeeze_20_2_p25_btc_sma200_atr3 | REJEITADA | 4,677 | 6,11% | 0,25 | 73,45% | 1,64 | -12,16% | 17,45% | 70,04% | 67% | 96,70% | 2,01 | -10,74% |
| keltner_50_20_b25_btc200_rs_fb | REJEITADA | 4,578 | 49,80% | 0,76 | 107,45% | 1,53 | -26,62% | 53,71% | 99,52% | 67% | 138,54% | 1,76 | -25,03% |
| squeeze_30_25_p40_asset_sma150 | REJEITADA | 4,535 | -12,08% | -0,32 | 85,97% | 1,74 | -15,69% | 21,81% | 83,55% | 50% | 134,49% | 2,08 | -14,02% |
| donchian_20_10_atr3 | REJEITADA | 4,406 | 519,34% | 1,76 | 109,51% | 1,65 | -28,47% | 21,79% | 103,95% | 67% | 112,49% | 1,65 | -32,55% |
| keltner_20_14_b2_x0__evo_42_10 | APROVADA | 4,377 | 648,97% | 2,13 | 59,68% | 1,46 | -19,78% | 47,40% | 55,82% | 67% | 76,63% | 1,86 | -20,23% |
| dual_momentum_20_top3_btc_sma100_invvol_tv70 | REJEITADA | 4,347 | 21,11% | 0,41 | 140,38% | 1,76 | -32,34% | 67,45% | 129,77% | 33% | 227,84% | 1,97 | -40,99% |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_3 | REJEITADA | 4,344 | -32,16% | -0,42 | 81,19% | 1,48 | -24,06% | 38,44% | 78,06% | 67% | 213,50% | 2,24 | -23,31% |
| ema_20_100 | REJEITADA | 4,097 | 21,62% | 0,42 | 143,90% | 1,52 | -41,41% | 75,32% | 140,99% | 33% | 181,68% | 1,68 | -39,41% |
| keltner_40_20_b2_atr3 | REJEITADA | 3,991 | 162,24% | 1,16 | 58,28% | 1,25 | -27,89% | 67,16% | 55,04% | 67% | 167,72% | 2,09 | -26,71% |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_12 | APROVADA | 3,955 | 90,17% | 1,11 | 76,79% | 1,42 | -24,13% | 21,05% | 74,05% | 67% | 130,16% | 1,81 | -23,09% |
| supertrend_10_25_invvol_tv60 | REJEITADA | 3,949 | 212,12% | 1,39 | 89,40% | 1,37 | -40,83% | 56,77% | 83,38% | 50% | 171,00% | 1,90 | -40,58% |
| ema_30_120_btc_sma200_atr3 | REJEITADA | 3,830 | -10,11% | -0,69 | 66,59% | 1,56 | -16,35% | 12,19% | 64,93% | 33% | 138,41% | 2,07 | -15,75% |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_6 | APROVADA | 3,748 | 67,44% | 1,04 | 63,17% | 1,41 | -23,21% | 21,02% | 60,23% | 50% | 144,20% | 2,00 | -23,09% |
| supertrend_14_35_btc_sma200 | REJEITADA | 3,737 | 7,14% | 0,23 | 101,31% | 1,43 | -36,84% | 60,75% | 98,09% | 33% | 174,39% | 1,78 | -36,77% |
| dual_momentum_45_top2_btc_sma200_atr3 | REJEITADA | 3,633 | -6,24% | 0,00 | 137,91% | 1,53 | -49,83% | 19,93% | 127,27% | 17% | 348,27% | 1,93 | -47,30% |
| ema_10_50_btc200_buf2_rs_fb | REJEITADA | 3,538 | 83,13% | 1,01 | 96,86% | 1,38 | -36,09% | 29,91% | 86,70% | 50% | 127,13% | 1,57 | -34,54% |
| keltner_30_14_b15_asset_sma150_invvol | APROVADA | 3,475 | 87,11% | 1,13 | 56,30% | 1,25 | -23,92% | 20,07% | 53,45% | 50% | 138,53% | 1,94 | -23,53% |
| risk_mom_45_30_top2_btc200_rs_fb | REJEITADA | 3,434 | 58,94% | 0,83 | 127,35% | 1,44 | -49,56% | 2,17% | 116,42% | 33% | 323,97% | 1,90 | -53,47% |
| donchian_30_10_btc100_atr25_invvol | REJEITADA | 3,012 | 81,15% | 1,20 | 34,40% | 1,14 | -22,37% | 17,31% | 31,60% | 50% | 68,87% | 1,89 | -22,04% |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_9 | APROVADA | 2,753 | 75,43% | 1,55 | 20,90% | 1,01 | -11,73% | 21,04% | 18,84% | 50% | 24,95% | 1,35 | -12,13% |
| keltner_40_20_b2_x1_btc200_beat | REJEITADA | 2,435 | 53,64% | 0,90 | 53,84% | 1,15 | -30,84% | 1,83% | 49,96% | 17% | 78,69% | 1,46 | -26,42% |
| ema_20_100_atr3_invvol | REJEITADA | 2,395 | 35,58% | 0,60 | 36,82% | 1,06 | -21,47% | 1,37% | 34,81% | 17% | 127,91% | 1,99 | -20,68% |
| ema_12_60_asset_sma200_tv50 | REJEITADA | 2,301 | 50,53% | 0,80 | 43,13% | 1,02 | -29,89% | 0,72% | 40,50% | 33% | 168,01% | 1,89 | -26,98% |
| rsi14_reversion_btc_sma200 | APROVADA | 2,244 | 15,81% | 0,69 | 12,10% | 0,83 | -5,71% | 4,82% | 10,96% | 50% | 11,04% | 0,56 | -9,91% |
| rsi3_reversion_btc_sma150_atr25 | REJEITADA | 2,167 | 1,38% | 0,11 | 18,63% | 0,82 | -8,77% | 14,48% | 15,64% | 50% | 13,21% | 0,55 | -10,07% |
| risk_mom_30_30_top2_asset200_atr3 | REJEITADA | 2,126 | 94,48% | 1,05 | 20,18% | 0,54 | -37,82% | 56,26% | 14,41% | 67% | 190,82% | 1,56 | -45,34% |
| dual_momentum_30_top2_asset_sma200_atr3 | REJEITADA | 1,771 | 79,83% | 0,98 | 12,93% | 0,41 | -35,09% | 34,41% | 7,18% | 67% | 164,25% | 1,45 | -44,82% |
| supertrend_14_35_btc200_buf2_rs_beat | REJEITADA | 1,571 | 45,01% | 0,79 | 31,11% | 0,77 | -34,75% | 1,12% | 27,71% | 17% | 64,68% | 1,26 | -27,33% |
| dual_momentum_60_top2_invvol | REJEITADA | 1,551 | 115,56% | 0,80 | 38,81% | 0,68 | -56,55% | 45,79% | 32,31% | 33% | 324,40% | 1,61 | -51,71% |
| supertrend_20_4_asset_sma200 | REJEITADA | 1,548 | 43,95% | 0,65 | 33,70% | 0,79 | -38,64% | -3,74% | 31,79% | 17% | 138,87% | 1,67 | -31,19% |
| rsi2_reversion_asset_sma200 | REJEITADA | 1,079 | 7,47% | 0,30 | 8,37% | 0,41 | -15,28% | 8,55% | 2,52% | 50% | 0,06% | 0,07 | -12,66% |
| ema_20_80_btc_sma150_atr25 | REJEITADA | 0,992 | -7,97% | -0,22 | 6,07% | 0,35 | -13,35% | 5,77% | 4,71% | 17% | 37,16% | 1,49 | -11,20% |
| rsi4_reversion_asset_sma100 | REJEITADA | 0,053 | -14,19% | -0,31 | 1,25% | 0,13 | -7,32% | 1,49% | -0,58% | 50% | -6,77% | -0,36 | -12,88% |
| Baseline Donchian 20/10 1d (portfólio) | referência | — | 465,13% | 1,58 | 124,87% | 1,64 | -30,80% | 50,87% | 119,07% | 67% | 184,67% | 1,93 | -36,74% |
| Buy & Hold BTC | referência | — | 5,20% | 0,37 | 206,63% | 1,77 | -26,15% | — | — | — | — | — | — |

## Teste Cego (2025-01-01 em diante, candidatos congelados)

| Estratégia | Status | 4p Ret. | 4p Sharpe | 4p Sortino | 4p Calmar | 4p DD | 4p DD dias | 4p Custos 2x | 4p Ex-SOL | 8p Ret. | 8p Sharpe | 8p DD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| dual_momentum_90_top1_btc_sma200 | REJEITADA | -18,45% | -0,09 | -0,12 | -0,21 | -45,88% | 492 | -22,74% | 7,33% | -46,30% | -0,30 | -65,96% |
| risk_mom_20_20_top2_btc150_buf2_invvol | REJEITADA | 62,82% | 1,01 | 1,61 | 1,60 | -17,35% | 347 | 56,51% | 75,42% | 16,68% | 0,40 | -28,37% |
| ema_50_200 | REJEITADA | -39,67% | -0,59 | -0,79 | -0,43 | -52,16% | 445 | -40,22% | -29,50% | -39,32% | -0,49 | -49,98% |
| keltner_50_20_b25_btc_sma200 | REJEITADA | 22,29% | 0,56 | 0,85 | 0,91 | -11,75% | 334 | 20,71% | 42,10% | 2,94% | 0,18 | -23,15% |
| keltner_50_20_b25_btc200_buf2 | REJEITADA | 15,62% | 0,44 | 0,66 | 0,64 | -11,75% | 340 | 14,13% | 32,96% | -0,07% | 0,12 | -23,15% |
| keltner_20_14_b2_x0 | APROVADA | 0,19% | 0,09 | 0,12 | 0,00 | -22,16% | 518 | -1,98% | 5,56% | -6,08% | -0,11 | -21,10% |
| squeeze_20_2_p35_invvol__evo_42_11 | APROVADA | -3,17% | -0,01 | -0,01 | -0,06 | -25,61% | 518 | -6,38% | -6,20% | -15,49% | -0,39 | -30,42% |
| keltner_20_14_b2_x0__evo_42_7 | APROVADA | -2,23% | 0,01 | 0,01 | -0,05 | -24,27% | 518 | -4,35% | 1,73% | -9,64% | -0,24 | -22,28% |
| squeeze_20_2_p35_invvol | APROVADA | -2,51% | 0,00 | 0,01 | -0,05 | -24,02% | 347 | -6,01% | -6,77% | -13,38% | -0,35 | -27,51% |
| keltner_20_14_b2_x0__evo_42_13 | APROVADA | -0,16% | 0,07 | 0,10 | -0,00 | -20,50% | 518 | -2,61% | 1,96% | -4,94% | -0,09 | -18,71% |
| keltner_20_14_b2_x0__evo_42_1 | APROVADA | -0,16% | 0,07 | 0,10 | -0,00 | -20,50% | 518 | -2,61% | 1,96% | -4,94% | -0,09 | -18,71% |
| squeeze_20_2_p35_invvol__evo_42_5 | APROVADA | 0,28% | 0,08 | 0,13 | 0,01 | -20,86% | 347 | -3,38% | -3,13% | -5,55% | -0,14 | -23,10% |
| keltner_20_14_b2_x0__evo_42_10 | APROVADA | 2,07% | 0,14 | 0,21 | 0,05 | -20,56% | 518 | -0,14% | 6,17% | -1,34% | 0,03 | -19,17% |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_12 | APROVADA | 11,24% | 0,36 | 0,54 | 0,34 | -16,20% | 365 | 9,58% | 17,26% | 2,27% | 0,16 | -21,43% |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_6 | APROVADA | 14,03% | 0,49 | 0,76 | 0,49 | -14,03% | 367 | 12,40% | 10,17% | -3,48% | -0,08 | -15,02% |
| keltner_30_14_b15_asset_sma150_invvol | APROVADA | 10,94% | 0,37 | 0,55 | 0,33 | -16,26% | 365 | 9,10% | 15,26% | 4,18% | 0,20 | -19,54% |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_9 | APROVADA | 13,90% | 0,80 | 1,48 | 0,72 | -9,34% | 518 | 12,22% | 14,86% | 5,95% | 0,37 | -9,25% |
| rsi14_reversion_btc_sma200 | APROVADA | -3,63% | -0,02 | -0,03 | -0,11 | -17,10% | 440 | -4,80% | -3,99% | 4,65% | 0,21 | -18,99% |
| Baseline Donchian 20/10 1d (portfólio) | referência | -9,35% | -0,09 | -0,12 | -0,15 | -32,83% | 518 | -12,19% | -9,46% | -26,41% | -0,48 | -39,88% |
| Buy & Hold BTC | referência | -47,41% | -0,47 | -0,65 | -0,42 | -65,44% | 447 | — | — | — | — | — |

## Desempenho por Regime (Alta, Lateral, Baixa)

Regimes classificados pela relação fechamento(t-1) do BTC vs SMA200 com faixa de +/-2% (`bull` = alta, `sideways` = lateral, `bear` = baixa). Formato: `retorno% (Sharpe)`.

| Estratégia | Status | Dev Alta | Dev Lateral | Dev Baixa | Teste Cego Alta | Teste Cego Lateral | Teste Cego Baixa |
|---|---|---:|---:|---:|---:|---:|---:|
| keltner_20_14_b2_x0 | APROVADA | 375,73% (2,00) | 10,64% (1,66) | 6,30% (0,34) | 5,51% (0,37) | 2,34% (1,97) | -7,21% (-2,62) |
| squeeze_20_2_p35_invvol__evo_42_11 | APROVADA | 185,81% (1,87) | 11,34% (1,82) | -6,16% (-0,12) | 15,02% (0,82) | 1,03% (0,82) | -16,67% (-1,40) |
| keltner_20_14_b2_x0__evo_42_7 | APROVADA | 359,08% (1,97) | 10,65% (1,67) | 4,84% (0,27) | 5,93% (0,39) | 2,34% (1,97) | -9,81% (-2,20) |
| squeeze_20_2_p35_invvol | APROVADA | 149,22% (1,66) | 8,34% (1,46) | -3,20% (-0,02) | 14,42% (0,83) | 1,44% (1,09) | -16,01% (-1,39) |
| keltner_20_14_b2_x0__evo_42_13 | APROVADA | 256,23% (1,77) | 6,97% (1,23) | 10,28% (0,52) | 4,89% (0,35) | 2,58% (2,05) | -7,21% (-2,62) |
| keltner_20_14_b2_x0__evo_42_1 | APROVADA | 270,98% (1,99) | 7,05% (1,25) | 10,28% (0,52) | 4,89% (0,35) | 2,58% (2,05) | -7,21% (-2,62) |
| squeeze_20_2_p35_invvol__evo_42_5 | APROVADA | 104,56% (1,67) | 11,27% (1,94) | 4,08% (0,23) | 13,00% (0,89) | 2,18% (1,68) | -13,15% (-1,16) |
| keltner_20_14_b2_x0__evo_42_10 | APROVADA | 284,02% (1,98) | 10,69% (1,67) | 11,46% (0,57) | 7,49% (0,47) | 2,34% (1,97) | -7,21% (-2,62) |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_3 | REJEITADA | 76,94% (1,01) | -4,27% (-0,72) | -27,38% (-0,70) | — | — | — |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_12 | APROVADA | 175,30% (1,53) | 3,47% (0,71) | 18,11% (1,02) | 14,89% (0,65) | -0,94% (-0,66) | -2,25% (-1,12) |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_6 | APROVADA | 128,45% (1,46) | 4,26% (0,88) | 14,79% (0,97) | 14,66% (0,75) | 1,71% (1,89) | -2,22% (-1,10) |
| keltner_30_14_b15_asset_sma150_invvol | APROVADA | 131,93% (1,38) | 2,21% (0,53) | 23,46% (1,30) | 14,36% (0,66) | -0,75% (-0,49) | -2,25% (-1,12) |
| keltner_30_14_b15_asset_sma150_invvol__evo_42_9 | APROVADA | 67,63% (1,51) | 7,40% (1,67) | 17,89% (1,26) | 12,41% (1,11) | 1,71% (1,89) | -0,38% (-0,27) |
| rsi14_reversion_btc_sma200 | APROVADA | 28,54% (1,00) | 1,07% (0,79) | -0,07% (-1,13) | -1,27% (0,07) | -2,14% (-3,57) | -0,25% (-1,64) |
| Baseline Donchian 20/10 1d (portfólio) | referência | 362,27% (1,69) | 5,75% (0,91) | -7,19% (-0,06) | 7,51% (0,41) | -0,52% (-0,13) | -15,24% (-1,00) |
| Buy & Hold BTC | referência | 140,53% (1,03) | -21,65% (-2,26) | -11,18% (0,22) | -5,71% (0,03) | 2,19% (0,71) | -45,42% (-0,95) |

## Walk-Forward com Nova Seleção por Janela

Janelas de 6 meses com seleção nos 12 meses anteriores (sem vazamento futuro): **retorno composto 35,34%** (BTC: 60,05%), Sharpe mediano **0,052**, janelas positivas **42,9%**, superou BTC em **42,9%**, pior drawdown **-13,21%**.

| Janela teste | Seleção usada | Estratégia escolhida | Retorno teste | Sharpe teste | DD teste | BTC teste |
|---|---|---|---:|---:|---:|---:|
| 2023-07-01 a 2023-12-31 | 2022-07-01 a 2023-06-30 | rsi14_reversion_btc_sma200 | -2,10% | -0,865 | -3,64% | 38,55% |
| 2024-01-01 a 2024-06-30 | 2023-01-01 a 2023-12-31 | squeeze_20_2_p35_invvol__evo_42_5 | 37,88% | 2,862 | -6,87% | 48,23% |
| 2024-07-01 a 2024-12-31 | 2023-07-01 a 2024-06-30 | squeeze_20_2_p35_invvol__evo_42_5 | -0,42% | 0,052 | -11,34% | 48,85% |
| 2025-01-01 a 2025-06-30 | 2024-01-01 a 2024-12-31 | squeeze_20_2_p35_invvol__evo_42_5 | -5,39% | -0,910 | -6,73% | 14,33% |
| 2025-07-01 a 2025-12-31 | 2024-07-01 a 2025-06-30 | keltner_20_14_b2_x0__evo_42_10 | 0,50% | 0,148 | -13,21% | -18,32% |
| 2026-01-01 a 2026-06-30 | 2025-01-01 a 2025-12-31 | keltner_30_14_b15_asset_sma150_invvol__evo_42_9 | -1,21% | -1,109 | -2,27% | -33,21% |
| 2026-07-01 a 2026-12-27 | 2025-07-01 a 2026-06-30 | keltner_30_14_b15_asset_sma150_invvol__evo_42_9 | 7,19% | 1,370 | -2,40% | -16,06% |

## Aprovadas

- **keltner_20_14_b2_x0** (score 5,433): Rompimento do canal de Keltner captura expansão de volatilidade a favor da tendência.
- **squeeze_20_2_p35_invvol__evo_42_11** (score 5,266): Mutação local (sizing) de squeeze_20_2_p35_invvol.
- **keltner_20_14_b2_x0__evo_42_7** (score 5,194): Mutação local (param) de keltner_20_14_b2_x0.
- **squeeze_20_2_p35_invvol** (score 5,168): Squeeze com peso inverso à volatilidade para não concentrar risco em ativos voláteis.
- **keltner_20_14_b2_x0__evo_42_13** (score 5,049): Mutação local (sizing) de keltner_20_14_b2_x0.
- **keltner_20_14_b2_x0__evo_42_1** (score 5,049): Mutação local (sizing) de keltner_20_14_b2_x0.
- **squeeze_20_2_p35_invvol__evo_42_5** (score 4,936): Mutação local (atr) de squeeze_20_2_p35_invvol.
- **keltner_20_14_b2_x0__evo_42_10** (score 4,377): Mutação local (atr) de keltner_20_14_b2_x0.
- **keltner_30_14_b15_asset_sma150_invvol__evo_42_12** (score 3,955): Mutação local (sizing) de keltner_30_14_b15_asset_sma150_invvol.
- **keltner_30_14_b15_asset_sma150_invvol__evo_42_6** (score 3,748): Mutação local (atr) de keltner_30_14_b15_asset_sma150_invvol.
- **keltner_30_14_b15_asset_sma150_invvol** (score 3,475): Keltner sensível com filtro do próprio ativo e peso inverso à volatilidade.
- **keltner_30_14_b15_asset_sma150_invvol__evo_42_9** (score 2,753): Mutação local (atr) de keltner_30_14_b15_asset_sma150_invvol.
- **rsi14_reversion_btc_sma200** (score 2,244): RSI14 < 35 em regime de alta do BTC, saída em RSI > 55.

## Principais motivos de rejeição

- CAGR no treino sem SOL insuficiente: 32
- validação não supera Buy & Hold BTC em drawdown: 25
- Sharpe no treino baixo: 22
- drawdown no desenvolvimento profundo demais: 8
- drawdown em 8 pares na validação profundo demais: 5
- CAGR no desenvolvimento com custos 2x não é positivo: 2
- poucos trades no desenvolvimento (2021-2024): 1
- retorno na validação sem SOL não é positivo: 1
- retorno na validação com custos 2x não é positivo: 1
- universo 8 pares na validação não é positivo: 1

## Melhor spec para paper trading

`research/best_spec.json` -> **keltner_20_14_b2_x0** (APROVADA, aprovada em 4 e 8 pares na validação).

```bash
python scripts/paper_trade.py --strategy research_best --once
```

Gráfico: `results/research_top_vs_baseline.png`.

Aviso: aprovação nos gates não garante resultado futuro. Continue em paper trading antes de qualquer capital real.
