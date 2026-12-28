# Reversão antecipada de BTC · comparação histórica

A v2 combina limite de queda e saída por invalidação. Foi escolhida em 2021–2024 antes de comparar as variantes em 2025–2026. O histórico recente da v1 já era conhecido. A comparação é exploratória.

![Patrimônio e retornos anuais das duas versões](comparison.png)

A v2 aparece como combinada nas tabelas. Aceita queda de 15% a 30% e encerra se o fechamento voltar ao nível rompido ou abaixo dele, ou se no terceiro dia não superar o fechamento do sinal. As variantes queda_moderada e invalidacao isolam essas mudanças. A variante recuperacao_ema exige retomada da EMA10 e rompimento da máxima da véspera, com invalidação e sem limite superior de queda.

Os valores de retorno e queda máxima estão em %. Cada recorte reinicia com 15 USDT e aplica o alvo da véspera na abertura. As posições em aberto são marcadas a mercado. Vitórias contam somente operações fechadas.

A entrada usa 50% do capital. BTC50 compra com metade do capital e mantém. Caixa rende zero. Custos de 0,10% de taxa e 0,05% de slippage por lado. Sem arredondamento de lotes ou mínimo de ordem.

## Participação no mercado

- V1 desde 2025 · 7,44% dos dias com BTC e exposição média de 3,75% do patrimônio
- V2 desde 2025 · 4,41% dos dias com BTC e exposição média de 2,24% do patrimônio

Menos dias em posição também reduzem o risco. O teste não separa completamente esse efeito da qualidade das entradas.

## Avaliação recente

Modelo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Capital final
---|---|---|---:|---:|---:|---:|---:
v1 | 2025-01-01 a 2026-12-27 | base | -12,32 | -14,32 | 2/10 | 1 | 13,15
invalidacao | 2025-01-01 a 2026-12-27 | base | -10,97 | -11,34 | 2/12 | 0 | 13,35
queda_moderada | 2025-01-01 a 2026-12-27 | base | -5,88 | -6,23 | 2/7 | 0 | 14,12
combinada | 2025-01-01 a 2026-12-27 | base | -5,30 | -5,70 | 2/8 | 0 | 14,21
recuperacao_ema | 2025-01-01 a 2026-12-27 | base | -4,46 | -7,51 | 3/11 | 1 | 14,33
caixa | 2025-01-01 a 2026-12-27 | base | +0,00 | 0,00 | 0/0 | 0 | 15,00
btc50 | 2025-01-01 a 2026-12-27 | base | -23,74 | -37,41 | 0/0 | 1 | 11,44
btc100 | 2025-01-01 a 2026-12-27 | base | -47,41 | -65,44 | 0/0 | 1 | 7,89

## Desenvolvimento

Modelo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Capital final
---|---|---|---:|---:|---:|---:|---:
v1 | 2021-03-12 a 2024-12-31 | base | +2,43 | -21,15 | 11/27 | 0 | 15,36
invalidacao | 2021-03-12 a 2024-12-31 | base | +16,27 | -16,77 | 10/29 | 0 | 17,44
queda_moderada | 2021-03-12 a 2024-12-31 | base | +21,01 | -10,80 | 10/21 | 0 | 18,15
combinada | 2021-03-12 a 2024-12-31 | base | +29,29 | -8,79 | 9/23 | 0 | 19,39
recuperacao_ema | 2021-03-12 a 2024-12-31 | base | +17,96 | -12,65 | 8/27 | 0 | 17,69
caixa | 2021-03-12 a 2024-12-31 | base | +0,00 | 0,00 | 0/0 | 0 | 15,00
btc50 | 2021-03-12 a 2024-12-31 | base | +30,91 | -41,33 | 0/0 | 1 | 19,64
btc100 | 2021-03-12 a 2024-12-31 | base | +61,73 | -76,63 | 0/0 | 1 | 24,26

## Série contínua

Modelo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Capital final
---|---|---|---:|---:|---:|---:|---:
v1 | 2021-03-12 a 2026-12-27 | base | -10,19 | -21,15 | 13/37 | 1 | 13,47
invalidacao | 2021-03-12 a 2026-12-27 | base | +3,52 | -16,77 | 12/41 | 0 | 15,53
queda_moderada | 2021-03-12 a 2026-12-27 | base | +13,90 | -11,94 | 12/28 | 0 | 17,08
combinada | 2021-03-12 a 2026-12-27 | base | +22,44 | -10,76 | 11/31 | 0 | 18,37
recuperacao_ema | 2021-03-12 a 2026-12-27 | base | +12,70 | -14,38 | 11/38 | 1 | 16,90
caixa | 2021-03-12 a 2026-12-27 | base | +0,00 | 0,00 | 0/0 | 0 | 15,00
btc50 | 2021-03-12 a 2026-12-27 | base | -7,42 | -44,74 | 0/0 | 1 | 13,89
btc100 | 2021-03-12 a 2026-12-27 | base | -14,82 | -76,63 | 0/0 | 1 | 12,78

## Concentração da v2 sem as duas melhores operações encerradas

Modelo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Capital final
---|---|---|---:|---:|---:|---:|---:
combinada | 2021-03-12 a 2026-12-27 | sem_duas_melhores | -3,61 | -10,76 | 9/29 | 0 | 14,46

Diagnóstico feito a posteriori. Retira as duas maiores altas percentuais entre as operações fechadas e mantém as demais datas. Não é uma regra de negociação.

## Anos isolados

Modelo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Capital final
---|---|---|---:|---:|---:|---:|---:
v1 | 2021-03-12 a 2021-12-31 | base | +6,62 | -14,04 | 2/5 | 0 | 15,99
btc50 | 2021-03-12 a 2021-12-31 | base | -10,08 | -27,86 | 0/0 | 1 | 13,49
btc100 | 2021-03-12 a 2021-12-31 | base | -20,12 | -53,14 | 0/0 | 1 | 11,98
combinada | 2021-03-12 a 2021-12-31 | base | +12,37 | -6,29 | 2/5 | 0 | 16,86
btc50 | 2022-01-01 a 2022-12-31 | base | -32,18 | -34,03 | 0/0 | 1 | 10,17
combinada | 2022-01-01 a 2022-12-31 | base | -2,67 | -8,67 | 2/7 | 0 | 14,60
btc100 | 2022-01-01 a 2022-12-31 | base | -64,26 | -66,93 | 0/0 | 1 | 5,36
v1 | 2022-01-01 a 2022-12-31 | base | -18,45 | -21,05 | 3/12 | 0 | 12,23
combinada | 2023-01-01 a 2023-12-31 | base | +18,85 | -5,25 | 3/5 | 0 | 17,83
v1 | 2023-01-01 a 2023-12-31 | base | +18,85 | -5,25 | 3/5 | 0 | 17,83
btc50 | 2023-01-01 a 2023-12-31 | base | +77,73 | -13,12 | 0/0 | 1 | 26,66
btc100 | 2023-01-01 a 2023-12-31 | base | +155,23 | -20,00 | 0/0 | 1 | 38,29
v1 | 2024-01-01 a 2024-12-31 | base | -0,88 | -5,64 | 3/5 | 0 | 14,87
btc50 | 2024-01-01 a 2024-12-31 | base | +60,58 | -16,57 | 0/0 | 1 | 24,09
btc100 | 2024-01-01 a 2024-12-31 | base | +120,97 | -26,15 | 0/0 | 1 | 33,15
combinada | 2024-01-01 a 2024-12-31 | base | -0,54 | -5,32 | 2/6 | 0 | 14,92
v1 | 2025-01-01 a 2025-12-31 | base | -5,03 | -6,23 | 1/4 | 0 | 14,25
combinada | 2025-01-01 a 2025-12-31 | base | -1,08 | -4,61 | 1/3 | 0 | 14,84
btc100 | 2025-01-01 a 2025-12-31 | base | -6,48 | -32,02 | 0/0 | 1 | 14,03
btc50 | 2025-01-01 a 2025-12-31 | base | -3,24 | -18,30 | 0/0 | 1 | 14,51
combinada | 2026-01-01 a 2026-12-27 | base | -4,27 | -4,27 | 1/5 | 0 | 14,36
v1 | 2026-01-01 a 2026-12-27 | base | -7,68 | -9,78 | 1/6 | 1 | 13,85
btc50 | 2026-01-01 a 2026-12-27 | base | -21,96 | -29,20 | 0/0 | 1 | 11,71
btc100 | 2026-01-01 a 2026-12-27 | base | -43,86 | -55,57 | 0/0 | 1 | 8,42

## Custos dobrados

Modelo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Capital final
---|---|---|---:|---:|---:|---:|---:
v1 | 2021-03-12 a 2024-12-31 | custos2x | -1,64 | -22,56 | 10/27 | 0 | 14,75
v1 | 2025-01-01 a 2026-12-27 | custos2x | -13,69 | -15,66 | 2/10 | 1 | 12,95
v1 | 2021-03-12 a 2026-12-27 | custos2x | -15,11 | -24,06 | 12/37 | 1 | 12,73
combinada | 2021-03-12 a 2024-12-31 | custos2x | +24,89 | -9,61 | 8/23 | 0 | 18,73
combinada | 2025-01-01 a 2026-12-27 | custos2x | -6,43 | -6,48 | 2/8 | 0 | 14,04
combinada | 2021-03-12 a 2026-12-27 | custos2x | +16,86 | -12,95 | 10/31 | 0 | 17,53

## Execução na abertura ou oito horas depois, em UTC

Modelo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Capital final
---|---|---|---:|---:|---:|---:|---:
v1 | 2025-01-01 a 2026-12-26 | 00UTC | -12,27 | -14,32 | 2/10 | 1 | 13,16
v1 | 2025-01-01 a 2026-12-26 | 08UTC | -11,25 | -13,34 | 2/10 | 1 | 13,31
combinada | 2025-01-01 a 2026-12-26 | 00UTC | -5,30 | -5,70 | 2/8 | 0 | 14,21
combinada | 2025-01-01 a 2026-12-26 | 08UTC | -4,36 | -5,11 | 3/8 | 0 | 14,35
btc50 | 2025-01-01 a 2026-12-26 | 00UTC | -23,71 | -37,41 | 0/0 | 1 | 11,44
btc50 | 2025-01-01 a 2026-12-26 | 08UTC | -23,74 | -37,39 | 0/0 | 1 | 11,44
btc100 | 2025-01-01 a 2026-12-26 | 00UTC | -47,35 | -65,44 | 0/0 | 1 | 7,90
btc100 | 2025-01-01 a 2026-12-26 | 08UTC | -47,41 | -65,44 | 0/0 | 1 | 7,89

## Sensibilidade da v2 ao limite de queda e ao prazo de progresso

Modelo | Período | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Abertas | Capital final
---|---|---|---:|---:|---:|---:|---:
combinada | 2021-03-12 a 2024-12-31 | limite25%_3d | +26,78 | -6,80 | 8/19 | 0 | 19,02
combinada | 2025-01-01 a 2026-12-27 | limite25%_3d | -4,79 | -5,19 | 1/6 | 0 | 14,28
combinada | 2021-03-12 a 2024-12-31 | limite35%_3d | +28,16 | -9,97 | 9/25 | 0 | 19,22
combinada | 2025-01-01 a 2026-12-27 | limite35%_3d | -9,93 | -10,31 | 2/11 | 0 | 13,51
combinada | 2021-03-12 a 2024-12-31 | limite30%_2d | +21,15 | -9,25 | 9/23 | 0 | 18,17
combinada | 2025-01-01 a 2026-12-27 | limite30%_2d | -4,60 | -5,01 | 2/8 | 0 | 14,31
combinada | 2021-03-12 a 2024-12-31 | limite30%_4d | +20,37 | -9,13 | 10/22 | 0 | 18,06
combinada | 2025-01-01 a 2026-12-27 | limite30%_4d | -5,30 | -5,70 | 2/8 | 0 | 14,21

O teste de atraso usa a abertura das 08h UTC nas compras e vendas, sem mudar a vela de decisão. Não estima a execução intradiária do stop. O modelo avalia saídas somente ao fechamento.

Arquivos de apoio · [Resumo](summary.csv) · [Operações contínuas](trades.csv) · [Patrimônio diário](equity.csv) · [Sinais da v2](signals_v2.csv)
