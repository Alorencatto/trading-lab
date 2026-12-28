# Reversão antecipada · V3 e V4

Simulação spot local. O histórico de 2025–2026 já foi usado na escolha da V3 e na pesquisa da V4. Os números são exploratórios.

![Patrimônio e queda desde o pico](comparison.png)

Ambas entram com 50% do patrimônio depois de um fechamento acima da SMA100 com RSI de dois dias abaixo de 15. Saem no fechamento acima da SMA5, no stop móvel de 2,5 ATR14 avaliado no fechamento ou no quinto dia. A ordem simulada usa a abertura seguinte, com 0,10% de taxa e 0,05% de slippage por ponta. O teste principal não arredonda lotes nem impõe mínimo de ordem.

A V3 opera BTC. A V4 exige dois de BTC, ETH e BNB acima das respectivas SMA100. O candidato deve estar entre os dois maiores retornos de 30 dias e ter volume entre 0,5 e 1,5 vez a mediana dos 20 dias anteriores. O ativo elegível com o maior retorno vence. Sem troca de ativo durante a posição.

A variante V4 20d mantém todos os filtros, mas compara os retornos de 20 dias. Ganhou destaque após examinar a sensibilidade a 20 e 40 dias. A escolha é retrospectiva e não altera a V4 padrão do radar.

Cada recorte reinicia em 15 USDT e recebe o alvo da véspera. Os anos não devem ser somados. Operações em aberto são marcadas ao último fechamento e ficam fora da contagem de vitórias.

## Períodos completos

Versão | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Dias com posição | USDT finais
---|---|---|---:|---:|---:|---:|---:|---:
V3 | 2021-07-20 a 2024-12-31 | base | 5,04% | -8,56% | 28/42 | 1 | 10,23% | 15.76
V4 | 2021-07-20 a 2024-12-31 | base | -1,10% | -16,23% | 26/41 | 1 | 10,07% | 14.83
V4 20d | 2021-07-20 a 2024-12-31 | base | 1,17% | -13,47% | 25/38 | 1 | 8,88% | 15.18
V3 | 2025-01-01 a 2026-12-27 | base | 7,50% | -3,42% | 15/22 | 0 | 9,23% | 16.13
V4 | 2025-01-01 a 2026-12-27 | base | 5,86% | -8,70% | 16/21 | 0 | 7,99% | 15.88
V4 20d | 2025-01-01 a 2026-12-27 | base | 10,33% | -4,26% | 16/22 | 0 | 8,40% | 16.55
V3 | 2021-07-20 a 2026-12-27 | base | 13,01% | -8,56% | 43/64 | 0 | 9,86% | 16.95
V4 | 2021-07-20 a 2026-12-27 | base | 4,78% | -16,23% | 42/62 | 0 | 9,31% | 15.72
V4 20d | 2021-07-20 a 2026-12-27 | base | 11,71% | -13,47% | 41/60 | 0 | 8,71% | 16.76

## Por ano

Versão | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Dias com posição | USDT finais
---|---|---|---:|---:|---:|---:|---:|---:
V3 | 2021-07-20 a 2021-12-31 | base | 4,49% | -3,82% | 3/5 | 0 | 9,70% | 15.67
V4 | 2021-07-20 a 2021-12-31 | base | 0,00% | -9,43% | 3/6 | 0 | 9,09% | 15.00
V4 20d | 2021-07-20 a 2021-12-31 | base | -0,17% | -9,43% | 3/6 | 0 | 9,09% | 14.97
V3 | 2022-01-01 a 2022-12-31 | base | -3,56% | -4,59% | 1/2 | 0 | 2,19% | 14.47
V4 | 2022-01-01 a 2022-12-31 | base | -7,23% | -9,99% | 3/5 | 0 | 5,48% | 13.92
V4 20d | 2022-01-01 a 2022-12-31 | base | -2,90% | -6,43% | 2/3 | 0 | 3,01% | 14.56
V3 | 2023-01-01 a 2023-12-31 | base | 9,28% | -4,55% | 13/18 | 0 | 13,97% | 16.39
V4 | 2023-01-01 a 2023-12-31 | base | 14,24% | -1,89% | 12/15 | 0 | 11,23% | 17.14
V4 20d | 2023-01-01 a 2023-12-31 | base | 9,11% | -3,79% | 11/15 | 0 | 10,68% | 16.37
V3 | 2024-01-01 a 2024-12-31 | base | -4,60% | -8,56% | 11/17 | 1 | 14,75% | 14.31
V4 | 2024-01-01 a 2024-12-31 | base | -6,69% | -12,91% | 8/15 | 1 | 13,93% | 14.00
V4 20d | 2024-01-01 a 2024-12-31 | base | -4,35% | -13,47% | 9/14 | 1 | 12,84% | 14.35
V3 | 2025-01-01 a 2025-12-31 | base | 6,05% | -3,31% | 9/12 | 0 | 9,59% | 15.91
V4 | 2025-01-01 a 2025-12-31 | base | 4,82% | -8,70% | 10/12 | 0 | 8,77% | 15.72
V4 20d | 2025-01-01 a 2025-12-31 | base | 8,29% | -4,26% | 9/12 | 0 | 8,49% | 16.24
V3 | 2026-01-01 a 2026-12-27 | base | 1,37% | -3,42% | 6/10 | 0 | 8,86% | 15.21
V4 | 2026-01-01 a 2026-12-27 | base | 1,00% | -3,42% | 6/9 | 0 | 7,20% | 15.15
V4 20d | 2026-01-01 a 2026-12-27 | base | 1,88% | -3,42% | 7/10 | 0 | 8,31% | 15.28

## Robustez

Versão | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Dias com posição | USDT finais
---|---|---|---:|---:|---:|---:|---:|---:
V3 | 2025-01-01 a 2025-12-31 | Custos 2× | 4,15% | -3,46% | 9/12 | 0 | 9,59% | 15.62
V4 | 2025-01-01 a 2025-12-31 | Custos 2× | 2,94% | -8,98% | 10/12 | 0 | 8,77% | 15.44
V4 20d | 2025-01-01 a 2025-12-31 | Custos 2× | 6,35% | -4,41% | 9/12 | 0 | 8,49% | 15.95
V3 | 2026-01-01 a 2026-12-27 | Custos 2× | -0,14% | -3,71% | 5/10 | 0 | 8,86% | 14.98
V4 | 2026-01-01 a 2026-12-27 | Custos 2× | -0,36% | -3,82% | 5/9 | 0 | 7,20% | 14.95
V4 20d | 2026-01-01 a 2026-12-27 | Custos 2× | 0,36% | -3,82% | 6/10 | 0 | 8,31% | 15.05
V3 | 2021-07-20 a 2024-12-31 | Custos 2× | -1,46% | -9,66% | 26/42 | 1 | 10,23% | 14.78
V4 | 2021-07-20 a 2024-12-31 | Custos 2× | -7,08% | -16,92% | 25/41 | 1 | 10,07% | 13.94
V4 20d | 2021-07-20 a 2024-12-31 | Custos 2× | -4,51% | -15,68% | 25/38 | 1 | 8,88% | 14.32
V3 | 2025-01-01 a 2026-12-26 | 00h UTC | 7,50% | -3,42% | 15/22 | 0 | 9,24% | 16.13
V4 | 2025-01-01 a 2026-12-26 | 00h UTC | 5,86% | -8,70% | 16/21 | 0 | 8,00% | 15.88
V4 20d | 2025-01-01 a 2026-12-26 | 00h UTC | 10,33% | -4,26% | 16/22 | 0 | 8,41% | 16.55
V3 | 2025-01-01 a 2026-12-26 | 08h UTC | 8,26% | -3,79% | 16/22 | 0 | 9,24% | 16.24
V4 | 2025-01-01 a 2026-12-26 | 08h UTC | 1,32% | -8,24% | 13/21 | 0 | 8,00% | 15.20
V4 20d | 2025-01-01 a 2026-12-26 | 08h UTC | 5,60% | -3,79% | 15/22 | 0 | 8,41% | 15.84
V3 | 2025-01-01 a 2026-12-27 | Custos 2× | 4,01% | -3,71% | 14/22 | 0 | 9,23% | 15.60
V4 | 2025-01-01 a 2026-12-27 | Custos 2× | 2,57% | -8,98% | 15/21 | 0 | 7,99% | 15.39
V4 20d | 2025-01-01 a 2026-12-27 | Custos 2× | 6,74% | -4,41% | 15/22 | 0 | 8,40% | 16.01
V4 | 2025-01-01 a 2026-12-27 | Força em 40 dias | 5,24% | -8,70% | 16/22 | 0 | 8,68% | 15.79
V3 | 2025-01-01 a 2026-12-27 | Sem os dois maiores ganhos | 4,04% | -3,43% | 13/20 | 0 | 8,68% | 15.61
V4 | 2025-01-01 a 2026-12-27 | Sem os dois maiores ganhos | 0,59% | -8,70% | 14/19 | 0 | 7,58% | 15.09
V4 20d | 2025-01-01 a 2026-12-27 | Sem os dois maiores ganhos | 5,14% | -4,26% | 14/20 | 0 | 7,99% | 15.77
V3 | 2025-01-01 a 2026-12-27 | Sem os dois maiores ganhos e custos 2× | 0,96% | -3,86% | 12/20 | 0 | 8,68% | 15.14
V4 | 2025-01-01 a 2026-12-27 | Sem os dois maiores ganhos e custos 2× | -2,24% | -8,98% | 13/19 | 0 | 7,58% | 14.66
V4 20d | 2025-01-01 a 2026-12-27 | Sem os dois maiores ganhos e custos 2× | 2,02% | -4,41% | 13/20 | 0 | 7,99% | 15.30
V3 | 2021-07-20 a 2026-12-27 | Custos 2× | 2,65% | -9,66% | 40/64 | 0 | 9,86% | 15.40
V4 | 2021-07-20 a 2026-12-27 | Custos 2× | -4,55% | -17,86% | 40/62 | 0 | 9,31% | 14.32
V4 20d | 2021-07-20 a 2026-12-27 | Custos 2× | 2,08% | -15,68% | 40/60 | 0 | 8,71% | 15.31

O teste de concentração remove a posteriori as duas melhores operações encerradas por retorno percentual, sem alterar as demais datas. O teste de atraso usa aberturas de velas de quatro horas no último período comum aos três ativos.

## Resultado por ativo em 2025–2026

Versão | Ativo | Fechadas | Vitórias | Lucro líquido em USDT
---|---|---:|---:|---:
V3 | BTC/USDT | 22 | 15 | +1.1255
V4 | BNB/USDT | 3 | 1 | -0.1671
V4 | BTC/USDT | 10 | 8 | +0.5215
V4 | ETH/USDT | 8 | 7 | +0.5252
V4 20d | BNB/USDT | 5 | 3 | -0.0131
V4 20d | BTC/USDT | 13 | 10 | +0.9748
V4 20d | ETH/USDT | 4 | 3 | +0.5876

## Efeito dos filtros nos três ativos

Versão | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Dias com posição | USDT finais
---|---|---|---:|---:|---:|---:|---:|---:
Filtros | 2021-07-20 a 2024-12-31 | Sem filtros adicionais | -5,26% | -27,56% | 49/69 | 1 | 16,89% | 14.21
Filtros | 2021-07-20 a 2024-12-31 | forca | -8,44% | -18,83% | 36/54 | 1 | 12,85% | 13.73
Filtros | 2021-07-20 a 2024-12-31 | regime | 2,61% | -19,99% | 40/57 | 1 | 14,20% | 15.39
Filtros | 2021-07-20 a 2024-12-31 | volume | 10,48% | -14,64% | 42/59 | 1 | 13,80% | 16.57
Filtros | 2021-07-20 a 2024-12-31 | forca + regime | -6,21% | -18,10% | 27/42 | 1 | 10,39% | 14.07
Filtros | 2021-07-20 a 2024-12-31 | forca + volume | 0,44% | -15,32% | 30/47 | 1 | 11,58% | 15.07
Filtros | 2021-07-20 a 2024-12-31 | regime + volume | 12,89% | -15,53% | 38/53 | 1 | 12,21% | 16.93
Filtros | 2021-07-20 a 2024-12-31 | forca + regime + volume | -1,10% | -16,23% | 26/41 | 1 | 10,07% | 14.83
Filtros | 2025-01-01 a 2026-12-27 | Sem filtros adicionais | -2,88% | -8,43% | 18/33 | 0 | 15,15% | 14.57
Filtros | 2025-01-01 a 2026-12-27 | forca | 10,28% | -8,70% | 20/29 | 0 | 12,12% | 16.54
Filtros | 2025-01-01 a 2026-12-27 | regime | -4,36% | -7,48% | 16/28 | 0 | 12,67% | 14.35
Filtros | 2025-01-01 a 2026-12-27 | volume | -8,35% | -11,73% | 16/28 | 0 | 12,81% | 13.75
Filtros | 2025-01-01 a 2026-12-27 | forca + regime | 8,61% | -8,70% | 18/24 | 0 | 9,64% | 16.29
Filtros | 2025-01-01 a 2026-12-27 | forca + volume | -2,13% | -9,15% | 16/24 | 0 | 10,06% | 14.68
Filtros | 2025-01-01 a 2026-12-27 | regime + volume | -0,87% | -7,11% | 16/25 | 0 | 10,74% | 14.87
Filtros | 2025-01-01 a 2026-12-27 | forca + regime + volume | 5,86% | -8,70% | 16/21 | 0 | 7,99% | 15.88

Sem força relativa, o desempate privilegia o RSI mais baixo. Sem filtros adicionais, permanecem a SMA100 e o RSI de cada ativo. Estes cenários servem para avaliar os filtros e não integram o consenso.

[Resumo CSV](summary.csv) · [Operações recentes](trades.csv) · [Sinais V4](signals.csv) · [Sinais V4 20d](signals_20d.csv) · [Patrimônio](equity.csv)
