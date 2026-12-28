# Reversão v3 · BTC/USDT

A v3 foi escolhida depois de comparar 20 combinações no próprio período de 2025–2026. Os resultados são exploratórios. A amostra anterior também já era conhecida. Somente dados futuros poderão testar a escolha de forma independente.

![Comparação de patrimônio](comparison.png)

Entra com 50% do capital quando o BTC fecha acima da média simples de 100 dias e o RSI de Wilder de dois dias fica abaixo de 15. Sai ao fechar acima da média de cinco dias, ao tocar ou perder no fechamento o stop móvel de 2,5 ATR14 ou ao completar cinco dias. O stop nunca recua.

Decisão no fechamento UTC e operação na abertura seguinte. Cada período começa com 15 USDT e recebe o alvo da véspera. Taxa de 0,10% e slippage de 0,05% por lado. Sem lote mínimo ou arredondamento. As posições abertas usam o último fechamento. A contagem de vitórias considera apenas operações encerradas.

## Comparação das hipóteses

O número indica a janela da média simples. Todas exigem fechamento acima dela. RSI e duas quedas compram correções curtas. Falso rompimento exige recuperação da mínima anterior de dez dias em vela de alta. Retomada exige cruzar a EMA10 para cima. Canal exige fechamento acima da máxima prévia de 20 dias após pelo menos um fechamento abaixo da EMA10 nesse intervalo. As duas últimas saem ao perder a mínima anterior de dez dias ou pelo stop. BTC50 compra e mantém metade do capital em BTC.

Regra | Antes de 2025 | 2025 | 2026 | 2025–26 | Queda máxima recente | Vitórias / fechadas recentes
---|---:|---:|---:|---:|---:|---:
rsi_100 | +5,04% | +6,05% | +1,37% | +7,50% | -3,42% | 15/22
rsi_20 | +2,90% | +3,05% | +2,84% | +5,97% | -2,95% | 9/10
duas_quedas_20 | -27,65% | +4,32% | +0,69% | +5,04% | -8,54% | 20/29
duas_quedas_100 | +12,87% | +4,73% | +0,19% | +4,93% | -4,87% | 22/34
retomada_50 | +34,85% | -1,20% | +5,86% | +4,59% | -11,34% | 5/13
rsi_50 | +0,57% | +3,21% | +0,59% | +3,81% | -3,19% | 11/17
caixa | +0,00% | +0,00% | +0,00% | +0,00% | +0,00% | 0/0
retomada_20 | -2,26% | -9,91% | +9,85% | -0,96% | -18,69% | 6/17
duas_quedas_50 | -6,68% | +1,82% | -3,30% | -1,54% | -8,15% | 18/30
rsi_200 | +3,05% | +2,35% | -4,13% | -1,89% | -6,18% | 16/25
falso_rompimento_50 | -9,42% | -2,77% | +0,82% | -1,97% | -2,77% | 5/8
duas_quedas_200 | +14,83% | -2,99% | +0,28% | -2,72% | -9,47% | 24/40
canal_100 | +59,36% | -4,67% | +1,86% | -2,90% | -12,19% | 4/9
canal_20 | +55,74% | -4,67% | +1,65% | -3,10% | -15,99% | 4/11
canal_200 | +60,92% | -4,67% | +1,31% | -3,42% | -10,21% | 3/8
falso_rompimento_200 | -6,18% | -0,50% | -3,42% | -3,90% | -4,13% | 6/10
falso_rompimento_100 | -11,61% | -0,80% | -3,37% | -4,14% | -4,14% | 6/9
falso_rompimento_20 | -0,87% | -0,79% | -3,66% | -4,42% | -4,42% | 0/2
canal_50 | +61,16% | -4,67% | +0,20% | -4,49% | -16,54% | 4/11
v2 | +37,36% | -1,08% | -4,27% | -5,30% | -5,70% | 2/8
retomada_100 | +26,52% | -1,09% | -7,16% | -8,17% | -13,33% | 5/13
v1 | +15,82% | -5,03% | -7,68% | -12,32% | -14,32% | 2/10
retomada_200 | -2,18% | -14,73% | -8,41% | -21,90% | -25,30% | 6/17
btc50 | +101,64% | -3,24% | -21,96% | -23,74% | -37,41% | 0/0

## V3 por período e concentração

Modelo | Ativo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas
---|---|---|---|---:|---:|---:|---:
rsi_100 | BTC/USDT | 2021-07-20 a 2024-12-31 | base | +5,04% | -8,56% | 28/42 | 1
rsi_100 | BTC/USDT | 2025-01-01 a 2026-12-27 | base | +7,50% | -3,42% | 15/22 | 0
rsi_100 | BTC/USDT | 2025-01-01 a 2026-12-27 | sem_top2 | +4,04% | -3,43% | 13/20 | 0
rsi_100 | BTC/USDT | 2025-01-01 a 2026-12-27 | sem_top2_2x | +0,96% | -3,86% | 12/20 | 0
rsi_100 | BTC/USDT | 2025-01-01 a 2025-12-31 | base | +6,05% | -3,31% | 9/12 | 0
rsi_100 | BTC/USDT | 2026-01-01 a 2026-12-27 | base | +1,37% | -3,42% | 6/10 | 0
rsi_100 | BTC/USDT | 2021-07-20 a 2021-12-31 | base | +4,49% | -3,82% | 3/5 | 0
rsi_100 | BTC/USDT | 2022-01-01 a 2022-12-31 | base | -3,56% | -4,59% | 1/2 | 0
rsi_100 | BTC/USDT | 2023-01-01 a 2023-12-31 | base | +9,28% | -4,55% | 13/18 | 0
rsi_100 | BTC/USDT | 2024-01-01 a 2024-12-31 | base | -4,60% | -8,56% | 11/17 | 1
rsi_100 | BTC/USDT | 2021-07-20 a 2026-12-27 | custo1x | +13,01% | -8,56% | 43/64 | 0
rsi_100 | BTC/USDT | 2021-07-20 a 2024-12-31 | custo1x | +5,04% | -8,56% | 28/42 | 1
rsi_100 | BTC/USDT | 2021-07-20 a 2026-12-27 | custo2x | +2,65% | -9,66% | 40/64 | 0
rsi_100 | BTC/USDT | 2021-07-20 a 2024-12-31 | custo2x | -1,46% | -9,66% | 26/42 | 1

Sem top 2 exclui a posteriori os dois maiores ganhos percentuais encerrados e preserva as demais datas. É um teste de dependência, sem uso para escolher entradas.

## Sensibilidade a parâmetros e custos

Modelo | Ativo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas
---|---|---|---|---:|---:|---:|---:
sma100_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo1x | +7,50% | -3,42% | 15/22 | 0
sma100_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo2x | +4,01% | -3,71% | 14/22 | 0
sma80_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo1x | +6,34% | -3,42% | 15/21 | 0
sma80_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo2x | +3,03% | -4,21% | 14/21 | 0
sma120_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo1x | +5,70% | -3,42% | 16/24 | 0
sma120_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo2x | +1,95% | -4,07% | 15/24 | 0
sma100_rsi10 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo1x | +4,64% | -3,31% | 10/14 | 0
sma100_rsi10 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo2x | +2,46% | -3,46% | 9/14 | 0
sma100_rsi20 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo1x | -1,16% | -4,00% | 15/25 | 0
sma100_rsi20 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo2x | -4,81% | -5,70% | 14/25 | 0
sma20_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo1x | +5,97% | -2,95% | 9/10 | 0
sma20_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo2x | +4,39% | -3,19% | 8/10 | 0
sma50_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo1x | +3,81% | -3,19% | 11/17 | 0
sma50_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-27 | custo2x | +1,19% | -3,77% | 9/17 | 0

## Execução em horários comparáveis, UTC

Modelo | Ativo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas
---|---|---|---|---:|---:|---:|---:
sma100_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-26 | 0h_1x | +7,50% | -3,42% | 15/22 | 0
sma100_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-26 | 8h_1x | +8,26% | -3,79% | 16/22 | 0
sma100_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-26 | 0h_2x | +4,01% | -3,71% | 14/22 | 0
sma100_rsi15 | BTC/USDT | 2025-01-01 a 2026-12-26 | 8h_2x | +4,74% | -4,08% | 15/22 | 0

## Mesma regra em cada ativo separadamente

Modelo | Ativo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas
---|---|---|---|---:|---:|---:|---:
rsi_100 | BTC/USDT | 2025-01-01 a 2026-12-27 | base | +7,50% | -3,42% | 15/22 | 0
rsi_100 | ETH/USDT | 2025-01-01 a 2026-12-27 | base | +5,32% | -4,80% | 11/18 | 0
rsi_100 | SOL/USDT | 2025-01-01 a 2026-12-27 | base | -11,94% | -12,51% | 4/14 | 0
rsi_100 | BNB/USDT | 2025-01-01 a 2026-12-27 | base | +14,67% | -9,63% | 14/22 | 0

## Leituras e limites

- [Liu e Tsyvinski](https://www.nber.org/papers/w24877) estudam persistência dos retornos em cripto. A média longa é uma adaptação local.
- [RSI de dois períodos](https://tradingmarkets.com/recent/how_i_apply_connors_rsi_2__to_trading_pullbacks-640342) apresenta uma aplicação em ações. Os parâmetros da v3 foram avaliados aqui em BTC.
- [Reversão, momentum e liquidez](https://www.sciencedirect.com/science/article/pii/S1057521921002349) motiva testar a transferência entre ativos. Não há simulação de profundidade do livro.
- [Hudson e Urquhart](https://link.springer.com/article/10.1007/s10479-019-03357-1) mostram o risco de regras técnicas perderem poder preditivo no BTC fora da amostra.

[Resumo completo](summary.csv) · [Operações recentes](trades.csv) · [Sinais diários](signals.csv) · [Patrimônio](equity.csv)
