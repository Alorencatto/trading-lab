# Guia das rotinas do Crypto Trading Lab

Este guia descreve os comandos existentes no repositório e o papel de cada um. Os caminhos e parâmetros podem mudar; confirme a ajuda do comando com `--help` quando houver opções. Comandos executados a partir da raiz do projeto.

## Mapa rápido

| Objetivo | Comando recomendado | Efeito principal |
|---|---|---|
| Ciclo diário das carteiras cripto locais | `.venv/bin/python scripts/daily_local.py` | Atualiza dados, processa quatro ledgers locais, audita e gera o dossiê |
| Dossiê consultivo sem atualizar ledgers | `.venv/bin/python scripts/ai_advisor.py --mode local --capital 15 --refresh` | Atualiza dados e análises, sem executar ciclos paper |
| Comparar baselines históricos | `.venv/bin/python scripts/run_baselines.py` | Backtest offline usando caches locais |
| Pesquisar mutações de estratégias | `.venv/bin/python scripts/research_loop.py --mode evolve` | Avalia candidatos e salva leaderboard/relatório |
| Comparar reversão antecipada | `.venv/bin/python scripts/backtest_reversal_v5.py` | Pesquisa histórica V5; não altera carteiras |
| Pesquisar ações tokenizadas bStocks | `PYTHONPATH=src .venv/bin/python -m bot.research ...` | Gera relatório de pesquisa; execução paper/live é bloqueada |

## 1. Cripto: rotina diária recomendada

```bash
cd /Users/alorencatto/Developer/crypto-trading-lab
.venv/bin/python scripts/daily_local.py
open advisory/latest_radar.html
```

O script executa estas etapas em sequência:

1. Atualiza velas fechadas e gera um dossiê preliminar local com capital analítico de 15 USDT.
2. Confere que o radar e os caches de todos os símbolos do fluxo têm a vela UTC esperada (ontem).
3. Obtém preços spot públicos e usa os mesmos dados/preços para processar os ledgers locais das quatro estratégias principais: Keltner, dual momentum, EMA e momentum ajustado ao risco.
4. Registra também a carteira experimental de reversão antecipada V1, fora do consenso principal.
5. Executa auditoria/comparativo dos ledgers e grava o dossiê final.

Saídas principais: `advisory/latest_radar.html`, `advisory/latest_radar.json`, `advisory/latest_briefing.md` e artefatos de auditoria em `results/`. Os bancos das simulações ficam em `paper_state/`. Uma repetição ignora ciclos já processados; se o comando parar no meio, pode ser executado novamente. Se a checagem de vela falhar, pare e investigue os dados antes de interpretar o radar.

Esse fluxo não usa `--mode live`, não conecta à conta para enviar ordens e não agenda execuções por conta própria.

### O que os quatro ledgers principais acompanham

| Especificação | Ideia da regra |
|---|---|
| `keltner_50_20_b25_btc_sma200` | Canal Keltner de entrada/saída, com filtro de regime do BTC pela SMA200; estratégia de tendência mais lenta. |
| `dual_momentum_30_top2_asset_sma200_atr3` | Seleciona até os dois ativos mais fortes no momentum de 30 dias, exige filtro SMA200 por ativo e aplica stop de 3 ATR. |
| `ema_10_50_btc_sma200` | Cruzamento EMA10/EMA50, habilitado apenas quando o BTC está acima da SMA200. |
| `risk_mom_20_20_top2_btc150_buf2_invvol` | Momentum curto e relativo entre ativos, até dois nomes, filtro de regime BTC mais rápido com buffer/histerese e pesos inversos à volatilidade. |

O ledger salva alvo, posições, ordens simuladas, patrimônio e vela processada. Não confunda retorno de backtest, patrimônio paper e sinal do advisor: são medidas com bases e períodos diferentes.

### Dossiê sem atualizar ledgers

```bash
.venv/bin/python scripts/ai_advisor.py --mode local --capital 15 --refresh
```

`--refresh` busca velas fechadas recentes; `--offline` usa o cache existente. O advisor calcula alvos, contexto de mercado e análises auxiliares. Não processa um ciclo de paper trading. `--ask-ai` pede interpretação a um provedor configurado; `--telegram` envia o resultado ao Telegram. `--loop` repete a consulta em intervalos. Leia data da vela, erros e avisos antes do status; uma mudança de alvo é recomendação simulada, não ordem.

### Etapas manuais equivalentes

Use apenas se precisar executar ou depurar partes do ciclo separadamente:

```bash
.venv/bin/python scripts/ai_advisor.py --mode local --capital 15 --refresh
.venv/bin/python scripts/paper_trade.py --mode local --spec keltner_50_20_b25_btc_sma200 --once
.venv/bin/python scripts/paper_trade.py --mode local --spec dual_momentum_30_top2_asset_sma200_atr3 --once
.venv/bin/python scripts/paper_trade.py --mode local --spec ema_10_50_btc_sma200 --once
.venv/bin/python scripts/paper_trade.py --mode local --spec risk_mom_20_20_top2_btc150_buf2_invvol --once
.venv/bin/python scripts/paper_report.py --mode local --refresh
.venv/bin/python scripts/ai_advisor.py --mode local --capital 15 --refresh
```

`paper_trade.py --once` processa a última vela fechada elegível e atualiza um ledger isolado. `--status` consulta estado; `--loop` fica rodando; `--halt`/`--unhalt` controlam a trava; `--reset` zera o estado escolhido e deve ser usado com cautela. `--mode local` é a simulação local. O CLI também oferece testnet e live com salvaguardas, mas esses modos não fazem parte da rotina diária descrita aqui.

`paper_report.py` audita os bancos, compara o paper com backtest sombra e referências, e grava CSV/JSON/PNG em `results/`. Pode limitar por `--mode`, selecionar bancos por `--db`, usar `--offline`, atualizar cache com `--refresh`, imprimir sem gravar com `--no-save` ou falhar no exit code diante de falha usando `--strict`.

## 2. Cripto: coleta de dados e baselines

### Atualizar o cache OHLCV

```bash
.venv/bin/python scripts/download_data.py
.venv/bin/python scripts/download_data.py --universe core4
.venv/bin/python scripts/download_data.py --symbols BTC/USDT ETH/USDT --timeframes 1d 4h
```

Baixa/atualiza histórico Spot em `data/`, mantendo apenas velas fechadas. `core4` é o conjunto BTC, ETH, SOL e BNB; `extended` amplia o universo. Pode-se ajustar símbolos, intervalos e início. Não executa estratégia nem ordem.

### Baselines de longo prazo

```bash
.venv/bin/python scripts/run_baselines.py
```

Compara regras de referência (incluindo Donchian, reversão à média, rotação de momentum e buy-and-hold BTC) nos recortes de treino, validação e histórico completo. Usa cache local, Spot, custo de taxa e slippage configurados no motor. Grava `results/baselines_summary.csv`, `.json` e `results/baselines_equity.png`. É pesquisa, não paper trading.

### Pesquisa/evolução de estratégias

```bash
.venv/bin/python scripts/research_loop.py --mode systematic
.venv/bin/python scripts/research_loop.py --mode evolve --candidates 12 --seed 42
.venv/bin/python scripts/research_loop.py --mode auto
# Opcional, se houver provedor LLM configurado:
.venv/bin/python scripts/research_loop.py --mode llm --rounds 5
```

`systematic` avalia hipóteses pré-definidas; `evolve` muta estratégias de forma local/determinística; `auto` escolhe LLM configurado ou evolução local; `llm` exige configuração de provedor. `--fresh` apaga o histórico `research/experiments.jsonl` antes de começar. O relatório e leaderboard ficam em `research/`; o gráfico comparativo em `results/`. Os candidatos são material de pesquisa e não devem ser promovidos a paper/live apenas por ocuparem o topo do ranking.

### Ensembles

```bash
.venv/bin/python scripts/run_ensemble.py
```

Avalia combinações ponderadas de estratégias e componentes, compara com buy-and-hold, grava resumo/relatório/gráfico e salva o ensemble selecionado em `research/ensemble_spec.json`. A seleção atual usa Sharpe OOS entre candidatos aprovados nos gates e desempate por drawdown. Para paper local, o arquivo selecionado pode ser usado por `scripts/paper_trade.py --strategy ensemble --once`; isso cria/atualiza o ledger de ensemble. Avalie a especificação e o OOS antes de incluí-lo numa rotina recorrente.

## 3. Reversão antecipada: versões experimentais

Todos os comandos abaixo leem os caches de 1d/4h e reconstroem resultados históricos em `results/`. Não alteram ledgers nem o consenso do radar.

```bash
.venv/bin/python scripts/backtest_reversal.py       # comparativo V1/V2
.venv/bin/python scripts/backtest_reversal_v3.py    # famílias e janelas V3
.venv/bin/python scripts/backtest_reversal_v4.py    # comparação V3/V4
.venv/bin/python scripts/backtest_reversal_v5.py    # carteira adaptativa, risco e validações
.venv/bin/python scripts/check_reversal_capital.py # sensibilidade de lote/capital
```

Os relatórios e CSVs vão, respectivamente, para `results/reversal/`, `results/reversal_v3/`, `results/reversal_v4/` e `results/reversal_v5/`. A V5 também calcula estresses, atribuição, walk-forward anual e Monte Carlo; os caminhos e limites usados constam no relatório. `check_reversal_capital.py` é uma análise complementar de viabilidade para capital pequeno e hipóteses de lote/mínimo, não uma reprodução garantida das regras atuais da corretora.

A carteira diária V1 em `paper_state/reversal_v1.jsonl` é separada. V2–V5 são sinais e pesquisas consultivas, não promovidas automaticamente a ledger. Períodos históricos examinados durante o desenvolvimento não são validação prospectiva; compare custos, drawdown, dependência de poucas operações, OOS e estabilidade antes de considerar promoção.

## 4. Estratégias intradiárias e modelos auxiliares cripto

### Donchian 15 minutos

```bash
.venv/bin/python scripts/run_donchian_15m.py --refresh
# ou, para usar cache existente:
.venv/bin/python scripts/run_donchian_15m.py --start 2025-01-01
```

Backtest isolado de BTC/USDT: Donchian em 15m com e sem filtro SMA50 de 4h, controles em 4h/1d e buy-and-hold. O `--refresh` busca dados; sem ele, espera cache existente. Grava trades, resumo e curva diária em `results/donchian_15m_btc/`.

### Pullback BTC 15m/1h

```bash
.venv/bin/python scripts/btc_pullback_15m.py backtest --refresh
.venv/bin/python scripts/btc_pullback_15m.py backtest --offline --setup 1h
.venv/bin/python scripts/btc_pullback_15m.py advisory --capital 10000 --once
```

O subcomando `backtest` avalia setups históricos de BTC/USDT, por padrão a partir de 2025, incorporando capital e mínimo nocional configuráveis. `--refresh` atualiza o cache específico; `--offline` impede rede. O subcomando `advisory` gera sinal consultivo com estado de simulação e pode rodar repetidamente sem `--once`; `--telegram` solicita envio. Os resultados ficam em `results/btc_pullback_15m/`. Não confundir advisory com ordem real.

### Kronos

```bash
.venv-kronos/bin/python scripts/run_kronos.py
.venv-kronos/bin/python scripts/run_kronos.py --symbol ETH/USDT --timeframe 4h --horizon 6
.venv-kronos/bin/python scripts/run_kronos.py --windows 4
```

Usa modelo pré-treinado Kronos para prever fechamentos a partir de OHLCV. Atualiza o cache por padrão; `--cache-only` o mantém offline. Sem `--windows`, grava previsões futuras; com `--windows N`, avalia N janelas históricas. Saída CSV padrão em `results/kronos/`. É uma previsão experimental independente, não sinal integrado às carteiras.

## 5. bStocks (ações tokenizadas na Binance)

```bash
PYTHONPATH=src .venv/bin/python -m bot.research --symbols AAPLB,NVDAB,TSLAB --days 120 --capital 10000
# caminho explícito (cuidado: sobrescreve o mesmo nome se existir)
PYTHONPATH=src .venv/bin/python -m bot.main research --symbols AAPLBUSDT,NVDABUSDT --out reports/analise.md
```

O pacote `src/bot` é isolado de `crypto_lab`. Consulta catálogo/dados Spot de bStocks, audita símbolos e custos, avalia estratégias por janelas, estresses e regimes, calcula impedimentos e emite decisão de elegibilidade. Requer configuração de credenciais de leitura conforme README; a consulta assinada documentada é de comissão. O relatório Markdown/JSON com timestamp UTC é salvo em `reports/`.

Embora o parser aceite `paper` e `live`, o módulo rejeita esses modos: neste momento existe apenas pesquisa. `GO_PAPER` significa elegível para revisão humana, não aprovação automática, execução ou recomendação de compra. O histórico é diário UTC, exige dados suficientes e não reproduz livro de ofertas nem calendário completo de feriados/sessões; consulte Data Gaps e auditoria por símbolo.

## 6. Relatórios e Telegram

```bash
.venv/bin/python scripts/paper_report.py --mode local
.venv/bin/python scripts/ai_advisor.py --mode local --capital 15 --ask-ai
.venv/bin/python scripts/telegram_bot.py --test
.venv/bin/python scripts/telegram_bot.py --serve
```

`paper_report.py` audita/compara ledgers. `ai_advisor.py --ask-ai` envia o dossiê a um provedor de IA configurado; sem esse argumento, só gera a análise local. `telegram_bot.py` é utilitário/bot para status e relatórios, não executor de estratégias. Precisa de token/chat configurados; `--serve` mantém polling ativo e `/briefing` consulta o dossiê. Mensagens externas podem expor conteúdo do relatório: habilite apenas se isso fizer parte do seu fluxo.

## 7. Como avaliar oportunidades

Para cada rotina, registre: data/vela usada, universo e cobertura, custos, período IS/OOS, retorno, Sharpe, drawdown, exposição, número e concentração dos trades, resultados por regime e sensibilidade a atraso/custo. Separe quatro estados:

1. **Pesquisa:** backtest em cache e hipótese ainda não validada.
2. **Candidata:** passou gates históricos e checks de robustez.
3. **Paper:** ledger separado, prospectivo e auditado por tempo suficiente.
4. **Live:** decisão independente com controles, credenciais e limites próprios.

Não misture resultados de universos, calendários ou versões diferentes como se fossem diretamente comparáveis. Regras escolhidas olhando o mesmo recorte de avaliação têm viés de seleção. Uma recomendação de caixa é uma saída válida do modelo, mas não prova por si só que a estratégia ou o processo está calibrado.

## Referências do repositório

- [README](../README.md): instalação, hipóteses e detalhes do projeto.
- `scripts/`: pontos de entrada CLI.
- `src/crypto_lab/`: dados, motor, estratégias, pesquisa, paper, radar e advisory de cripto.
- `src/bot/`: pesquisa de bStocks.
- `paper_state/`: bancos e ledger de simulações; não editar manualmente.
- `results/`, `research/`, `reports/`, `advisory/`: saídas geradas por rotinas.
