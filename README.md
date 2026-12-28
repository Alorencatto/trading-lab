# Crypto Trading Lab

Laboratório de pesquisa, paper trading e execução controlada no mercado **Spot** da Binance.
O objetivo é pesquisar e validar estratégias com rigor (custos reais, sem viés de
antecipação e com separação treino/validação) **antes** de qualquer dinheiro real.
Por padrão, nada envia ordens reais: o modo `live` fica bloqueado até dupla confirmação explícita.

## Radar diário das quatro carteiras locais

Na raiz do projeto, rode após o fechamento diário (00h UTC, 21h em Brasília).

```bash
.venv/bin/python scripts/daily_local.py
open advisory/latest_radar.html
```

O comando atualiza o cache uma vez, confere a vela, gera o dossiê preliminar e processa Keltner, Dual momentum, EMA e Momentum ajustado ao risco com os mesmos preços públicos. Depois atualiza os relatórios em `results/` e o dossiê final em `advisory/latest_briefing.md`. A referência de 15 USDT serve para a análise. Os bancos mantêm seus capitais simulados. Os ciclos já gravados são ignorados em uma repetição. Se houver interrupção entre carteiras, rode de novo. Não há agendamento, envio ao Telegram nem acesso a uma conta de negociação nesse comando.

Para consultar sem atualizar os ledgers, use `.venv/bin/python scripts/ai_advisor.py --mode local --capital 15 --refresh`. Troque `--refresh` por `--offline` para trabalhar só com o cache. A rotina manual continua disponível.

O HTML é autônomo e pode ser incorporado em um iframe local. Para integrar os dados, leia `advisory/latest_radar.json` e verifique `candle` (ontem em UTC), `generated` e `errors` antes de exibir `status`. Cada item de `models` contém alvos e mudanças em frações de capital, atrasos em minutos e alertas. Uma mudança de alvo não é uma ordem. A auditoria é recalculada dos bancos a cada geração. Confira os avisos mesmo se a lista de erros estiver vazia. O painel usa apenas BTC, ETH, SOL e BNB. O dossiê também inclui dados auxiliares, inclusive outros modelos.

### Critérios de interpretação

- A lógica adapta [Crypto Regime Analyzer](https://github.com/tradermonty/claude-trading-skills/tree/9d63d606f18b5c76aaf521597ddaa461a88db3d5/skills/crypto-regime-analyzer) ao histórico disponível. Mede tendência, amplitude, impulso e volatilidade. Não infere dominância global ou funding a partir de quatro pares nem atribui probabilidades a um escore.
- A adaptação de [Breakout Breadth Analyzer](https://github.com/tradermonty/claude-trading-skills/tree/9d63d606f18b5c76aaf521597ddaa461a88db3d5/skills/breakout-breadth-analyzer) usa máximas de 20 dias, cinco fechamentos de acompanhamento e duas janelas de 20 dias já concluídos. Zero eventos significa ausência de amostra.
- [Exposure Coach](https://github.com/tradermonty/claude-trading-skills/tree/9d63d606f18b5c76aaf521597ddaa461a88db3d5/skills/exposure-coach) inspirou a separação entre contexto e exposição. [Backtest Expert](https://github.com/tradermonty/claude-trading-skills/tree/9d63d606f18b5c76aaf521597ddaa461a88db3d5/skills/backtest-expert) orientou a comparação com custos dobrados. Os quatro modelos conservam as regras originais.
- O estudo de caixa reconstitui pesos com as especificações atuais. Conta a transição do conjunto para exposição zero após 200 dias de histórico, ignora sobreposições e compara a compra hipotética de BTC na abertura seguinte à venda na abertura sete dias depois. O comparativo usa semanas consecutivas do mesmo histórico. A janela desde 2025 também pode ter influenciado a seleção. Universo fixo, custos aproximados e execução idealizada limitam a extrapolação. Não representa o desempenho dos ledgers nem o retorno esperado de permanecer em caixa por mais um dia.

### Reversão antecipada de BTC · v1 experimental

O comando diário também acompanha uma carteira independente de 15 USDT em `paper_state/reversal_v1.jsonl`. Os comandos consultivos leem a última marcação. O sinal e os resultados aparecem em `reversal` no JSON, no HTML e no dossiê local. O modelo fica fora da média dos quatro principais e não envia ordens.

- Para entrar, pelo menos um dos dez fechamentos anteriores precisa ter ficado 15% ou mais abaixo do maior fechamento dos 60 dias terminados naquela data. O BTC deve fechar acima da máxima intradiária dos cinco dias anteriores e da EMA10. O volume precisa alcançar a mediana positiva dos 20 dias anteriores e pelo menos três de BTC, ETH, SOL e BNB devem fechar acima das respectivas EMA10.
- A entrada destina 50% do caixa a BTC, incluindo custos. O peso pode variar com o preço. A saída integral ocorre ao fechar abaixo da EMA10, no stop móvel ou após 15 dias. O stop é o máximo desde o sinal de entrada de cada fechamento menos duas vezes o ATR de 14 dias daquela data. Só é verificado no fechamento, sem garantia de preço.
- A carteira usa a cotação pública do ciclo, 0,10% de taxa e 0,05% de slippage por lado, com mínimo simulado de 5 USDT. Registra no máximo uma linha por vela. Se o modelo já estava comprado ao iniciar ou se o ciclo de entrada foi perdido, aguarda uma nova entrada. Uma saída abaixo do mínimo fica pendente enquanto o alvo for caixa.
- A simulação histórica usa a abertura seguinte, sem mínimo ou arredondamento de lote. Cada período começa em caixa e recebe o peso da véspera. As posições abertas são marcadas ao fechamento. A referência de 50% em BTC mantém a outra metade em USDT sem rebalanceamento. Os parâmetros são hipóteses fixas, sem ajuste de desempenho. O período desde 2025 foi examinado no desenvolvimento e requer confirmação prospectiva.

### Reversão v2 · pesquisa comparativa

Execute `.venv/bin/python scripts/backtest_reversal.py` para gerar o [relatório comparativo](results/reversal/report.md), gráfico, sinais, operações e patrimônio diário com os caches locais de 1d e 4h. A simulação usa o mesmo motor da v1. O radar diário exibe a v2 em `reversal_v2` para acompanhamento, sem alterar o ledger da v1 ou o consenso.

A versão `combinada` aceita a pior queda da janela de dez dias apenas entre 15% e 30%. Além das saídas originais, encerra quando o fechamento volta ao nível de rompimento ou abaixo dele, ou se o terceiro fechamento após o sinal não supera o fechamento da entrada teórica. A negociação simulada acontece na abertura seguinte. A escolha usou 2021–2024. O histórico de 2025 em diante já era conhecido para a v1. Os testes de sensibilidade, concentração e atraso servem para diagnosticar fragilidades.

### Reversão v3 · correções de BTC em tendência de alta

A rotina consultiva mostra `reversal_v3` no radar, sem alterar o consenso, os pesos ou os ledgers. O gatilho combina RSI de Wilder de dois dias abaixo de 15 e fechamento acima da média simples de 100 dias. Simula 50% em BTC na abertura seguinte e sai ao fechar acima da média de cinco dias, alcançar o stop móvel de 2,5 ATR14 no fechamento ou completar cinco dias.

```bash
.venv/bin/python scripts/backtest_reversal_v3.py
.venv/bin/python scripts/check_reversal_capital.py
```

O [relatório](results/reversal_v3/report.md) compara cinco famílias e quatro janelas sobre os caches locais. O recorte anterior começa em 20/07/2021 para acomodar 200 dias de aquecimento. Na comparação da v2 anterior o aquecimento era de 70 dias. As regras foram escolhidas olhando o próprio intervalo de 2025–2026. Não há validação independente. Os [testes de capital](results/reversal_v3/capital.csv) comparam 15 USDT com e sem passo hipotético de 0,00001 BTC e mínimo de 5 USDT. Não reproduzem o histórico de regras da corretora.

### Reversão v4 · seleção entre BTC, ETH e BNB

Rode `.venv/bin/python scripts/backtest_reversal_v4.py` para reconstruir a [comparação com a V3](results/reversal_v4/report.md) usando os caches de 1d e 4h. Os sinais correntes ficam em `reversal_v4` no JSON local, no HTML e no dossiê. A V4 não movimenta carteiras nem vota no consenso.

- O filtro de regime exige dois dos três ativos acima da SMA100. Cada candidato precisa superar a própria SMA100, ter RSI2 abaixo de 15 e volume de 0,5 a 1,5 vez a mediana dos 20 dias anteriores.
- Entre os dois primeiros por retorno de 30 dias, vence o elegível mais forte. Empates seguem a ordem BTC, ETH e BNB. Só há uma posição de 50% na entrada, mantida até a saída pelas regras da V3. Uma troca de liderança não gera rebalanceamento.
- O relatório inclui todas as combinações de filtros e uma variante exploratória com força de 20 dias. A V4 padrão mantém 30 dias. O estudo não inclui restrições de lote, mínimo de ordem ou profundidade. Os testes de atraso usam os horários disponíveis em comum.

### Reversão V5 · carteira adaptativa de pesquisa

A rotina local calcula `reversal_v5` no JSON, HTML e dossiê a partir de velas fechadas. A V5 simula uma carteira independente desde 2023. Não altera os ledgers, a votação dos quatro modelos ou a conta na corretora. Os limites por ativo usam o capital de referência. Os choques sobre a posição simulada usam o patrimônio acumulado.

Para refazer a comparação completa com 15 USDT e os caches de 1d e 4h, use `.venv/bin/python scripts/backtest_reversal_v5.py`. O [relatório](results/reversal_v5/report.md) e os CSVs ficam em `results/reversal_v5/`. O dossiê diário recalcula risco e simulações da V5. Os arquivos da comparação completa só são atualizados pelo comando de backtest.

1. **Seleção.** Usa entradas novas de V3 e V4 20d. Se ambas sinalizam BTC, consolida em uma posição. Se discordam, prioriza a V4 20d quando os três ativos estão acima da SMA100 e a V3 nos demais casos. Se o primeiro lote for inviável, tenta o outro sinal. Durante a posição só segue a saída do modelo escolhido. Não reaproveita sinal antigo.
2. **Risco.** VaR histórico e média das piores perdas (ES) a 95% e 99% sobre até 180 retornos diários. A cauda de 1% tem poucas observações. O motor mede o impacto de choques imediatos, sem supor que o stop será executado. Atrasos e custos são testados separadamente.
3. **Tamanho.** Divide a meta anual pela volatilidade de 20 dias anualizada por √365, respeitando teto de 50% e orçamento de 6% do capital para ES99 diário. Os limites valem na entrada. A quantidade é arredondada para baixo em passos hipotéticos de 0,00001 BTC, 0,0001 ETH e 0,001 BNB. Se o valor ficar abaixo de 5 USDT, a compra é descartada. Uma venda inviável permanece pendente até alcançar o mínimo.
4. **Confirmação.** O Z-Score mede a distância do fechamento à média de 20 dias em desvios-padrão. Acima de −0,5 ou sem medida válida, o tamanho calculado cai 20%. Nunca cria sinal sozinho.
5. **Atribuição.** A variação bruta menos taxas e slippage reconcilia o saldo. Os agrupamentos por ativo, origem e saída são visões alternativas do mesmo resultado. A seleção de ativo compara com BTC nas mesmas datas. O efeito de adiar uma saída em um dia é apenas diagnóstico.
6. **Validação.** Cada janeiro recalibra a meta com os dados até dezembro anterior. As opções são 20%, 25% e 30%, com 25% antes da primeira calibração. A pontuação é o retorno acumulado menos a magnitude da queda máxima. Monte Carlo usa 5.000 trajetórias de 365 dias por configuração e blocos circulares de 7, 14 ou 28 retornos diários líquidos. Não há validação prospectiva. O histórico já foi examinado durante o desenvolvimento.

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

- **Treino:** 2021-01-01 a 2023-06-30 (2,5 anos; usado para desenvolver e ajustar).
- **Validação:** 2023-07-01 a 2024-12-31 (1,5 ano; usada para gates, pontuação `research_score`, evolução e seleção do ensemble, incluindo gate no universo de 8 pares).
- **Teste cego (Out-of-Sample):** 2025-01-01 até a última vela fechada. Os parâmetros ficam **congelados** e o teste cego é consultado apenas uma vez após o encerramento da seleção.
- Os parâmetros dos baselines são os clássicos da literatura e **não foram otimizados**.
- Uma estratégia só merece atenção se sobreviver fora da amostra, com número razoável
  de trades, e se for comparada ao **Buy & Hold de BTC** (retorno e, principalmente,
  drawdown), com análise por regime (alta, lateral e baixa).
- Desconfie de curvas perfeitas: quanto mais parâmetros ajustados, maior a chance de
  a estratégia só funcionar no passado. Próximos passos obrigatórios: validação
  *walk-forward* com nova seleção por janela e depois *paper trading* contínuo por **60 a 90 dias**,
  com atraso médio abaixo de 10 minutos e auditoria OK (veja `docs/agendamento_paper.md`,
  `docs/regra_promocao.md` e `docs/decisao_curtissimo_prazo.md`).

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

## Paper trading na Binance (Spot)

O paper trading roda as estratégias **sem dinheiro real**. Ele lê a última vela
**fechada**, calcula o sinal com as mesmas regras do backtest e simula as ordens
que o backtest executaria na abertura seguinte, usando o preço spot atual.

### Modo `local` (padrão, sem chave de API)

- Baixa as velas fechadas (`1d`) e o preço spot atual pela API pública
  `https://data-api.binance.vision`.
- Guarda o estado em `paper_state/paper_trading.db` (SQLite): caixa (início em
  10.000 USDT), posições por par, ordens simuladas, snapshots de patrimônio,
  pesos-alvo e velas já processadas.
- Cada compra/venda simulada paga **0,10% de taxa + 0,05% de slippage**.
- **Idempotente:** rodar `--once` duas vezes sobre a mesma vela fechada não
  gera ordens duplicadas.
- Só rebalanceia quando o peso-alvo muda (igual ao backtest).

```bash
# Um ciclo: atualiza dados, avalia a última vela fechada e executa o paper rebalance
python scripts/paper_trade.py --once

# Estado atual: carteira, posições, PnL marcado a mercado, drawdown e ordens recentes
python scripts/paper_trade.py --status

# Volta ao capital inicial (apaga o histórico local do paper trading)
python scripts/paper_trade.py --reset

# Outras estratégias
python scripts/paper_trade.py --once --strategy mean_reversion_1d
python scripts/paper_trade.py --once --strategy momentum_weekly_1d

# Kill switch e capital configuráveis
python scripts/paper_trade.py --once --max-drawdown 0.25 --capital 10000
```

### Kill switch (controle de risco)

Se o patrimônio cair até `pico × (1 - --max-drawdown)` (padrão `0.25` = 25%),
o kill switch é acionado, fica registrado em `paper_state/` e aparece em destaque
no terminal. Enquanto estiver ativo, **novas compras ficam bloqueadas**; vendas e
saídas continuam permitidas. Ele permanece ativo até um `--reset`.

### Modo `testnet` (Binance Spot Testnet)

Usa **somente** `https://testnet.binance.vision`. O cliente recusa qualquer outra
URL (inclusive `api.binance.com`), então não há como enviar ordem para produção.

1. Acesse https://testnet.binance.vision e entre com GitHub.
2. Gere uma chave HMAC (API Key + Secret) da Testnet. São chaves gratuitas e
   separadas da sua conta real.
3. Copie o exemplo e preencha:

```bash
cp .env.example .env
# edite .env:
# BINANCE_TESTNET_API_KEY=...
# BINANCE_TESTNET_API_SECRET=...
```

```bash
python scripts/paper_trade.py --mode testnet --once
python scripts/paper_trade.py --mode testnet --status
```

No modo testnet, os sinais vêm dos dados públicos de mercado, e as ordens a
mercado são enviadas para a conta Testnet (`POST /api/v3/order`), respeitando os
filtros `LOT_SIZE` e `MIN_NOTIONAL` do par.

**Escopo da estratégia (ledger próprio).** A estratégia controla somente o capital
informado em `--capital` e as posições geradas pelas **próprias ordens**; ela nunca
usa o saldo total da conta. Assim, o airdrop de criptos que a Testnet já traz não
distorce o patrimônio nem é vendido pelo robô. Detalhes:

- ao iniciar, exige USDT livre na conta ≥ `--capital` e registra os saldos
  pré-existentes (ignorados) em `events`;
- compras são limitadas ao menor valor entre o caixa do ledger e o USDT livre real;
  vendas só usam a quantidade do ledger (limitada ao saldo real);
- o ledger é atualizado com a execução real: `executedQty`, valor negociado e taxas
  (em USDT, no próprio ativo ou estimada se paga em BNB);
- `--status` mostra o USDT livre da conta, os saldos ignorados e avisos se a conta
  tiver menos que o ledger (divergência de reconciliação);
- bancos Testnet antigos (saldo total da conta) sem ordens são migrados
  automaticamente; com ordens, peça `--reset`.

O registro local fica em `paper_state/paper_trading_testnet.db`; `--reset` limpa só
esse registro, não os saldos da Testnet. O `.env` está no `.gitignore` e nunca deve
ser commitado.

### Notificações e Bot do Telegram (opcional)

Com `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` configurados no `.env`, você tem **alertas automáticos** e um **bot interativo somente-leitura**:

1. No Telegram, abra `@BotFather`, envie `/newbot` e copie o token para `TELEGRAM_BOT_TOKEN` no `.env`.
2. Abra o chat do seu novo bot, clique em **Começar** (`/start`) e descubra seu `CHAT_ID`:
   ```bash
   python scripts/telegram_bot.py --discover-chat-id
   ```
3. Cole o `TELEGRAM_CHAT_ID` no `.env` e valide o envio:
   ```bash
   python scripts/telegram_bot.py --test
   ```

**O que é enviado automaticamente (sem precisar deixar o bot rodando):**
- **`paper_trade.py`:** ordens executadas, avisos de ordens puladas/bloqueadas, acionamento do kill switch e **erros operacionais** (falha de rede/API). Se definir `TELEGRAM_NOTIFY_HOLD=1` no `.env`, também envia confirmação em dias sem ordens (`hold`).
- **`paper_report.py`:** envie o comparativo consolidado (e opcionalmente o gráfico PNG) ao final da rodada diária:
  ```bash
  python scripts/paper_report.py --mode local --telegram --telegram-chart
  # Ou envie apenas se houver algum AVISO ou FALHA na auditoria:
  python scripts/paper_report.py --mode local --telegram-on-issue
  ```

**Bot interativo no celular (`--serve`):**
```bash
python scripts/telegram_bot.py --serve
```
O bot responde **apenas** ao `TELEGRAM_CHAT_ID` autorizado e é 100% somente-leitura (nunca envia ordens nem reseta bancos). Comandos no chat:
- `/status [filtro]` — patrimônio, PnL, exposição, drawdown e posições (ex.: `/status local` ou `/status keltner`)
- `/audit [filtro]` — auditoria completa vs. backtest sombra e Buy & Hold BTC
- `/chart [local|testnet]` — gera e envia o gráfico PNG comparativo no chat
- `/orders [N]` — últimas ordens executadas em todos os bancos
- `/ping` e `/help` — healthcheck rápido e lista de comandos

### Rodar todo dia no macOS

A vela diária da Binance fecha às 00:00 UTC (21:00 no horário de Brasília).
Rode o ciclo alguns minutos depois.

**Opção 1 — loop em primeiro plano:**

```bash
python scripts/paper_trade.py --loop --interval-minutes 60
```

O loop verifica de hora em hora se há vela nova; velas já processadas são
ignoradas, e erros de rede são registrados em `paper_state/paper_trading.log`
sem derrubar o processo.

**Opção 2 — cron** (`crontab -e`), todo dia às 21:05:

```cron
5 21 * * * cd /Users/alorencatto/Developer/crypto-trading-lab && .venv/bin/python scripts/paper_trade.py --once >> paper_state/cron.log 2>&1
```

**Opção 3 — launchd:** crie `~/Library/LaunchAgents/com.cryptolab.paper.plist`
com `ProgramArguments` apontando para `.venv/bin/python` e
`scripts/paper_trade.py --once`, `WorkingDirectory` na pasta do projeto e
`StartCalendarInterval` com `Hour` 21 e `Minute` 5; depois rode
`launchctl load ~/Library/LaunchAgents/com.cryptolab.paper.plist`.

## Research Loop com IA

O Research Loop propõe estratégias como um **spec declarativo em JSON**
(`StrategySpec`), sem executar código arbitrário, e avalia cada uma com testes
anti-overfitting antes de aprovar.

### O que um spec pode definir

- `signal_type`: `donchian`, `ema_cross`, `rsi_reversion`, `dual_momentum`, `risk_adj_momentum`, `keltner_breakout`, `supertrend`, `vol_compression_breakout` (com `params` limitados).
- `regime_filter`: `none`, `asset_sma` ou `btc_sma`, com `regime_window` (50–300) e `regime_buffer` opcional (0,00–0,10, banda de histerese em torno da SMA para evitar violinadas).
- `rs_filter`: `none`, `beat_btc` (altcoins só operam quando superam o retorno do BTC em `rs_window` dias, com histerese de 5 pp) ou `fallback_btc` (redireciona a fatia de altcoins mais fracas para o próprio `BTC/USDT`).
- `atr_stop_mult`: stop chandelier por ATR, calculado no fechamento e executado na abertura seguinte.
- `sizing_mode`: `equal` (fatias iguais) ou `inv_vol` (peso inverso à volatilidade de 20 dias), com `target_vol` opcional.

Specs fora dos limites ou com campos desconhecidos são rejeitados pela validação.

### Avaliação

- Treino fixo 2021–2024 e OOS fixo 2025 até a última vela fechada.
- Walk-forward em janelas de 6 meses desde 2022-01-01 (10 janelas), com parâmetros congelados.
- Stress de custos 2× (0,20% de taxa + 0,10% de slippage por lado).
- Teste sem SOL (BTC, ETH, BNB).
- Gates (todos obrigatórios): ≥ 25 trades no período completo e ≥ 8 no OOS; OOS supera
  Buy & Hold BTC em retorno e em drawdown; Sharpe no treino ≥ 0,7; drawdown do período
  completo mais raso que -45%; CAGR no treino sem SOL > 10%; OOS sem SOL supera
  Buy & Hold BTC; OOS com custos 2× supera Buy & Hold BTC e CAGR completo com custos 2× > 0.
- `research_score` premia resiliência no OOS, drawdown menor e robustez sem SOL, não o retorno do treino.

### Comandos

```bash
# Bateria sistemática (22 hipóteses, sem chave de LLM)
python scripts/research_loop.py --mode systematic --fresh

# Rodadas com LLM (configure LLM_API_KEY, LLM_BASE_URL e LLM_MODEL no .env)
python scripts/research_loop.py --mode llm --rounds 5
```

Saídas: `research/experiments.jsonl` (log de auditoria), `research/leaderboard.csv`,
`research/report.md`, `research/specs/*.json`, `research/best_spec.json` e
`results/research_top_vs_baseline.png`.

Sem `--fresh`, novos experimentos são acrescentados ao log; o leaderboard usa o
resultado mais recente de cada nome.

### Paper trading de uma estratégia promovida

```bash
python scripts/paper_trade.py --strategy research_best --once
python scripts/paper_trade.py --spec ema_10_50_btc_sma200 --once
python scripts/paper_trade.py --spec research/specs/donchian_20_10_btc_sma200.json --status
```

Cada spec promovido usa um banco próprio em `paper_state/` (por exemplo
`paper_trading_dual_momentum_30_top2_asset_sma200_atr3.db`), sem mexer no paper
trading das estratégias baseline.

## Atualização do Research Loop: gates mais rígidos, novas famílias e 8 pares

### Gates adicionais

Além dos gates anteriores, uma estratégia só é `APROVADA` se:

- o retorno no OOS (2025–2026) for estritamente positivo;
- o retorno no OOS com custos 2× for estritamente positivo;
- o retorno no OOS sem SOL for estritamente positivo.

Assim, perder menos que o Buy & Hold BTC não basta mais.

### Novas famílias de sinal

- `keltner_breakout`: entra quando o fechamento rompe EMA + `band_mult` × ATR; sai abaixo de EMA − `exit_mult` × ATR (`exit_mult = 0` sai abaixo da própria EMA).
- `risk_adj_momentum`: rotação semanal de momentum ranqueada por `retorno(lookback) / volatilidade(vol_lookback)`, exigindo retorno absoluto positivo.
- `supertrend`: SuperTrend por ATR (`atr_window`, `multiplier`); comprado enquanto a tendência é de alta, caixa quando vira.
- `vol_compression_breakout`: entra quando a largura das bandas de Bollinger esteve recentemente abaixo de um percentil (`squeeze_pct`) e o fechamento rompe a banda superior; sai abaixo da banda média ou pelo stop ATR opcional.

Todas usam apenas velas fechadas e são executadas na abertura seguinte.

### Universo de 8 pares

`scripts/download_data.py` baixa por padrão os 8 pares (`--universe extended`): BTC, ETH, SOL, BNB, LINK, AVAX, ADA e XRP. Use `--universe core4` para baixar só os 4 originais.

Os gates continuam sendo decididos no universo core de 4 pares. Para todas as aprovadas e o top 5, o loop também roda a validação cruzada nos 8 pares e registra `ext8_train_return`, `ext8_oos_return`, `ext8_oos_sharpe` e `ext8_oos_dd` no leaderboard e no relatório.

### Paper trading com 8 pares

```bash
python scripts/paper_trade.py --universe ext8 --strategy research_best --once
```

O padrão é `--universe core4`, que mantém os bancos existentes. O universo `ext8` usa um banco separado em `paper_state/`.

### Comparativo e auditoria automática do paper trading

`scripts/paper_report.py` lê todos os bancos `paper_state/*.db` em modo somente leitura, compara as estratégias lado a lado contra o **backtest sombra** (mesma janela) e o **Buy & Hold de BTC**, e audita automaticamente:

- continuidade das velas processadas (sem buracos);
- reconciliação contábil entre ordens, caixa e posições;
- aderência de ações (`hold`/`rebalance`), pesos-alvo e posições às regras do motor;
- atraso de execução após o fechamento da vela (`00:00 UTC`) e desvio de preço em relação à abertura teórica.

```bash
# Compara e audita todos os bancos em paper_state/ (com preço spot ao vivo)
python scripts/paper_report.py

# Modo offline (usa apenas o cache local em data/, sem acessar a rede)
python scripts/paper_report.py --offline

# Atualiza velas fechadas antes de auditar e falha (exit 1) se houver divergência grave
python scripts/paper_report.py --refresh --strict
```

Saídas geradas em `results/`: `paper_comparison.csv`, `paper_audit_report.json` e `paper_comparison.png`.

## LLM opcional e evolução local

A chave de LLM é opcional. O modo padrão do Research Loop agora é `--mode auto`:

- Se houver LLM configurado (`LLM_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, ou
  `LLM_BASE_URL` apontando para um Ollama local, que não precisa de chave), roda
  `--rounds` rodadas guiadas por LLM.
- Se não houver, mostra "Nenhuma chave de LLM configurada — rodando evolução local sem API"
  e roda `--mode evolve`: mutações locais, limitadas e determinísticas em torno das
  melhores estratégias aprovadas (janelas, stop ATR, janela e tipo de regime, sizing),
  sem repetir specs já presentes em `research/experiments.jsonl`.

```bash
python scripts/research_loop.py                  # auto (padrão)
python scripts/research_loop.py --mode evolve --candidates 12 --seed 42
python scripts/research_loop.py --mode systematic --fresh
python scripts/research_loop.py --mode llm --rounds 5   # exige provedor; sem ele, explica como configurar
```

## Portfólio combinado (ensemble)

Um ensemble combina estratégias pela média ponderada dos pesos-alvo diários de cada
componente (pesos somando 1,0). O combinado é calculado no fechamento de `t` e
executado na abertura de `t+1`; taxas e slippage incidem só sobre o rebalanceamento
líquido do portfólio.

```bash
python scripts/run_ensemble.py
```

Compara `ensemble_2way` (50% keltner_50_20_b25_btc_sma200 + 50% dual_momentum_30_top2_asset_sma200_atr3)
e `ensemble_3way` (34% keltner + 33% dual momentum + 33% ema_10_50_btc_sma200) nos universos
core4 e ext8. Salva os dois em `research/ensembles/`, o melhor (maior Sharpe no OOS,
desempate pelo drawdown OOS mais raso) em `research/ensemble_spec.json`, além de
`research/ensemble_report.md`, `research/ensemble_summary.csv` e
`results/ensemble_vs_components.png`.

Paper trading do ensemble padrão:

```bash
python scripts/paper_trade.py --strategy ensemble --once
python scripts/paper_trade.py --ensemble research/ensembles/ensemble_3way.json --once
python scripts/paper_trade.py --strategy ensemble --universe ext8 --once
```

O ensemble usa o banco `paper_state/paper_trading_ensemble.db` (ou `paper_trading_ensemble_ext8.db`
no universo de 8 pares; na Testnet, `paper_trading_testnet_ensemble.db`).

## Modo de Produção — Binance Spot (`--mode live` e `--dry-run`)

O cliente `LiveClient` (`src/crypto_lab/paper/live.py`) opera somente na API oficial Spot
(`https://api.binance.com`), usando o **mesmo ledger isolado** da Fase 2 (nunca vende
saldos pré-existentes da sua conta que não pertençam à estratégia) e 7 travas:

1. **Chaves dedicadas:** `BINANCE_LIVE_API_KEY` e `BINANCE_LIVE_API_SECRET` (recusa se forem iguais às da Testnet e mascara em qualquer log).
2. **Bloqueio de saque:** consulta `/sapi/v1/account/apiRestrictions` e **aborta** se a chave tiver `enableWithdrawals=True`.
3. **Modo `--dry-run` (risco zero na conta real):** autentica na Binance real e valida cada ordem em `POST /api/v3/order/test` (assinatura, IP, `LOT_SIZE`, `MIN_NOTIONAL`), gravando em `paper_state/paper_trading_live_dryrun_*.db` sem gastar 1 centavo.
4. **Dupla confirmação para dinheiro real:** exige `LIVE_ENABLED=1` no `.env` **e** `--confirm-live` na linha de comando.
5. **Tetos financeiros rígidos:** `LIVE_MAX_CAPITAL_USDT` e `LIVE_MAX_ORDER_USDT` no `.env` (padrão `15 USDT`), além de kill switch mais curto (`--max-drawdown 0.15` = 15%).
6. **Validação prévia contra `MIN_NOTIONAL` da Binance (`5,00 USDT` por ordem):** impede iniciar com um capital tão pequeno (ex.: R$ 10 ≈ 1,75 USDT) que falharia ao comprar ou deixaria saldo preso sem conseguir vender após uma queda.
7. **Recuperação contra queda de rede + Parada de emergência (`--halt`):** consulta `GET /api/v3/order` por `origClientOrderId` antes de repetir qualquer ordem, e bloqueia imediatamente com `paper_trade.py --halt`.

### Capital mínimo físico da Binance Spot (`MIN_NOTIONAL = 5,00 USDT`)

Na Binance Spot, cada ordem nos pares `*/USDT` precisa ter no mínimo **5,00 USDT** (~R$ 29). Considerando a folga de arredondamento (`LOT_SIZE`) e de saída caso o ativo caia até o kill switch de `-15%`:

- **Teste com R$ 0 de risco:** use `--mode live --dry-run` (funciona mesmo com `0 USDT` na conta).
- **Menor capital real viável (`top_k=1`, 1 ativo por vez):** ~**6,50 a 7,00 USDT** (~R$ 37–40).
- **Estratégias `top_k=2` (`equal`, 2 ativos de 50%):** ~**12,50 a 15,00 USDT** (~R$ 72–85) — ex.: `dual_momentum_90_top1_btc_sma200` (1 ativo) ou `risk_mom_20_20_top2_btc150_buf2_invvol__evo_42_1` (2 ativos iguais).
- **Estratégias `inv_vol` ou 4 pares (`25%` por par):** ~**20 a 30 USDT** (~R$ 115–170).

### Checklist antes de ligar com dinheiro real (`--confirm-live`)

1. **API Key na Binance (`prd`):**
   - **Restringir acesso apenas a IPs confiáveis** (obrigatório na Binance para habilitar trading).
   - **Habilitar Leitura** + **Ativar trading Spot, de Margem e de Ações Tokenizadas**.
   - **Manter desmarcados** *Habilitar Saques*, *Habilitar Saques Alpha* e *Permitir Transferência Universal*.
   - Se marcar **Lista de Permissões do Símbolo**, inclua `BTCUSDT`, `ETHUSDT`, `SOLUSDT` e `BNBUSDT` (ou deixe desmarcada).
2. **Saldo livre na carteira Spot:**
   - Tenha pelo menos o valor de `--capital` (ex.: `15,00 USDT`) **livre** na carteira **Spot** (não em Earn/Futuros/ordens abertas).
   - *(Opcional recomendado)* Deixe `~1–2 USDT` em `BNB` com a opção *Usar BNB para pagar taxas (25% de desconto)* ativada na Binance — reduz a taxa de `0,10%` para `0,075%`.
3. **Validar antes no `--dry-run`:**
   - Rode `--mode live --dry-run --once` e `--status` e confirme que a leitura de saldos, filtros e IP passam sem erro.
4. **Ativar a dupla trava e rodar:**
   - No `.env`, defina `LIVE_ENABLED=1` e confira `LIVE_MAX_CAPITAL_USDT` e `LIVE_MAX_ORDER_USDT`.
   - Troque `--dry-run` por `--confirm-live` no comando.
5. **Parada de emergência:** a qualquer momento, `python scripts/paper_trade.py --halt` bloqueia novas compras imediatamente.

### Comandos

```bash
# 1. Validar chave real, IP e filtros no /api/v3/order/test (NÃO gasta dinheiro real)
python scripts/paper_trade.py --mode live --dry-run --spec risk_mom_20_20_top2_btc150_buf2_invvol__evo_42_1 --capital 15 --once

# 2. Operação real com teto rígido (exige LIVE_ENABLED=1 no .env + --confirm-live)
python scripts/paper_trade.py --mode live --confirm-live --spec risk_mom_20_20_top2_btc150_buf2_invvol__evo_42_1 --capital 15 --once

# 3. Conferir status e auditar junto com o paper local
python scripts/paper_trade.py --mode live --spec risk_mom_20_20_top2_btc150_buf2_invvol__evo_42_1 --status
python scripts/paper_report.py --mode live

# 4. Parada de emergência imediata (bloqueia novas compras live) / Liberação
python scripts/paper_trade.py --halt "Pausa manual"
python scripts/paper_trade.py --unhalt
```

## Modo Consultivo para IA (`ai_advisor.py` e `--advisory`)

Se você preferir **não executar ordens automaticamente** e usar o sistema como um **motor de análise que gera um dossiê completo para uma IA te orientar**, use o modo consultivo. Ele calcula todos os indicadores, regimes, distâncias aos gatilhos, últimas 10 velas, amplitude de mercado, histórico OOS e as ordens que cada modelo sugeriria hoje — **sem enviar ordens e sem alterar nenhum saldo**.

### Opção A — Apenas gerar o arquivo `.md` para colar/anexar na sua IA de preferência

```bash
# Consolida TODOS os seus modelos ativos em um único dossiê completo
python scripts/ai_advisor.py --capital 15

# Ou avalia apenas uma estratégia específica direto pelo paper_trade.py (sem operar)
python scripts/paper_trade.py --spec risk_mom_20_20_top2_btc150_buf2_invvol__evo_42_1 --capital 15 --advisory

# Opcional: incluir uma pergunta específica ao final do arquivo
python scripts/ai_advisor.py --capital 15 --question "Faz sentido montar posição parcial ou aguardar a SMA150?"
```

Arquivos gerados:
- `advisory/latest_briefing.md` (sempre atualizado — basta anexar no ChatGPT, Claude, Gemini, etc.)
- `advisory/briefing_YYYY-MM-DD.md` (histórico por data de vela fechada)

### Opção B — Rodar a IA direto no fluxo (`--ask-ai`)

Se configurar um provedor no `.env` (`LLM_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY` ou `Ollama` local em `LLM_BASE_URL=http://localhost:11434/v1`), o comando gera o dossiê **e** já consulta a IA automaticamente:

```bash
python scripts/ai_advisor.py --capital 15 --ask-ai

# Também pode enviar o arquivo .md + a resposta da IA direto para o seu Telegram:
python scripts/ai_advisor.py --capital 15 --ask-ai --telegram

# Ou deixar em uma aba monitorando a virada diária (sem nunca operar, apenas gerando o dossiê novo às 21:00 BRT):
python scripts/ai_advisor.py --capital 15 --telegram --loop --interval-minutes 10
```

A resposta da IA fica salva em `advisory/latest_ai_response.md` (e `advisory/ai_response_YYYY-MM-DD.md`). No bot do Telegram (`telegram_bot.py --serve`), você também pode pedir o arquivo a qualquer momento pelo celular enviando **`/briefing`** (ou **`/ai`** se tiver chave de LLM no `.env`).


## Ações tokenizadas no Spot da Binance

O pacote independente `src/bot` pesquisa bStocks cotados em USDT. Não acessa
o estado nem o executor de `crypto_lab`. Use Python 3.10+ na raiz do projeto.

```bash
python -m pip install -r requirements.txt
PYTHONPATH=src python -m bot.research --symbols AAPLB,NVDAB,TSLAB --days 120 --capital 10000
# Para escolher o arquivo de saída
PYTHONPATH=src python -m bot.main research --symbols AAPLBUSDT,NVDABUSDT --out reports/analise.md
```

Também é possível instalar com `python -m pip install -e .` e omitir `PYTHONPATH=src`.
O arquivo `.env` compartilhado deve conter o par HMAC `BINANCE_API_KEY` e
`BINANCE_API_SECRET` ou o par existente `BINANCE_LIVE_API_KEY` e
`BINANCE_LIVE_API_SECRET`. Mantenha `EXECUTION_ENABLED=false` (padrão).
Use uma chave com permissão apenas de leitura. A única chamada assinada é
`GET /api/v3/account/commission`. Uma falha nessa consulta permite a análise
com taxa simulada e bloqueia aprovação da estratégia afetada.

O universo inicial de tokens com referência de sessão americana fica em
`src/bot/config/__init__.py`. Para incluir outro ativo, confirme o subjacente
e a sessão e acrescente o código base à lista. O catálogo Spot é consultado
a cada execução. Tickers desconhecidos aparecem em Data Gaps. Não há
substituição automática por cripto, contratos perpétuos ou ações tradicionais.

Cada execução grava Markdown e JSON em `reports/` com timestamp UTC por
padrão. Um caminho explícito reutiliza o nome e sobrescreve a saída anterior.
O JSON v1.1 inclui `audit` por símbolo, `strategies` com métricas IS, OOS,
estresses, regimes, parâmetros por janela e impedimentos, e `decision` com
fórmula e critérios. Valores indefinidos são `null`. Não inclui candles brutos.

O teste usa dias completos UTC, com mínimo de 40 dias para simulação.
A sessão de Nova York usa horário de verão, sem calendário de feriados ou
pregões abreviados. Spread e filtros são fotografias atuais. Não há replay do
livro. Limites de participação usam volume anterior e candles sem negócios
não recebem execuções. Os critérios conservadores estão em `research/scorer.py`.
`GO_PAPER` indica elegibilidade para revisão. Os modos `paper` e `live` são
bloqueados neste módulo de pesquisa. Nenhum relatório habilita ordens.

## Previsões experimentais com Kronos

O módulo `crypto_lab.kronos` usa o [Kronos-small](https://github.com/shiyu-coder/Kronos)
pré-treinado para estimar fechamentos a partir do cache OHLCV. Roda separado do
paper trading e da execução de ordens. Para instalar uma vez na raiz com Git e uv:

```bash
git clone https://github.com/shiyu-coder/Kronos.git .vendor/Kronos
git -C .vendor/Kronos checkout --detach 67b630e67f6a18c9e9be918d9b4337c960db1e9a
uv venv --python 3.11 .venv-kronos
uv pip install --python .venv-kronos/bin/python -r .vendor/Kronos/requirements.txt requests
```

Os pesos do modelo e do tokenizer são baixados do Hugging Face na primeira execução.
Por padrão são usadas 400 velas diárias fechadas de BTC/USDT, CPU, semente 42
e a média de 10 trajetórias para cada um dos próximos 7 fechamentos.

```bash
.venv-kronos/bin/python scripts/run_kronos.py
.venv-kronos/bin/python scripts/run_kronos.py --windows 4
.venv-kronos/bin/python scripts/run_kronos.py --symbol ETH/USDT
.venv-kronos/bin/python scripts/run_kronos.py --timeframe 4h --horizon 6
```

A previsão começa após a última vela fechada do CSV local. Confira a data do
cache antes de interpretar o resultado. Cada `timestamp` indica a **abertura UTC**
da vela cujo fechamento é previsto. `cutoff_utc` marca o fim do histórico usado.
O CLI atualiza o CSV com as últimas velas fechadas da Binance antes de prever. Use `--cache-only` para usar somente os dados locais. O Kronos estima o volume financeiro a partir do volume e da média de OHLC.

Com `--windows 4`, as últimas 28 velas são avaliadas em quatro blocos consecutivos
de 7. A cada bloco, o histórico avança até o início dele. O MAE é a média dos
erros absolutos de todos os fechamentos em USDT. A referência mantém o último
fechamento conhecido constante durante cada bloco. Um MAE menor é melhor.

Os CSVs em `results/kronos/` são substituídos por ativo, intervalo e modo.
Use `--output caminho.csv` para guardar outras execuções. Veja também
`--symbol`, `--lookback`, `--samples`, `--seed` e `--device` em `--help`.

## Recomendações BTC/USDT em 15 min

O robô avalia pullbacks long-only em BTC/USDT spot usando somente velas fechadas da
API pública da Binance. A estratégia usa EMA 50 no diário, EMA 20/50 em 1h, retomada
da EMA 20 e da máxima anterior em 15 min, RSI 14 e stop de 1,5 ATR 14. O cálculo de
RSI e ATR usa a suavização de Wilder. O toque é avaliado contra a EMA da própria
vela em cada uma das três velas anteriores.

```bash
# 70% inicial e 30% final, sem otimização, mais o resultado do período inteiro
.venv/bin/python scripts/btc_pullback_15m.py backtest --start 2025-01-01 --end 2026-12-26 --capital 15

# Simulação contínua no terminal. O capital permanece no arquivo de estado entre reinícios.
.venv/bin/python scripts/btc_pullback_15m.py live --capital 15

# Alertas via Telegram, com TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID definidos no .env
.venv/bin/python scripts/btc_pullback_15m.py live --capital 15 --telegram
```

O modo `live` emite alertas de simulação. Não usa chave da Binance nem envia ordens.
Use `--once` para um único ciclo e `--state caminho.json` para iniciar uma simulação
independente. O loop deve ficar em execução em uma máquina disponível 24 h. Após uma
interrupção, ele recupera o estado e verifica saídas em velas perdidas. Apenas a
vela mais recente pode gerar nova recomendação de compra.

O preço da compra no alerta é indicativo. O alerta pede para ignorar o sinal se
o preço superar em mais de 0,15% o fechamento da vela de sinal. A entrada simulada usa a abertura
seguinte, conhecida pelo robô quando essa vela fecha. As saídas são confirmadas
por velas de 15 min fechadas e podem chegar depois do toque no stop ou alvo. O
modelo aplica o stop quando ambos os níveis são tocados na mesma vela e usa a
abertura quando há gap adverso além do stop. A saída por tempo usa o fechamento
da 32ª vela, contando a vela de entrada.

Limites diários usam UTC. A quarta entrada bloqueia novas compras no dia, assim
como perdas realizadas líquidas acumuladas de 3R ou mais. O tamanho da posição
usa 0,5% do patrimônio disponível como risco planejado, com 0,24% de custo
estimado de ida e volta. A simulação aplica 0,10% de taxa e 0,02% de slippage por
lado. O mínimo padrão de 5 USDT usa o filtro `NOTIONAL` retornado pela Binance
para BTC/USDT. A compra é descartada se o valor da entrada ou o valor bruto no
stop estimado, com slippage de venda, ficar abaixo do mínimo. O backtest registra
essas rejeições. O teste no preço do stop não garante o mínimo diante de gaps e
usa a cotação simulada como aproximação do preço de referência da Binance.

O backtest grava resumo, operações e curvas em `results/btc_pullback_15m/`. A
separação cronológica usa a estratégia fixa e começa cada fatia em caixa. As
curvas incluem o valor líquido de liquidação de uma eventual posição aberta na
última vela, enquanto a contagem e o fator de lucro incluem apenas operações
encerradas. O drawdown usa o patrimônio por fechamento de 15 min. Use
`--refresh` para baixar as três séries novamente ou `--offline` para exigir a
cobertura em cache. A aprovação histórica exige pelo menos 100 operações
fechadas, fator de lucro ≥ 1,2, retorno positivo nos 30% finais e drawdown
máximo de 10% no período inteiro. As quatro semanas seguintes são de simulação.


Para isolar custos mantendo cada compra e saída da simulação original, rode
`diagnose --trades-dir <pasta>`. Ele mantém horários, quantidade, motivo e nível
de saída e usa o mesmo R planejado. O CSV apresenta resultados por período,
motivo de saída e faixa do stop. Use `--min-notional 0` no backtest apenas para
reproduzir o histórico anterior ao filtro de ordem mínima.

A opção de backtest `--setup 1h` usa vela de execução de 1h, contexto de 4h e o
mesmo filtro diário. A faixa de 1,5 ATR é de 0,75% a 2,50% e o prazo é de 24 h.
O teste de 2023–2024 usa as velas disponíveis da Binance e aceita somente a hora
ausente às 13:00 UTC de 24/03/2023, durante a suspensão documentada do spot.
Velas com volume zero não permitem entradas ou saídas simuladas.

Para avaliar previsões de um dia à frente nos últimos 28 candles diários fechados,
execute o comando abaixo. Cada previsão usa somente as 400 velas anteriores ao
início do dia previsto. O último candle corresponde a ontem em UTC.

```bash
.venv-kronos/bin/python scripts/run_kronos.py --symbol BTC/USDT --horizon 1 --windows 28 --output results/kronos/BTCUSDT_1d_backtest_28.csv
```

O resultado apresenta MAE e RMSE em USDT, MAPE em porcentagem, erro médio
assinado (bias), acerto de direção e MAE da referência que repete o último
fechamento. O CSV contém cada previsão e o respectivo fechamento observado.
