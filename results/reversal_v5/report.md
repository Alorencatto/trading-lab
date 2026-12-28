> **[ARQUIVADO COMO EXPERIMENTO]** A versão V5 ficou atrás da V3 e da V4 no histórico completo (2021-07-20 a 2026-12-27: V5 +3,27% vs V3 +12,19% e V4 +11,32%) e ficou negativa com atraso às 08h UTC + custos 2x (-0,54%). O estudo é mantido aqui apenas como referência histórica de pesquisa.

# V5 · combinação adaptativa de V3 e V4 20d

Simulação local de 15 USDT. Cada recorte começa em caixa e aceita apenas sinais novos. A exposição inicial nunca supera 50%. A comparação inclui os mesmos lotes e mínimo de ordem em todos os modelos. As versões anteriores admitiam alvos já abertos no começo do período.

![Patrimônio e exposição](comparison.png)

Se os três ativos estiverem acima das médias de 100 dias, um conflito de entradas favorece V4 20d. Nos demais casos, prevalece V3. A V5 segue a saída do modelo escolhido e não abre uma segunda posição. Se o primeiro candidato não atingir o mínimo, verifica o segundo.

O tamanho respeita o teto de 50%, a meta anual dividida pela volatilidade de 20 dias e um orçamento de 6% para a perda média na cauda de 1%. Quando o Z-Score de 20 dias supera −0,5 ou é indefinido, aplica-se um desconto de 20%. Mínimo de 5 USDT e passos hipotéticos de 0,00001 BTC, 0,0001 ETH e 0,001 BNB.

As regras foram desenvolvidas com acesso ao histórico. A validação cronológica separa a calibração anual dos dados futuros, mas não elimina o viés de pesquisa. Nenhuma ordem foi enviada.

## Período recente e efeito dos componentes

Modelo | Janela | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Bloqueios | Saldo USDT
---|---|---|---:|---:|---:|---:|---:
V3 | 2025-01-01 a 2026-12-27 | base | 6,87% | -3,21% | 14/21 | 0 | 16,03
V4 20d | 2025-01-01 a 2026-12-27 | base | 9,37% | -4,25% | 15/21 | 0 | 16,40
V5 | 2025-01-01 a 2026-12-27 | base | 4,83% | -2,93% | 16/23 | 1 | 15,73
fixo | 2025-01-01 a 2026-12-27 | base | 7,00% | -4,21% | 17/24 | 0 | 16,05
sem_z | 2025-01-01 a 2026-12-27 | base | 6,01% | -3,65% | 16/23 | 1 | 15,90

Fixo combina os modelos com 50% por entrada. Sem Z usa o tamanho ajustado a risco. V5 também reduz o tamanho em 20% quando a correção é fraca ou o Z-Score não está disponível.

Correlação entre retornos diários da V3 e V4 20d, incluindo dias em caixa, de 0,593. Os sinais coincidentes em BTC viram uma única posição.

## Custos e execução atrasada

Modelo | Janela | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Bloqueios | Saldo USDT
---|---|---|---:|---:|---:|---:|---:
V3 | 2025-01-01 a 2026-12-26 | 00h UTC | 6,87% | -3,21% | 14/21 | 0 | 16,03
V4 20d | 2025-01-01 a 2026-12-26 | 00h UTC | 9,37% | -4,25% | 15/21 | 0 | 16,40
V5 | 2025-01-01 a 2026-12-26 | 00h UTC | 4,83% | -2,93% | 16/23 | 1 | 15,73
V3 | 2025-01-01 a 2026-12-26 | 08h UTC | 6,67% | -3,75% | 15/21 | 0 | 16,00
V4 20d | 2025-01-01 a 2026-12-26 | 08h UTC | 4,60% | -3,59% | 14/21 | 0 | 15,69
V5 | 2025-01-01 a 2026-12-26 | 08h UTC | 2,42% | -3,34% | 14/23 | 1 | 15,36
V3 | 2025-01-01 a 2026-12-26 | 08h e custos 2× | 3,93% | -3,77% | 14/21 | 0 | 15,59
V4 20d | 2025-01-01 a 2026-12-26 | 08h e custos 2× | 1,35% | -3,84% | 13/21 | 0 | 15,20
V5 | 2025-01-01 a 2026-12-26 | 08h e custos 2× | -0,54% | -3,64% | 13/23 | 1 | 14,92
V3 | 2025-01-01 a 2026-12-27 | custos 2× | 3,67% | -3,43% | 13/21 | 0 | 15,55
V4 20d | 2025-01-01 a 2026-12-27 | custos 2× | 6,17% | -4,24% | 14/21 | 0 | 15,93
V5 | 2025-01-01 a 2026-12-27 | custos 2× | 1,90% | -3,29% | 15/23 | 1 | 15,29

As simulações às 08h UTC usam preços de abertura de velas de quatro horas até a última data comum. Slippage de 0,05% e taxa de 0,10% por lado no cenário base.

## Atribuição da V5 desde 2025

Cada agrupamento explica o mesmo resultado. Não somar grupos diferentes. Bruto é a variação do preço sem custos. Líquido deduz taxas e slippage. Posições abertas ficam marcadas ao último fechamento.

Grupo | Categoria | Quantidade | Bruto | Taxas | Slippage | Líquido (USDT)
---|---|---:|---:|---:|---:|---:
asset | BNB/USDT | 5 | 0,1020 | 0,0702 | 0,0351 | -0,0033
asset | BTC/USDT | 17 | 1,0413 | 0,2193 | 0,1097 | 0,7123
asset | ETH/USDT | 1 | 0,0316 | 0,0104 | 0,0052 | 0,0161
source | Ambos | 11 | 0,8846 | 0,1416 | 0,0708 | 0,6723
source | V3 | 6 | 0,1567 | 0,0778 | 0,0389 | 0,0400
source | V4 20d | 6 | 0,1337 | 0,0806 | 0,0403 | 0,0127
reason | Saída · média | 19 | 1,7537 | 0,2414 | 0,1207 | 1,3915
reason | Saída · prazo | 4 | -0,5787 | 0,0586 | 0,0293 | -0,6665

## Seleção de ativo e momento de execução

Se cada posição tivesse usado BTC com o mesmo nocional e nas mesmas datas, o resultado bruto seria 1,2355 USDT. O efeito da escolha dos ativos foi de -0,0605 USDT. Após taxas e slippage, o resultado foi 0,7250 USDT.

Em 23 saídas com dados no dia seguinte, o efeito bruto de aguardar outra abertura seria de -0,7161 USDT. É um diagnóstico isolado, sem restrições de capital entre operações. Não somar ao resultado. O [detalhe por operação](timing.csv) inclui também a diferença entre o fechamento do sinal e a abertura da compra.

## Choques aplicados às posições históricas da V5 desde 2025

Cada cenário é aplicado separadamente ao saldo de cada fechamento. Caixa em USDT constante. Sem liquidação intradiária ou garantia de stop.

- Queda de 10% · maior impacto de -0,784 USDT em 2026-11-01.
- Queda de 20% · maior impacto de -1,567 USDT em 2026-11-01.
- Queda de 30% · maior impacto de -2,351 USDT em 2026-11-01.
- BTC −10%, ETH −20%, BNB −25% · maior impacto de -1,923 USDT em 2025-09-03.
- Alta de 15% · maior impacto de 1,175 USDT em 2026-11-01.

## Comparação histórica

Modelo | Janela | Cenário | Retorno | Queda máxima | Vitórias / fechadas | Bloqueios | Saldo USDT
---|---|---|---:|---:|---:|---:|---:
V3 | 2021-07-20 a 2024-12-31 | base | 4,88% | -8,06% | 28/42 | 0 | 15,73
V4 20d | 2021-07-20 a 2024-12-31 | base | 1,35% | -12,95% | 25/38 | 0 | 15,20
V5 | 2021-07-20 a 2024-12-31 | base | -2,12% | -7,41% | 26/39 | 18 | 14,68
V3 | 2021-07-20 a 2026-12-27 | base | 12,19% | -8,06% | 43/64 | 0 | 16,83
V4 20d | 2021-07-20 a 2026-12-27 | base | 11,32% | -12,95% | 41/60 | 0 | 16,70
V5 | 2021-07-20 a 2026-12-27 | base | 3,27% | -7,41% | 43/63 | 19 | 15,49
V3 | 2023-01-01 a 2026-12-27 | base | 11,60% | -8,10% | 39/57 | 0 | 16,74
V4 20d | 2023-01-01 a 2026-12-27 | base | 14,58% | -13,16% | 36/51 | 0 | 17,19
V5 | 2023-01-01 a 2026-12-27 | base | 9,72% | -7,01% | 45/61 | 6 | 16,46
fixo | 2023-01-01 a 2026-12-27 | base | 22,40% | -9,39% | 50/66 | 0 | 18,36
sem_z | 2023-01-01 a 2026-12-27 | base | 18,46% | -8,43% | 49/65 | 1 | 17,77

## Calibração anual com treino expansivo

Escolha entre metas de volatilidade de 20%, 25% e 30% pelo retorno acumulado menos a magnitude da queda máxima até dezembro anterior. A meta vale para sinais do novo ano. A primeira abertura respeita o sinal da véspera. Os anos isolados reiniciam em caixa e não se somam.

Treino até | Ano | Meta | Retorno | Queda máxima | Fechadas
---|---|---:|---:|---:|---:
2022-12-31 | 2023 | 30% | 8,27% | -4,67% | 21
2023-12-31 | 2024 | 30% | -4,14% | -7,35% | 15
2024-12-31 | 2025 | 30% | 3,93% | -2,87% | 12
2025-12-31 | 2026 | 30% | 0,81% | -3,05% | 11

## Monte Carlo · horizonte de 365 dias

5.000 trajetórias por configuração. Blocos circulares dos retornos líquidos diários desde 2023, incluindo dias em caixa. As trajetórias não recalculam lotes, sinais ou regimes. P5 da queda máxima representa o extremo mais negativo. As frequências simuladas não são probabilidades calibradas do futuro.

Modelo | Bloco | P5 | Mediana | P95 | Em perda | Queda máxima P5
---|---:|---:|---:|---:|---:|---:
V3 | 7 dias | -7,47% | 2,79% | 13,31% | 32,46% | -11,59%
V3 | 14 dias | -6,98% | 2,81% | 13,24% | 31,62% | -11,00%
V3 | 28 dias | -6,62% | 2,78% | 12,88% | 31,52% | -10,41%
V4 20d | 7 dias | -6,93% | 3,48% | 14,55% | 29,26% | -11,41%
V4 20d | 14 dias | -6,68% | 3,61% | 14,68% | 28,22% | -10,95%
V4 20d | 28 dias | -6,76% | 3,64% | 14,35% | 27,56% | -10,69%
V5 | 7 dias | -7,07% | 2,43% | 11,98% | 33,68% | -10,65%
V5 | 14 dias | -6,82% | 2,37% | 12,28% | 34,06% | -10,34%
V5 | 28 dias | -6,40% | 2,21% | 11,97% | 33,36% | -9,90%

[Resultados](summary.csv) · [Operações](trades.csv) · [Bloqueios](skipped.csv) · [Atribuição](attribution.csv) · [Cenários](stress.csv) · [Treino anual](walk_forward.csv) · [Monte Carlo](monte_carlo.csv) · [Risco atual](risk.json)
