# NO_GO · Pesquisa de bStocks no Binance Spot

**Candidata líder** — Rompimento de máxima (1d) · AAPLBUSDT, NVDABUSDT, TSLABUSDT

Retorno líquido OOS -4.133%, drawdown 5.129%, 6 operações fechadas e score -21.817.

Último ajuste IS — lookback=10, exit=5. Regra de entrada acima da máxima anterior; saída abaixo da mínima móvel. Tamanho — capital em parcelas iguais por símbolo, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

**Decisão** — saída incompleta em pelo menos uma janela, menos de 20 trades, retorno não positivo na base ou no estresse, Sharpe abaixo de 0,75, PF ausente ou abaixo de 1,2.

Para avançar a paper, exigir ≥3 famílias com operações, ≥3 janelas, ≥20 trades OOS, retorno e estresses >0, Sharpe ≥0,75, DD ≤10%, PF ≥1,2, sem saldo residual, dados completos e taxa padrão ≤10 bps.
Live permanece bloqueado. Exigir aprovação humana independente após pelo menos 30 dias e 30 operações paper reconciliadas, resultado líquido positivo e DD ≤10%.

## Coleta e Data Gaps

2026-12-28T10:53:19.434426+00:00 · últimos 120 dias UTC completos · capital por teste 10000 USDT. REST Spot v3, relógio do servidor, exchangeInfo, ticker/bookTicker, klines e account/commission.

| Token | Status | 15m | 1d | Mín / passo / máx | Mín USDT | Spread bps | Taker padrão bps | Lacunas |
|---|---|---|---|---|---|---|---|---|
| AAPLBUSDT | TRADING | 11520/11520 (25 sem volume) | 120/120 (0 sem volume) | 0.001 / 0.001 / 742.97495 | 5.0 | 0.577 | 10.000 | — |
| NVDABUSDT | TRADING | 11520/11520 (0 sem volume) | 120/120 (0 sem volume) | 0.001 / 0.001 / 3645.09115416 | 5.0 | 0.725 | 10.000 | — |
| TSLABUSDT | TRADING | 11520/11520 (17 sem volume) | 120/120 (0 sem volume) | 0.001 / 0.001 / 677.75115833 | 5.0 | 0.519 | 10.000 | — |

## Matriz comparativa

IS mostra o treino expansivo disponível antes de cada janela. OOS compõe testes consecutivos sem sobreposição, cada um iniciado com o capital informado. Seleção por Sharpe IS com pelo menos três trades, senão usa o primeiro conjunto. Sharpe e Sortino anualizados em 365 dias, referência zero. Custos somados como percentual do capital inicial. Traço indica dado indefinido.

| Estratégia | Série | Ret. % | DD % | Sharpe | Sortino | Acerto % | PF | Horas | Trades | Custo % | 2× % | Gap % | Score |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Rompimento de máxima · 1d | IS | -6.090 | 7.674 | -3.485 | -3.871 | 25.000 | 0.202 | 219.000 | 8.000 | 1.038 | — | — | — |
| Rompimento de máxima · 1d | OOS | -4.133 | 5.129 | -3.147 | -3.669 | 16.667 | 0.229 | 148.000 | 6.000 | 0.906 | -5.003 | -6.260 | -21.817 |
| Pullback diário · 1d | IS | -3.924 | 5.370 | -1.839 | -1.891 | 75.000 | 0.213 | 48.000 | 4.000 | 0.513 | — | — | — |
| Pullback diário · 1d | OOS | -5.482 | 6.203 | -3.186 | -3.304 | 42.857 | 0.182 | 65.143 | 7.000 | 1.000 | -6.439 | -7.821 | -25.878 |
| Rotação de momentum relativo · 1d | IS | -8.460 | 14.505 | -1.416 | -1.922 | 0.000 | 0.000 | 164.000 | 6.000 | 2.338 | — | — | — |
| Rotação de momentum relativo · 1d | OOS | -6.121 | 10.498 | -1.503 | -2.000 | 0.000 | 0.000 | 76.000 | 6.000 | 2.581 | -8.525 | -11.945 | -31.569 |
| VWAP da sessão regular · 15m | IS | -0.654 | 1.403 | -0.794 | -1.207 | 48.438 | 0.733 | 2.750 | 64.000 | 2.744 | — | — | — |
| VWAP da sessão regular · 15m | OOS | -14.651 | 15.529 | -7.105 | -9.450 | 48.701 | 0.344 | 2.218 | 154.000 | 9.672 | -23.222 | -18.777 | -67.613 |

Score = Retorno OOS − DD OOS + 2 × Sharpe OOS + mínimo(0, retorno 2×, retorno com gap), em pontos percentuais. Candidatas aprovadas têm prioridade.

## Regimes, hipóteses e risco de cauda

Cada retorno de conta OOS é atribuído ao regime conhecido antes do intervalo. Regime vem da média do momentum de 20 dias dos tokens no fechamento anterior. Alta supera +5%, baixa fica abaixo de −5%, e o restante é lateral. Grupos sem observações são omitidos. Retornos compostos por grupo não somam o retorno total.

### Rompimento de máxima

Rompimentos podem acompanhar a reação a resultados corporativos. Pouca profundidade fora do pregão pode criar falsos rompimentos. Saída abaixo da mínima dos últimos exit dias.

Regimes OOS — baixa 0.404%, lateral -4.519%.
Sessões OOS — candles diários UTC não isolam abertura e fechamento de Nova York.

Último ajuste IS — lookback=10, exit=5. Regra de entrada acima da máxima anterior; saída abaixo da mínima móvel. Tamanho — capital em parcelas iguais por símbolo, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

- 2026-10-29 a 2026-11-17 · {'lookback': 10, 'exit': 5} · IS -1.564% · OOS -4.337%
- 2026-11-18 a 2026-12-07 · {'lookback': 10, 'exit': 5} · IS -6.296% · OOS 0.471%
- 2026-12-08 a 2026-12-27 · {'lookback': 10, 'exit': 5} · IS -6.090% · OOS -0.257%
- Custos por lado: 10 bps taker + slippage de 5 bps na sessão regular ou 10 bps fora dela + metade do spread; liquidez limitada a 1% do volume do candle anterior.
- Janela 3: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- saída incompleta em pelo menos uma janela
- menos de 20 trades
- retorno não positivo na base ou no estresse
- Sharpe abaixo de 0,75
- PF ausente ou abaixo de 1,2

### Pullback diário

O fechamento diário reduz ruído do livro, mas uma queda após balanço pode persistir. Comprar queda superior a dip acima da média de trend dias. Sair ao recuperar a média de 5 dias, cair 6% desde o sinal ou atingir 10 dias.

Regimes OOS — baixa 0.155%, lateral -5.629%.
Sessões OOS — candles diários UTC não isolam abertura e fechamento de Nova York.

Último ajuste IS — trend=50, dip=0.02. Regra de entrada em recuo acima da média de tendência; saída na média de 5 dias, queda de 6% desde o sinal ou 10 dias. Tamanho — capital em parcelas iguais por símbolo, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

- 2026-10-29 a 2026-11-17 · {'trend': 30, 'dip': 0.01} · IS -1.958% · OOS -5.127%
- 2026-11-18 a 2026-12-07 · {'trend': 30, 'dip': 0.01} · IS -6.985% · OOS -0.375%
- 2026-12-08 a 2026-12-27 · {'trend': 50, 'dip': 0.02} · IS -3.924% · OOS 0.000%
- Custos por lado: 10 bps taker + slippage de 5 bps na sessão regular ou 10 bps fora dela + metade do spread; liquidez limitada a 1% do volume do candle anterior.
- Janela 2: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- saída incompleta em pelo menos uma janela
- menos de 20 trades
- retorno não positivo na base ou no estresse
- Sharpe abaixo de 0,75
- PF ausente ou abaixo de 1,2

### Rotação de momentum relativo

A liderança relativa pode persistir entre balanços. A banda evita trocas caras, mas atrasa a reação a reversões. Manter líder positivo acima da média de 20 dias, trocar se a vantagem superar band e sair se perder elegibilidade.

Regimes OOS — baixa -1.891%, lateral -4.312%.
Sessões OOS — candles diários UTC não isolam abertura e fechamento de Nova York.

Último ajuste IS — lookback=40, band=0.05. Regra de maior momentum positivo acima da média de 20 dias; troca apenas com vantagem maior que a banda, saída se momentum deixar de ser positivo. Tamanho — até 100% no líder, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

- 2026-10-29 a 2026-11-17 · {'lookback': 40, 'band': 0.05} · IS -2.786% · OOS -7.527%
- 2026-11-18 a 2026-12-07 · {'lookback': 40, 'band': 0.05} · IS -11.113% · OOS 2.568%
- 2026-12-08 a 2026-12-27 · {'lookback': 40, 'band': 0.05} · IS -8.460% · OOS -1.022%
- Custos por lado: 10 bps taker + slippage de 5 bps na sessão regular ou 10 bps fora dela + metade do spread; liquidez limitada a 1% do volume do candle anterior.
- Janela 1: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- Janela 2: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- Janela 3: posição residual marcada a mercado por limite de lote/liquidez; valor considerado líquido na janela seguinte.
- saída incompleta em pelo menos uma janela
- menos de 20 trades
- retorno não positivo na base ou no estresse
- Sharpe abaixo de 0,75
- drawdown acima de 10%
- PF ausente ou abaixo de 1,2

### VWAP da sessão regular

Com o mercado americano aberto, desvios abaixo da VWAP podem reverter com a liquidez do subjacente. Notícias podem prolongar a queda. Sair ao recuperar a VWAP ou às 16h de NY.

Regimes OOS — baixa -7.980%, lateral -7.249%.
Sessões OOS — abertura -0.331%, fechamento -0.391%, regular -12.934%, fora -1.972%

Último ajuste IS — band_bps=10, max_spread_bps=20. Regra de entrada abaixo do VWAP com banda e trava de spread; saída no VWAP ou às 16:00 NY. Tamanho — capital em parcelas iguais por símbolo, sem alavancagem. Entradas e saídas na abertura seguinte. Tentativa de zerar na última abertura da janela. Estresse de gap de +50 bps adversos em aberturas diárias UTC ou nas aberturas de 09:30 e 16:00 de Nova York.

- 2026-10-29 a 2026-11-17 · {'band_bps': 10, 'max_spread_bps': 20} · IS -0.637% · OOS -6.458%
- 2026-11-18 a 2026-12-07 · {'band_bps': 10, 'max_spread_bps': 20} · IS -0.647% · OOS -4.494%
- 2026-12-08 a 2026-12-27 · {'band_bps': 10, 'max_spread_bps': 20} · IS -0.654% · OOS -4.465%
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
    "candidate": "Rompimento de máxima",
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
      "name": "Rompimento de máxima",
      "oos": {
        "return_pct": -4.133019422244189,
        "drawdown_pct": 5.129007886633607,
        "sharpe": -3.147210117799946,
        "sortino": -3.668584302356057,
        "win_pct": 16.666666666666664,
        "profit_factor": 0.22937225938278444,
        "hours": 148.0,
        "trades": 6,
        "cost_pct": 0.9062773080464989
      },
      "double_pct": -5.003276201047857,
      "gap_pct": -6.2604430865332965,
      "blocks": [
        "saída incompleta em pelo menos uma janela",
        "menos de 20 trades",
        "retorno não positivo na base ou no estresse",
        "Sharpe abaixo de 0,75",
        "PF ausente ou abaixo de 1,2"
      ]
    },
    {
      "name": "Pullback diário",
      "oos": {
        "return_pct": -5.482442169425939,
        "drawdown_pct": 6.202683356523497,
        "sharpe": -3.185984717899857,
        "sortino": -3.304252662538595,
        "win_pct": 42.857142857142854,
        "profit_factor": 0.182131367075944,
        "hours": 65.14285714285714,
        "trades": 7,
        "cost_pct": 1.0003796796654618
      },
      "double_pct": -6.438758181303516,
      "gap_pct": -7.820970252344228,
      "blocks": [
        "saída incompleta em pelo menos uma janela",
        "menos de 20 trades",
        "retorno não positivo na base ou no estresse",
        "Sharpe abaixo de 0,75",
        "PF ausente ou abaixo de 1,2"
      ]
    },
    {
      "name": "Rotação de momentum relativo",
      "oos": {
        "return_pct": -6.121451030683456,
        "drawdown_pct": 10.497526718406503,
        "sharpe": -1.502543171748834,
        "sortino": -2.00008618910604,
        "win_pct": 0.0,
        "profit_factor": 0.0,
        "hours": 76.0,
        "trades": 6,
        "cost_pct": 2.5809802519119405
      },
      "double_pct": -8.524561321194357,
      "gap_pct": -11.945019948408309,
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
        "return_pct": -14.65079449095057,
        "drawdown_pct": 15.528989569133111,
        "sharpe": -7.105400333843401,
        "sortino": -9.450076563965652,
        "win_pct": 48.701298701298704,
        "profit_factor": 0.3439937705308153,
        "hours": 2.2175324675324677,
        "trades": 154,
        "cost_pct": 9.6717710203404
      },
      "double_pct": -23.22204268574488,
      "gap_pct": -18.776864961217044,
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
