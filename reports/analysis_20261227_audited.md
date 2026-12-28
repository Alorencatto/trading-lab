# NO_GO · Pesquisa de bStocks no Binance Spot

**Candidata líder** — Pullback diário (1d) · AAPLBUSDT, NVDABUSDT, TSLABUSDT

Retorno líquido OOS -6.436%, drawdown 6.476%, 7 operações fechadas e score -29.315.

Último ajuste IS — trend=50, dip=0.02. Regra de entrada em recuo acima da média de tendência; saída na média de 5 dias, queda de 6% desde o sinal ou 10 dias. Tamanho — capital em parcelas iguais por símbolo, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

**Decisão** — saída incompleta em pelo menos uma janela, menos de 20 trades, retorno não positivo na base ou no estresse, Sharpe abaixo de 0,75, PF ausente ou abaixo de 1,2.

Para avançar a paper, exigir ≥3 famílias com operações, ≥3 janelas, ≥20 trades OOS, retorno e estresses >0, Sharpe ≥0,75, DD ≤10%, PF ≥1,2, sem saldo residual, dados completos e taxa padrão ≤10 bps.
Live permanece bloqueado. Exigir aprovação humana independente após pelo menos 30 dias e 30 operações paper reconciliadas, resultado líquido positivo e DD ≤10%.

## Coleta e Data Gaps

2026-12-27T22:18:08.315961+00:00 · últimos 120 dias UTC completos · capital por teste 10000 USDT. REST Spot v3, relógio do servidor, exchangeInfo, ticker/bookTicker, klines e account/commission.

| Token | Status | 15m | 1d | Mín / passo / máx | Mín USDT | Spread bps | Taker padrão bps | Lacunas |
|---|---|---|---|---|---|---|---|---|
| AAPLBUSDT | TRADING | 11520/11520 (24 sem volume) | 120/120 (0 sem volume) | 0.001 / 0.001 / 698.01105833 | 5.0 | 3.193 | 10.000 | — |
| NVDABUSDT | TRADING | 11520/11520 (0 sem volume) | 120/120 (0 sem volume) | 0.001 / 0.001 / 4006.97072083 | 5.0 | 0.699 | 10.000 | — |
| TSLABUSDT | TRADING | 11520/11520 (15 sem volume) | 120/120 (0 sem volume) | 0.001 / 0.001 / 627.9911875 | 5.0 | 1.271 | 10.000 | — |

## Matriz comparativa

IS mostra o treino expansivo disponível antes de cada janela. OOS compõe testes consecutivos sem sobreposição, cada um iniciado com o capital informado. Seleção por Sharpe IS com pelo menos três trades, senão usa o primeiro conjunto. Sharpe e Sortino anualizados em 365 dias, referência zero. Custos somados como percentual do capital inicial. Traço indica dado indefinido.

| Estratégia | Série | Ret. % | DD % | Sharpe | Sortino | Acerto % | PF | Horas | Trades | Custo % | 2× % | Gap % | Score |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Pullback diário · 1d | IS | -4.468 | 5.374 | -2.128 | -2.165 | 75.000 | 0.105 | 42.000 | 4.000 | 0.521 | — | — | — |
| Pullback diário · 1d | OOS | -6.436 | 6.476 | -3.799 | -3.890 | 42.857 | 0.083 | 65.143 | 7.000 | 1.066 | -7.445 | -8.806 | -29.315 |
| Rompimento de máxima · 1d | IS | -6.662 | 7.707 | -3.891 | -4.247 | 25.000 | 0.131 | 216.000 | 8.000 | 1.077 | — | — | — |
| Rompimento de máxima · 1d | OOS | -9.408 | 10.034 | -4.763 | -4.897 | 12.500 | 0.061 | 120.000 | 8.000 | 1.195 | -10.496 | -11.971 | -40.939 |
| Rotação de momentum relativo · 1d | IS | -6.530 | 14.575 | -1.073 | -1.482 | 14.286 | 0.426 | 185.143 | 7.000 | 2.499 | — | — | — |
| Rotação de momentum relativo · 1d | OOS | -16.887 | 16.887 | -3.320 | -3.705 | 20.000 | 0.274 | 96.000 | 10.000 | 3.316 | -19.811 | -23.692 | -64.106 |
| VWAP da sessão regular · 15m | IS | -0.715 | 1.457 | -0.871 | -1.320 | 45.312 | 0.715 | 2.750 | 64.000 | 2.807 | — | — | — |
| VWAP da sessão regular · 15m | OOS | -15.573 | 15.841 | -7.480 | -9.943 | 45.399 | 0.336 | 2.308 | 163.000 | 10.097 | -23.977 | -19.474 | -70.351 |

Score = Retorno OOS − DD OOS + 2 × Sharpe OOS + mínimo(0, retorno 2×, retorno com gap), em pontos percentuais. Candidatas aprovadas têm prioridade.

## Regimes, hipóteses e risco de cauda

Cada retorno de conta OOS é atribuído ao regime conhecido antes do intervalo. Regime vem da média do momentum de 20 dias dos tokens no fechamento anterior. Alta supera +5%, baixa fica abaixo de −5%, e o restante é lateral. Grupos sem observações são omitidos. Retornos compostos por grupo não somam o retorno total.

### Pullback diário

O fechamento diário reduz ruído do livro, mas uma queda após balanço pode persistir. Comprar queda superior a dip acima da média de trend dias. Sair ao recuperar a média de 5 dias, cair 6% desde o sinal ou atingir 10 dias.

Regimes OOS — baixa -0.765%, lateral -5.715%.
Sessões OOS — candles diários UTC não isolam abertura e fechamento de Nova York.

Último ajuste IS — trend=50, dip=0.02. Regra de entrada em recuo acima da média de tendência; saída na média de 5 dias, queda de 6% desde o sinal ou 10 dias. Tamanho — capital em parcelas iguais por símbolo, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

- 2026-10-28 a 2026-11-16 · {'trend': 30, 'dip': 0.01} · IS -1.989% · OOS -5.151%
- 2026-11-17 a 2026-12-06 · {'trend': 30, 'dip': 0.01} · IS -7.037% · OOS -1.354%
- 2026-12-07 a 2026-12-26 · {'trend': 50, 'dip': 0.02} · IS -4.468% · OOS 0.000%
- Custos por lado: 10 bps taker + slippage de 5 bps na sessão regular ou 10 bps fora dela + metade do spread; liquidez limitada a 1% do volume do candle anterior.
- Janela 2: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- saída incompleta em pelo menos uma janela
- menos de 20 trades
- retorno não positivo na base ou no estresse
- Sharpe abaixo de 0,75
- PF ausente ou abaixo de 1,2

### Rompimento de máxima

Rompimentos podem acompanhar a reação a resultados corporativos. Pouca profundidade fora do pregão pode criar falsos rompimentos. Saída abaixo da mínima dos últimos exit dias.

Regimes OOS — baixa -0.381%, lateral -9.062%.
Sessões OOS — candles diários UTC não isolam abertura e fechamento de Nova York.

Último ajuste IS — lookback=10, exit=5. Regra de entrada acima da máxima anterior; saída abaixo da mínima móvel. Tamanho — capital em parcelas iguais por símbolo, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

- 2026-10-28 a 2026-11-16 · {'lookback': 10, 'exit': 5} · IS -1.575% · OOS -4.511%
- 2026-11-17 a 2026-12-06 · {'lookback': 10, 'exit': 5} · IS -6.012% · OOS -0.504%
- 2026-12-07 a 2026-12-26 · {'lookback': 10, 'exit': 5} · IS -6.662% · OOS -4.647%
- Custos por lado: 10 bps taker + slippage de 5 bps na sessão regular ou 10 bps fora dela + metade do spread; liquidez limitada a 1% do volume do candle anterior.
- Janela 1: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- saída incompleta em pelo menos uma janela
- menos de 20 trades
- retorno não positivo na base ou no estresse
- Sharpe abaixo de 0,75
- drawdown acima de 10%
- PF ausente ou abaixo de 1,2

### Rotação de momentum relativo

A liderança relativa pode persistir entre balanços. A banda evita trocas caras, mas atrasa a reação a reversões. Manter líder positivo acima da média de 20 dias, trocar se a vantagem superar band e sair se perder elegibilidade.

Regimes OOS — baixa -3.497%, lateral -13.874%.
Sessões OOS — candles diários UTC não isolam abertura e fechamento de Nova York.

Último ajuste IS — lookback=40, band=0.05. Regra de maior momentum positivo acima da média de 20 dias; troca apenas com vantagem maior que a banda, saída se momentum deixar de ser positivo. Tamanho — até 100% no líder, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

- 2026-10-28 a 2026-11-16 · {'lookback': 20, 'band': 0.02} · IS -14.253% · OOS -10.233%
- 2026-11-17 a 2026-12-06 · {'lookback': 40, 'band': 0.05} · IS -8.544% · OOS 4.006%
- 2026-12-07 a 2026-12-26 · {'lookback': 40, 'band': 0.05} · IS -6.530% · OOS -10.979%
- Custos por lado: 10 bps taker + slippage de 5 bps na sessão regular ou 10 bps fora dela + metade do spread; liquidez limitada a 1% do volume do candle anterior.
- Janela 1: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- Janela 3: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- saída incompleta em pelo menos uma janela
- menos de 20 trades
- retorno não positivo na base ou no estresse
- Sharpe abaixo de 0,75
- drawdown acima de 10%
- PF ausente ou abaixo de 1,2

### VWAP da sessão regular

Com o mercado americano aberto, desvios abaixo da VWAP podem reverter com a liquidez do subjacente. Notícias podem prolongar a queda. Sair ao recuperar a VWAP ou às 16h de NY.

Regimes OOS — baixa -8.381%, lateral -7.850%.
Sessões OOS — abertura -0.992%, fechamento -0.477%, regular -13.784%, fora -2.076%

Último ajuste IS — band_bps=10, max_spread_bps=20. Regra de entrada abaixo do VWAP com banda e trava de spread; saída no VWAP ou às 16:00 NY. Tamanho — capital em parcelas iguais por símbolo, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

- 2026-10-28 a 2026-11-16 · {'band_bps': 10, 'max_spread_bps': 20} · IS -0.700% · OOS -7.395%
- 2026-11-17 a 2026-12-06 · {'band_bps': 10, 'max_spread_bps': 20} · IS -0.712% · OOS -4.399%
- 2026-12-07 a 2026-12-26 · {'band_bps': 10, 'max_spread_bps': 20} · IS -0.715% · OOS -4.637%
- Custos por lado: 10 bps taker + slippage de 5 bps na sessão regular ou 10 bps fora dela + metade do spread; liquidez limitada a 1% do volume do candle anterior.
- Sessão NY 09:30–16:00 em dias úteis; feriados e fechamentos antecipados não modelados.
- Janela 1: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- Janela 2: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- Janela 3: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- saída incompleta em pelo menos uma janela
- retorno não positivo na base ou no estresse
- Sharpe abaixo de 0,75
- drawdown acima de 10%
- PF ausente ou abaixo de 1,2

## Evidências, premissas e interrupção

Medidos agora — filtros, estado do símbolo e spread pontual. Histórico medido — OHLCV. A comissão padrão é uma referência atual, sem impostos, promoções ou descontos. Não há série histórica do livro ou de suspensões nesta coleta. O spread atual é uma aproximação constante e pode subestimar custos de abertura. O token pode divergir da ação.

Simulação — a coluna 2× duplica taxa, slippage e spread. O cenário de gap representa execução adversa. Em baixa liquidez a saída pode ser parcial e o saldo residual fica marcado a mercado. Cada janela é independente, então o relatório bloqueia aprovação se houver saldo residual na abertura do teste.

Kill switch proposto — suspender entradas se DD atingir 10%, spread passar de 20 bps, livro ficar vazio, candle faltar ou status deixar de ser TRADING. Reconciliar saldos e exigir revisão antes de retomar.

## Payload de decisão para IA

~~~json
{
  "decision": {
    "verdict": "NO_GO",
    "candidate": "Pullback diário",
    "reasons": [
      "saída incompleta em pelo menos uma janela",
      "menos de 20 trades",
      "retorno não positivo na base ou no estresse",
      "Sharpe abaixo de 0,75",
      "PF ausente ou abaixo de 1,2"
    ],
    "formula": "Retorno OOS − DD OOS + 2 × Sharpe OOS + mínimo(0, retorno 2×, retorno com gap), em pontos percentuais.",
    "gates": "≥3 famílias com operações, ≥3 janelas, ≥20 trades OOS, retorno e estresses >0, Sharpe ≥0,75, DD ≤10%, PF ≥1,2, sem saldo residual, dados completos e taxa padrão ≤10 bps."
  },
  "evidence": [
    {
      "name": "Pullback diário",
      "oos": {
        "return_pct": -6.43563467421433,
        "drawdown_pct": 6.475783224761866,
        "sharpe": -3.799244346082941,
        "sortino": -3.8896498754952473,
        "win_pct": 42.857142857142854,
        "profit_factor": 0.08329950900548544,
        "hours": 65.14285714285714,
        "trades": 7,
        "cost_pct": 1.066041370219405
      },
      "double_pct": -7.444916863424266,
      "gap_pct": -8.805589478039943,
      "blocks": [
        "saída incompleta em pelo menos uma janela",
        "menos de 20 trades",
        "retorno não positivo na base ou no estresse",
        "Sharpe abaixo de 0,75",
        "PF ausente ou abaixo de 1,2"
      ]
    },
    {
      "name": "Rompimento de máxima",
      "oos": {
        "return_pct": -9.408005212711302,
        "drawdown_pct": 10.034437987330092,
        "sharpe": -4.762751759450417,
        "sortino": -4.896689573647498,
        "win_pct": 12.5,
        "profit_factor": 0.06089576783272255,
        "hours": 120.0,
        "trades": 8,
        "cost_pct": 1.1945952721384807
      },
      "double_pct": -10.495723535621737,
      "gap_pct": -11.970754739909529,
      "blocks": [
        "saída incompleta em pelo menos uma janela",
        "menos de 20 trades",
        "retorno não positivo na base ou no estresse",
        "Sharpe abaixo de 0,75",
        "drawdown acima de 10%",
        "PF ausente ou abaixo de 1,2"
      ]
    },
    {
      "name": "Rotação de momentum relativo",
      "oos": {
        "return_pct": -16.88661276616632,
        "drawdown_pct": 16.88661276616632,
        "sharpe": -3.3203346659490904,
        "sortino": -3.704793415130574,
        "win_pct": 20.0,
        "profit_factor": 0.27372381651071886,
        "hours": 96.0,
        "trades": 10,
        "cost_pct": 3.3157419387110374
      },
      "double_pct": -19.810941436297025,
      "gap_pct": -23.69203894196774,
      "blocks": [
        "saída incompleta em pelo menos uma janela",
        "menos de 20 trades",
        "retorno não positivo na base ou no estresse",
        "Sharpe abaixo de 0,75",
        "drawdown acima de 10%",
        "PF ausente ou abaixo de 1,2"
      ]
    },
    {
      "name": "VWAP da sessão regular",
      "oos": {
        "return_pct": -15.573419372813134,
        "drawdown_pct": 15.841313516728196,
        "sharpe": -7.47975584557237,
        "sortino": -9.942582894226021,
        "win_pct": 45.39877300613497,
        "profit_factor": 0.3359180383277293,
        "hours": 2.308282208588957,
        "trades": 163,
        "cost_pct": 10.097134685912852
      },
      "double_pct": -23.977119099312606,
      "gap_pct": -19.474162131721606,
      "blocks": [
        "saída incompleta em pelo menos uma janela",
        "retorno não positivo na base ou no estresse",
        "Sharpe abaixo de 0,75",
        "drawdown acima de 10%",
        "PF ausente ou abaixo de 1,2"
      ]
    }
  ]
}
~~~

Conteste o veredito com foco em sobreajuste, seleção entre famílias no próprio OOS, liquidez, sessões e viés das premissas. Diferencie fatos de hipóteses, indique evidência faltante e proponha um teste independente. Não autorize ordens.
