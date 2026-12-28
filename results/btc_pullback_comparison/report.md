# Comparativo BTC Pullback: 15m vs 1h (Sensibilidade Maker / Taker)

Período avaliado: **2025-01-01** a **2026-12-27** (UTC) · Capital simulado: **1000 USDT** · Ativo: BTC/USDT Spot.

> Nota de decisão de curtíssimo prazo: o rompimento taker em 15m (`results/donchian_15m_btc/`) **não é promovido** (retorno -88,44% a -98,28%).
> Este relatório avalia se o pullback estruturado em 15m ou 1h sobrevive aos custos reais de Spot (maker vs taker e estresse 2x).

## Período Total (2025-01-01 a 2026-12-27)

| Setup | Cenário | Custo ida+volta | Trades | Retorno | DD máx. | Profit factor | Acerto | Expectativa (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 15m | maker_zero | 0,000% | 134 | 4,95% | -4,46% | 1,126 | 39,55% | 0,077R |
| 15m | maker_realista | 0,060% | 135 | -1,48% | -5,43% | 0,961 | 38,52% | -0,018R |
| 15m | taker_bnb | 0,190% | 135 | -11,15% | -12,78% | 0,696 | 37,78% | -0,172R |
| 15m | taker_padrao | 0,240% | 135 | -14,03% | -15,05% | 0,613 | 36,30% | -0,222R |
| 15m | estresse_2x | 0,480% | 135 | -22,78% | -23,29% | 0,346 | 32,59% | -0,381R |
| 1h | maker_zero | 0,000% | 128 | -4,21% | -13,89% | 0,889 | 35,16% | -0,063R |
| 1h | maker_realista | 0,060% | 128 | -7,45% | -15,19% | 0,800 | 33,59% | -0,118R |
| 1h | taker_bnb | 0,190% | 128 | -12,77% | -17,75% | 0,649 | 32,81% | -0,211R |
| 1h | taker_padrao | 0,240% | 128 | -14,58% | -18,66% | 0,597 | 31,25% | -0,244R |
| 1h | estresse_2x | 0,480% | 128 | -21,65% | -23,60% | 0,390 | 28,91% | -0,379R |

## Últimos 30% da Amostra (fora da primeira janela)

| Setup | Cenário | Trades | Retorno | DD máx. | Profit factor | Acerto | Expectativa (R) |
|---|---|---:|---:|---:|---:|---:|---:|
| 15m | maker_zero | 28 | 0,18% | -4,02% | 1,023 | 39,29% | 0,017R |
| 15m | maker_realista | 28 | -1,06% | -4,33% | 0,865 | 35,71% | -0,072R |
| 15m | taker_bnb | 28 | -3,21% | -5,27% | 0,600 | 35,71% | -0,231R |
| 15m | taker_padrao | 28 | -3,83% | -5,56% | 0,525 | 32,14% | -0,277R |
| 15m | estresse_2x | 28 | -5,76% | -6,50% | 0,300 | 28,57% | -0,422R |
| 1h | maker_zero | 28 | -0,24% | -2,84% | 0,971 | 35,71% | -0,013R |
| 1h | maker_realista | 28 | -1,00% | -3,16% | 0,876 | 35,71% | -0,069R |
| 1h | taker_bnb | 28 | -2,47% | -4,21% | 0,694 | 35,71% | -0,176R |
| 1h | taker_padrao | 28 | -2,97% | -4,58% | 0,633 | 32,14% | -0,213R |
| 1h | estresse_2x | 28 | -4,69% | -5,91% | 0,424 | 32,14% | -0,341R |

## Critério mínimo de promoção

- Lucro líquido positivo após custos padrão e sob estresse 2x;
- Profit factor >= 1,25 e expectativa positiva em pelo menos 100 trades fora da amostra;
- Ressalva de execução maker: ordem limitada pode não ser preenchida e tende a sofrer seleção adversa quando o mercado vai contra.
