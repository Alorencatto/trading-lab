# Crypto Trading Lab

Laboratório de backtest para estratégias de cripto no mercado **Spot** da Binance.
O objetivo é pesquisar e validar estratégias com rigor (custos reais, sem viés de
antecipação e com separação treino/validação) **antes** de qualquer dinheiro real.
Nada aqui envia ordens: é somente pesquisa em histórico.

## Estrutura

```
crypto-trading-lab/
├── data/                  # cache CSV do histórico OHLCV + metadata.json
├── results/               # tabelas e gráfico gerados pelos baselines
├── scripts/
│   ├── download_data.py   # baixa/atualiza os dados
│   └── run_baselines.py   # roda baselines + Buy & Hold e gera resultados
├── src/crypto_lab/
│   ├── data.py            # download, cache e leitura dos dados
│   ├── engine.py          # motor de backtest determinístico
│   └── strategies.py      # regras dos baselines
├── tests/test_engine.py   # testes do motor
├── pyproject.toml
└── requirements.txt
```

## Instalação

```bash
cd crypto-trading-lab
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Uso

```bash
# 1. Baixar/atualizar o histórico (BTC, ETH, SOL, BNB em 1d e 4h, desde 2021-01-01)
python scripts/download_data.py

# 2. Rodar os baselines
python scripts/run_baselines.py

# 3. Testes
python -m pytest -q
```

Saídas:

- `results/baselines_summary.csv` e `results/baselines_summary.json`
- `results/baselines_equity.png` — curvas de patrimônio normalizadas
- `data/metadata.json` — intervalo real (UTC) retornado pela API para cada série

Os dados vêm da API pública `https://data-api.binance.vision/api/v3/klines`
(sem chave de API). Se ela falhar, o código tenta `api.binance.com` e depois `ccxt`.
Somente **velas fechadas** são gravadas; a vela ainda em formação é descartada.

## Regras do motor (anti look-ahead)

1. **Execução no candle seguinte.** O sinal é calculado no **fechamento** da vela `t`
   e executado na **abertura** da vela `t+1`. O preço de fechamento de `t` nunca é
   usado como preço de execução da própria vela `t`.
2. **Indicadores só olham o passado.** O canal de Donchian usa as máximas/mínimas das
   velas *anteriores* (`shift(1)`); médias e RSI usam apenas dados até `t`.
3. **Custos realistas.** Taxa de **0,10%** por lado + slippage de **0,05%** por lado,
   na compra e na venda. Buy & Hold também paga o custo de entrada.
4. **Somente Spot, comprado ou caixa (USDT).** Sem alavancagem e sem venda a descoberto.
5. **Rebalanceamento só quando o alvo muda**, sem rebalancear o drift entre sinais.
6. Cada período avaliado **começa 100% em USDT**. O sinal conhecido no fechamento da
   vela anterior ao início do período é executado na primeira abertura do período
   (essa informação já era pública antes da abertura).

## Regras contra overfitting

- **Treino (In-Sample):** 2021-01-01 a 2024-12-31 — usado para entender e ajustar.
- **Validação (Out-of-Sample):** 2025-01-01 até a última vela fechada — os parâmetros
  ficam **congelados**; este período só serve para confirmar ou descartar.
- **Período completo:** 2021-01-01 até a última vela fechada.
- Os parâmetros dos baselines são os clássicos da literatura e **não foram otimizados**.
- Uma estratégia só merece atenção se sobreviver fora da amostra, com número razoável
  de trades, e se for comparada ao **Buy & Hold de BTC** (retorno e, principalmente,
  drawdown).
- Desconfie de curvas perfeitas: quanto mais parâmetros ajustados, maior a chance de
  a estratégia só funcionar no passado. Próximos passos recomendados: validação
  *walk-forward* e depois *paper trading* por 30–60 dias.

## Baselines

| Estratégia | Regra | Dados |
|---|---|---|
| Trend Following — Donchian 20/10 | Entra quando o fechamento supera a máxima das 20 velas anteriores; sai para USDT quando o fechamento perde a mínima das 10 velas anteriores | 1d e 4h, portfólio dos 4 pares e BTC isolado |
| Mean Reversion filtrada por tendência | Entra quando fechamento > SMA200 e RSI(14) < 35; sai quando RSI(14) > 55 ou fechamento < SMA200 | 1d, portfólio dos 4 pares |
| Rotação de Momentum Semanal | Decisão no fechamento de domingo (UTC), executada na abertura de segunda. Ranqueia BTC, ETH, SOL e BNB por retorno de 30 dias / volatilidade realizada de 30 dias; aloca 50% em cada um dos 2 melhores, desde que estejam acima da SMA200; senão a vaga fica em USDT | 1d |
| Buy & Hold BTC/USDT | Compra na primeira abertura do período e segura | 1d |

**Portfólio equal-weight:** cada um dos 4 pares recebe uma fatia fixa de 25% do capital.
Quando o sinal de um par está desligado, a fatia dele fica em USDT (não é redistribuída).

## Métricas

- **Retorno Total (%)** e **CAGR (%)** (365 dias/ano).
- **Sharpe** anualizado: `sqrt(365)` em 1d e `sqrt(365*6)` em 4h, taxa livre de risco zero.
- **Max Drawdown (%)**: maior queda a partir de um pico (valor negativo).
- **Profit Factor**: soma dos lucros / soma das perdas dos trades. Fica vazio quando não há trades perdedores.
- **Win Rate (%)** e **Trades**: um trade é um *round-trip* por ativo (da entrada até a posição voltar a zero). Posições ainda abertas no fim do período são marcadas a mercado no último fechamento, descontando custos de saída, apenas para essas estatísticas.
- **Exposure (%)**: média da fração do patrimônio investida em cripto no fechamento de cada vela. `time_in_market_pct` é o percentual de velas com alguma posição.

## Aviso

Resultados históricos não garantem resultados futuros. Use este laboratório para
aprender e validar; não opere dinheiro real com base apenas em backtest.
