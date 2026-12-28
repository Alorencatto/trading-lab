# Dossiê Quantitativo para Análise e Orientação por IA — Crypto Trading Lab

> **MODO CONSULTIVO (SEM EXECUÇÃO):** Nenhuma ordem de compra ou venda foi enviada à corretora e nenhum saldo foi alterado.
> Este documento reúne todos os sinais, indicadores, carteiras e métricas de validação para que a IA analise o cenário e oriente a decisão do operador.

## 1. Contexto Operacional e Regras de Negócio

- **Gerado em:** `2026-12-28 15:01:00 UTC`
- **Última vela diária fechada (`1d`):** abertura `2026-12-27 00:00:00 UTC` · fechamento `2026-12-27 23:59:59 UTC` (21:00 BRT)
- **Fonte dos preços atuais:** preço spot ao vivo (Binance)
- **Capital de referência do operador para execução manual/assistida:** `15,00 USDT`
- **Regras do mercado:** Binance **Spot** apenas (`long` em cripto ou `100% caixa` em `USDT`; **sem alavancagem e sem short**).
- **Premissa anti-lookahead e custos:** sinais calculados no fechamento de `t` para execução na abertura de `t+1`, considerando `0,10%` de taxa + `0,05%` de slippage por operação (`0,30%` ida e volta).
- **Restrição física da Binance Spot (`MIN_NOTIONAL`):** cada ordem individual nos pares `*/USDT` exige valor mínimo de **`5,00 USDT`** (ideal manter folga ≥ `6,25–7,50 USDT` por posição ativa para garantir venda mesmo após eventual drawdown de `-15%`).

---

## 2. Panorama de Mercado: Preços, Retornos Multi-Horizonte, Risco e Volume

| Par | Fech. Vela `t` | Preço Atual | Intradia | Ret 1d | Ret 7d | Ret 20d | Ret 30d | Ret 90d | Ret 180d | DD Topo 365d | Vol 20d (an.) | ATR20 (%) | RS 30d vs BTC | Vol Ratio 20d |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **BTC/USDT** | 49.282,2000 | 48.560,9300 | -1,46% | -0,13% | +6,11% | +3,91% | -17,76% | -40,98% | -15,94% | -49,67% | 64,5% | 5,60% | +0,0 pp | 0,60x |
| **ETH/USDT** | 1.578,9700 | 1.540,1000 | -2,46% | -0,03% | +2,43% | +9,43% | -5,02% | -41,27% | +0,44% | -53,60% | 61,0% | 5,96% | +12,7 pp | 0,60x |
| **SOL/USDT** | 59,7900 | 59,0000 | -1,32% | -0,32% | +0,49% | +1,08% | -16,56% | -49,71% | -18,84% | -59,80% | 57,0% | 6,42% | +1,2 pp | 0,53x |
| **BNB/USDT** | 464,3000 | 457,9000 | -1,38% | -0,62% | +2,88% | +3,12% | -16,30% | -39,22% | -15,04% | -51,61% | 38,8% | 4,90% | +1,5 pp | 0,53x |
| **LINK/USDT** | 7,7040 | 7,4660 | -3,09% | -1,52% | -2,02% | +3,81% | -17,82% | -50,14% | +6,99% | -51,17% | 57,6% | 6,20% | -0,1 pp | 0,62x |
| **AVAX/USDT** | 5,7080 | 5,5750 | -2,33% | -0,89% | -4,58% | +2,44% | -13,70% | -46,23% | -12,70% | -61,82% | 45,9% | 6,40% | +4,1 pp | 0,49x |
| **ADA/USDT** | 0,1237 | 0,1229 | -0,65% | -2,68% | -6,64% | -4,26% | -16,70% | -49,98% | -14,34% | -71,72% | 56,4% | 7,44% | +1,1 pp | 0,81x |
| **XRP/USDT** | 0,7895 | 0,7641 | -3,22% | -1,89% | +1,44% | +0,25% | -16,80% | -47,25% | -24,09% | -67,34% | 51,2% | 5,77% | +1,0 pp | 0,50x |

### Amplitude Interna (Market Breadth) e Correlação

- **Universo monitorado no cache:** `8` pares (BTC/USDT, ETH/USDT, SOL/USDT, BNB/USDT, LINK/USDT, AVAX/USDT, ADA/USDT, XRP/USDT)
- **Ativos acima da `SMA200` (tendência primária de alta):** `0/8` (0,0%)
- **Ativos acima da `EMA50` (tendência intermediária):** `0/8` (0,0%)
- **Ativos com retorno positivo em 20 dias:** `7/8` (87,5%)
- **Correlação média entre pares (últimos 30 dias):** `0,866`

---

## 3. Mapa Técnico de Regimes, Indicadores e Distância Exata aos Gatilhos

*Valores negativos em `Dist. SMA200` ou `Dist. Keltner/Donchian` indicam quanto o ativo está abaixo do nível técnico.*

| Par | SMA150 | SMA200 (Slope 20d) | Dist. SMA200 | EMA10 vs EMA50 | Keltner Compra (`EMA50+2,5ATR`) | Dist. Keltner | Donchian Compra (Máx 20d) | Donchian Saída (Mín 10d) | SuperTrend | RSI(14) / RSI(4) | Squeeze Pctil 120d |
|---|---:|---:|---:|---|---:|---:|---:|---:|---|---:|---:|
| **BTC/USDT** | 70.021,49 | 68.379,75 (-3,2%) | -27,93% | 48.188,14 < 55.249,94 (BAIXA) | 62.154,46 | -20,71% | 51.100,24 | 43.817,80 | BAIXA | 47,5 / 64,3 | 50% |
| **ETH/USDT** | 2.124,76 | 2.036,31 (-1,9%) | -22,46% | 1.543,41 < 1.677,10 (BAIXA) | 1.912,27 | -17,43% | 1.625,73 | 1.355,77 | BAIXA | 52,3 / 66,2 | 60% |
| **SOL/USDT** | 88,40 | 84,98 (-2,0%) | -29,64% | 59,68 < 68,05 (BAIXA) | 77,65 | -23,00% | 63,27 | 54,01 | BAIXA | 44,9 / 48,4 | 23% |
| **BNB/USDT** | 644,75 | 627,80 (-2,9%) | -26,04% | 458,79 < 518,39 (BAIXA) | 575,31 | -19,30% | 476,00 | 428,10 | BAIXA | 45,3 / 60,5 | 22% |
| **LINK/USDT** | 10,49 | 9,87 (-1,1%) | -21,97% | 7,75 < 8,54 (BAIXA) | 9,73 | -20,85% | 8,12 | 6,93 | BAIXA | 45,5 / 40,5 | 27% |
| **AVAX/USDT** | 7,82 | 7,51 (-3,1%) | -23,96% | 5,83 < 6,51 (BAIXA) | 7,42 | -23,07% | 6,22 | 5,54 | BAIXA | 41,3 / 30,9 | 1% |
| **ADA/USDT** | 0,19 | 0,18 (-4,3%) | -32,43% | 0,13 < 0,14 (BAIXA) | 0,17 | -26,11% | 0,15 | 0,12 | BAIXA | 40,2 / 29,2 | 3% |
| **XRP/USDT** | 1,17 | 1,15 (-3,9%) | -31,51% | 0,79 < 0,89 (BAIXA) | 1,01 | -21,75% | 0,83 | 0,73 | BAIXA | 44,5 / 46,2 | 18% |

---

## 4. Ação de Preço Recente (Últimas 10 Velas Diárias Fechadas)

| Data (UTC) | BTC Open | BTC High | BTC Low | BTC Close | BTC % | ETH Close (%) | SOL Close (%) | BNB Close (%) | BTC Vol/MA20 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `2026-12-18` | 44.843,36 | 46.222,00 | 43.817,80 | **45.741,63** | +2,00% | 1.515,79 (+5,4%) | 57,73 (+2,9%) | 443,00 (+1,7%) | 0,63x |
| `2026-12-19` | 45.741,62 | 47.478,00 | 45.712,16 | **47.076,66** | +2,92% | 1.564,01 (+3,2%) | 60,30 (+4,5%) | 454,50 (+2,6%) | 0,39x |
| `2026-12-20` | 47.076,65 | 47.442,16 | 45.738,00 | **46.442,97** | -1,35% | 1.541,58 (-1,4%) | 59,50 (-1,3%) | 451,30 (-0,7%) | 0,35x |
| `2026-12-21` | 46.442,96 | 46.472,66 | 44.468,00 | **45.047,52** | -3,00% | 1.487,46 (-3,5%) | 58,03 (-2,5%) | 441,40 (-2,2%) | 0,48x |
| `2026-12-22` | 45.047,52 | 49.588,00 | 44.640,09 | **48.033,77** | +6,63% | 1.546,79 (+4,0%) | 60,41 (+4,1%) | 461,20 (+4,5%) | 0,75x |
| `2026-12-23` | 48.033,77 | 48.146,68 | 46.132,61 | **47.067,71** | -2,01% | 1.526,26 (-1,3%) | 59,24 (-1,9%) | 454,00 (-1,6%) | 0,59x |
| `2026-12-24` | 47.067,70 | 49.964,84 | 46.889,68 | **49.212,94** | +4,56% | 1.560,90 (+2,3%) | 61,22 (+3,3%) | 464,00 (+2,2%) | 0,89x |
| `2026-12-25` | 49.212,94 | 50.704,68 | 49.100,00 | **49.907,12** | +1,41% | 1.589,23 (+1,8%) | 61,38 (+0,3%) | 467,90 (+0,8%) | 0,84x |
| `2026-12-26` | 49.907,11 | 50.143,45 | 48.688,00 | **49.345,75** | -1,12% | 1.579,52 (-0,6%) | 59,98 (-2,3%) | 467,20 (-0,1%) | 0,55x |
| `2026-12-27` | 49.346,40 | 50.419,29 | 48.915,44 | **49.282,20** | -0,13% | 1.578,97 (-0,0%) | 59,79 (-0,3%) | 464,30 (-0,6%) | 0,60x |

---

## 5. Consenso dos Modelos e Recomendações de Alocação Hoje

| Modelo | Origem | Ação Sugerida | BTC | ETH | SOL | BNB | Caixa USDT | Patrimônio Atual | PnL | DD Atual |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `donchian_1d (local)` | Banco `paper_trading.db` | MANTER (HOLD) | 0,0% | 0,0% | 0,0% | 0,0% | **100,0%** | 10.000,00 | +0,00% | 0,00% |
| `dual_momentum_30_top2_asset_sma200_atr3 (local)` | Banco `paper_trading_dual_momentum_30_top2_asset_sma200_atr3.db` | MANTER (HOLD) | 0,0% | 0,0% | 0,0% | 0,0% | **100,0%** | 10.000,00 | +0,00% | 0,00% |
| `ema_10_50_btc_sma200 (local)` | Banco `paper_trading_ema_10_50_btc_sma200.db` | MANTER (HOLD) | 0,0% | 0,0% | 0,0% | 0,0% | **100,0%** | 10.000,00 | +0,00% | 0,00% |
| `ensemble_3way (local)` | Banco `paper_trading_ensemble.db` | MANTER (HOLD) | 0,0% | 0,0% | 0,0% | 0,0% | **100,0%** | 10.000,00 | +0,00% | 0,00% |
| `keltner_50_20_b25_btc_sma200 (local)` | Banco `paper_trading_keltner_50_20_b25_btc_sma200.db` | MANTER (HOLD) | 0,0% | 0,0% | 0,0% | 0,0% | **100,0%** | 10.000,00 | +0,00% | 0,00% |
| `risk_mom_20_20_top2_btc150_buf2_invvol (local)` | Banco `paper_trading_risk_mom_20_20_top2_btc150_buf2_invvol.db` | MANTER (HOLD) | 0,0% | 0,0% | 0,0% | 0,0% | **100,0%** | 10.000,00 | +0,00% | 0,00% |
| **MÉDIA DE CONSENSO (6 modelos)** | — | — | **0,0%** | **0,0%** | **0,0%** | **0,0%** | **100,0%** | — | — | — |

---

## 6. Diagnóstico Detalhado e Ordens Sugeridas por Modelo (Não Executadas)

### 6.1. `donchian_1d (local)` — Ação: **HOLD**

- **Carteira Atual (Banco `paper_trading.db`):** Patrimônio `10.000,00 USDT` (inicial `10.000,00`, PnL `+0,00%`) · Caixa `10.000,00 USDT` · Posições `0,00 USDT` · DD `0,00%` (limite kill switch `-25,00%`, inativo) · Última vela gravada: `2026-12-27 00:00:00`
- **Posições abertas no momento:** Nenhuma (100% em CAIXA USDT).
- Estratégia baseline `donchian_1d` em velas diárias (`1d`).
- **Movimentações sugeridas:** **Nenhuma ordem (MANTER / HOLD).** Pesos-alvo não mudaram.

### 6.2. `dual_momentum_30_top2_asset_sma200_atr3 (local)` — Ação: **HOLD**

- **Histórico Auditado (Backtest):** Status=`APROVADA` · Score=`3,654` · Treino (2021–24)=`+105,75%` (Sharpe `0,76`, DD `-34,33%`) · **OOS (2025–26)=`+29,50%`** (Sharpe `0,70`, DD `-16,59%`) · Ex-SOL OOS=`+19,01%` · Custos 2× OOS=`+24,50%` · 8 Pares OOS=`+3,55%`
- **Carteira Atual (Banco `paper_trading_dual_momentum_30_top2_asset_sma200_atr3.db`):** Patrimônio `10.000,00 USDT` (inicial `10.000,00`, PnL `+0,00%`) · Caixa `10.000,00 USDT` · Posições `0,00 USDT` · DD `0,00%` (limite kill switch `-25,00%`, inativo) · Última vela gravada: `2026-12-27 00:00:00`
- **Posições abertas no momento:** Nenhuma (100% em CAIXA USDT).
- Hipótese: Momentum semanal com filtro por ativo e stop de 3 ATR.
- Configuração: família=`dual_momentum` (lookback=30, top_k=2) | regime=`asset_sma` (janela=200, buffer=0.0%) | força_relativa=`none` (30d) | stop_atr=3.0 | sizing=`equal`
- Calendário de rotação semanal: vela fechada é de **domingo** (DIA DE REAVALIAÇÃO SEMANAL).
- Ranking atual (dual_momentum): 1º ETH (score=-5,02, ret30d=-5,02%), 2º BNB (score=-16,30, ret30d=-16,30%), 3º SOL (score=-16,56, ret30d=-16,56%), 4º BTC (score=-17,76, ret30d=-17,76%).
- **Movimentações sugeridas:** **Nenhuma ordem (MANTER / HOLD).** Pesos-alvo não mudaram.

### 6.3. `ema_10_50_btc_sma200 (local)` — Ação: **HOLD**

- **Histórico Auditado (Backtest):** Status=`APROVADA` · Score=`3,625` · Treino (2021–24)=`+187,61%` (Sharpe `1,01`, DD `-33,25%`) · **OOS (2025–26)=`+28,86%`** (Sharpe `0,61`, DD `-16,85%`) · Ex-SOL OOS=`+45,18%` · Custos 2× OOS=`+26,99%` · 8 Pares OOS=`+5,41%`
- **Carteira Atual (Banco `paper_trading_ema_10_50_btc_sma200.db`):** Patrimônio `10.000,00 USDT` (inicial `10.000,00`, PnL `+0,00%`) · Caixa `10.000,00 USDT` · Posições `0,00 USDT` · DD `0,00%` (limite kill switch `-25,00%`, inativo) · Última vela gravada: `2026-12-27 00:00:00`
- **Posições abertas no momento:** Nenhuma (100% em CAIXA USDT).
- Hipótese: Cruzamento rápido só a favor do regime de alta do BTC.
- Configuração: família=`ema_cross` (fast=10, slow=50) | regime=`btc_sma` (janela=200, buffer=0.0%) | força_relativa=`none` (30d) | stop_atr=nenhum | sizing=`equal`
- Filtro Macro BTC: **DESLIGADO / BLOQUEANDO COMPRAS** (BTC=49.282,20 abaixo da SMA200=68.379,75; precisa fechar acima de 68.379,75 [+38,8%] para liberar entradas).
- **Movimentações sugeridas:** **Nenhuma ordem (MANTER / HOLD).** Pesos-alvo não mudaram.

### 6.4. `ensemble_3way (local)` — Ação: **HOLD**

- **Histórico Auditado (Backtest):** Status=`APROVADA` · Score=`—` · Treino (2021–24)=`+164,41%` (Sharpe `1,05`, DD `-29,22%`) · **OOS (2025–26)=`+27,20%`** (Sharpe `0,66`, DD `-13,14%`) · Ex-SOL OOS=`+34,98%` · Custos 2× OOS=`+24,39%` · 8 Pares OOS=`+5,26%`
- **Carteira Atual (Banco `paper_trading_ensemble.db`):** Patrimônio `10.000,00 USDT` (inicial `10.000,00`, PnL `+0,00%`) · Caixa `10.000,00 USDT` · Posições `0,00 USDT` · DD `0,00%` (limite kill switch `-25,00%`, inativo) · Última vela gravada: `2026-12-27 00:00:00`
- **Posições abertas no momento:** Nenhuma (100% em CAIXA USDT).
- Portfólio combinado (3 sub-modelos): 34% keltner_50_20_b25_btc_sma200 + 33% dual_momentum_30_top2_asset_sma200_atr3 + 33% ema_10_50_btc_sma200
- Componente 34% `keltner_50_20_b25_btc_sma200` (keltner_breakout) votou: 100% CAIXA
- Componente 33% `dual_momentum_30_top2_asset_sma200_atr3` (dual_momentum) votou: 100% CAIXA
- Componente 33% `ema_10_50_btc_sma200` (ema_cross) votou: 100% CAIXA
- **Movimentações sugeridas:** **Nenhuma ordem (MANTER / HOLD).** Pesos-alvo não mudaram.

### 6.5. `keltner_50_20_b25_btc_sma200 (local)` — Ação: **HOLD**

- **Histórico Auditado (Backtest):** Status=`APROVADA` · Score=`3,823` · Treino (2021–24)=`+174,65%` (Sharpe `1,02`, DD `-25,74%`) · **OOS (2025–26)=`+22,29%`** (Sharpe `0,56`, DD `-11,75%`) · Ex-SOL OOS=`+42,10%` · Custos 2× OOS=`+20,71%` · 8 Pares OOS=`+2,94%`
- **Carteira Atual (Banco `paper_trading_keltner_50_20_b25_btc_sma200.db`):** Patrimônio `10.000,00 USDT` (inicial `10.000,00`, PnL `+0,00%`) · Caixa `10.000,00 USDT` · Posições `0,00 USDT` · DD `0,00%` (limite kill switch `-25,00%`, inativo) · Última vela gravada: `2026-12-27 00:00:00`
- **Posições abertas no momento:** Nenhuma (100% em CAIXA USDT).
- Hipótese: Keltner mais lento, só com BTC em alta estrutural.
- Configuração: família=`keltner_breakout` (ema_window=50, atr_window=20, band_mult=2.5, exit_mult=0.5) | regime=`btc_sma` (janela=200, buffer=0.0%) | força_relativa=`none` (30d) | stop_atr=nenhum | sizing=`equal`
- Filtro Macro BTC: **DESLIGADO / BLOQUEANDO COMPRAS** (BTC=49.282,20 abaixo da SMA200=68.379,75; precisa fechar acima de 68.379,75 [+38,8%] para liberar entradas).
- **Movimentações sugeridas:** **Nenhuma ordem (MANTER / HOLD).** Pesos-alvo não mudaram.

### 6.6. `risk_mom_20_20_top2_btc150_buf2_invvol (local)` — Ação: **HOLD**

- **Histórico Auditado (Backtest):** Status=`APROVADA` · Score=`5,044` · Treino (2021–24)=`+342,35%` (Sharpe `1,23`, DD `-37,34%`) · **OOS (2025–26)=`+62,82%`** (Sharpe `1,01`, DD `-17,35%`) · Ex-SOL OOS=`+75,42%` · Custos 2× OOS=`+56,51%` · 8 Pares OOS=`+16,68%`
- **Carteira Atual (Banco `paper_trading_risk_mom_20_20_top2_btc150_buf2_invvol.db`):** Patrimônio `10.000,00 USDT` (inicial `10.000,00`, PnL `+0,00%`) · Caixa `10.000,00 USDT` · Posições `0,00 USDT` · DD `0,00%` (limite kill switch `-25,00%`, inativo) · Última vela gravada: `2026-12-27 00:00:00`
- **Posições abertas no momento:** Nenhuma (100% em CAIXA USDT).
- Hipótese: Momentum curto ajustado ao risco com histerese no regime BTC e teto de vol 70%.
- Configuração: família=`risk_adj_momentum` (lookback=20, vol_lookback=20, top_k=2) | regime=`btc_sma` (janela=150, buffer=2.0%) | força_relativa=`none` (30d) | stop_atr=nenhum | sizing=`inv_vol` (target_vol=70%)
- Filtro Macro BTC: **DESLIGADO / BLOQUEANDO COMPRAS** (BTC=49.282,20 abaixo da SMA150=70.021,49; precisa fechar acima de 71.421,92 [+44,9%] para liberar entradas).
- Calendário de rotação semanal: vela fechada é de **domingo** (DIA DE REAVALIAÇÃO SEMANAL).
- Ranking atual (risk_adj_momentum): 1º ETH (score=2,95, ret20d=+9,43%), 2º BNB (score=1,53, ret20d=+3,12%), 3º BTC (score=1,16, ret20d=+3,91%), 4º SOL (score=0,36, ret20d=+1,08%).
- **Movimentações sugeridas:** **Nenhuma ordem (MANTER / HOLD).** Pesos-alvo não mudaram.

---

## 7. Tradução Prática para o Seu Capital de Operação (`15,00 USDT`)

| Modelo | Alocação Sugerida para o Seu Capital | Viabilidade na Binance Spot (`MIN_NOTIONAL = 5,00 USDT`) |
|---|---|---|
| `donchian_1d (local)` | 100% em CAIXA (`15,00 USDT` livres) | Nenhuma ordem necessária hoje |
| `dual_momentum_30_top2_asset_sma200_atr3 (local)` | 100% em CAIXA (`15,00 USDT` livres) | Nenhuma ordem necessária hoje |
| `ema_10_50_btc_sma200 (local)` | 100% em CAIXA (`15,00 USDT` livres) | Nenhuma ordem necessária hoje |
| `ensemble_3way (local)` | 100% em CAIXA (`15,00 USDT` livres) | Nenhuma ordem necessária hoje |
| `keltner_50_20_b25_btc_sma200 (local)` | 100% em CAIXA (`15,00 USDT` livres) | Nenhuma ordem necessária hoje |
| `risk_mom_20_20_top2_btc150_buf2_invvol (local)` | 100% em CAIXA (`15,00 USDT` livres) | Nenhuma ordem necessária hoje |

---

## Radar local · 4/4 em caixa · alvo
Se houver pendências, suspenda a conclusão operacional. Diferencie alvo de ordem e de posição real.
Entre os quatro pares principais, 0/4 acima da SMA200, 0/4 acima da SMA50 e 4/4 positivos em 20 dias.

### Carteiras principais

- Variação do alvo desde ontem em pontos percentuais. Os ciclos são simulados.
- Três modelos usam filtros do BTC. A concordância entre eles não equivale a votos independentes.

Modelo | Alvo | Variação | Ciclos | Auditoria | Atraso
--- | --- | --- | --- | --- | ---
Keltner | 100% USDT | Sem mudança | 2 | WARN | 501 min
Dual momentum | 100% USDT | Sem mudança | 2 | WARN | 502 min
EMA 10/50 | 100% USDT | Sem mudança | 2 | WARN | 502 min
Momentum ajustado ao risco | 100% USDT | Sem mudança | 2 | WARN | 502 min

### Reversão V5 · V3 e V4 20d

- Caixa · USDT · exposição projetada 0,00%. Nenhuma entrada nova.
- Amplitude 0/3 · meta anual de volatilidade 30,00%. Uma única posição, até 50% na entrada.
- Simulação desde 2023-01-01 · 16,46 USDT · retorno 9,72% · queda máxima -7,01%.
- Resultado bruto 2,680 USDT, taxas 0,814, slippage 0,407 e líquido 1,458.
- Limites abaixo para o capital de referência, mesmo sem sinal. O Z-Score acima de −0,5 reduz o tamanho em 20%. Zero indica lote inviável.
- Pesquisa local fora do consenso. O alvo usa a carteira histórica simulada e preços de fechamento. A execução teórica reavalia o lote na abertura.

Ativo | Z 20d | Vol. anual | VaR 95% | VaR 99% | ES 95% | ES 99% | Limite USDT
--- | --- | --- | --- | --- | --- | --- | ---
BTC/USDT | 1,15 | 64,51% | 3,92% | 7,67% | 6,84% | 12,12% | 5,42
ETH/USDT | 1,24 | 61,03% | 4,52% | 7,83% | 6,90% | 10,36% | 5,84
BNB/USDT | 1,25 | 38,82% | 3,76% | 7,76% | 7,07% | 12,58% | 5,57

### V5 · risco e cenários

- Perda diária projetada na carteira · VaR 95% de 0,00%, VaR 99% de 0,00%, ES 95% de 0,00% e ES 99% de 0,00%.
- VaR é o quantil da perda diária e ES é a média das piores perdas. Janela de até 180 dias. Choques instantâneos em USDT, sem execução de stop.
- Monte Carlo · 5000 trajetórias de 365 dias, blocos de 14 dias. Retornos P5, mediana e P95 de -6,82%, 2,37% e 12,28%. 34,1% terminaram em perda. Reamostragem histórica, sem garantia futura.

Choque | Posição atual | Após sinal | Referência 50% BTC
--- | --- | --- | ---
Queda de 10% | 0,00 | 0,00 | -0,75
Queda de 20% | 0,00 | 0,00 | -1,50
Queda de 30% | 0,00 | 0,00 | -2,25
BTC −10%, ETH −20%, BNB −25% | 0,00 | 0,00 | -0,75
Alta de 15% | 0,00 | 0,00 | 1,12

### Reversão v4 · BTC, ETH e BNB

- Caixa · USDT · exposição simulada de 0%.
- 0/3 acima da SMA100. Exige ao menos dois. Última entrada histórica em 2026-10-26.
- Candidatos acima da SMA100 com RSI2 abaixo de 15, entre os dois maiores retornos em 30 dias e volume de 0,5× a 1,5× a mediana dos 20 dias anteriores.
- Escolhe o mais forte entre os elegíveis e mantém no máximo um ativo. Mesmas saídas da V3. Modelo experimental fora do consenso e sem ordens.

Ativo | Acima da SMA100 | RSI2 | Retorno 30d | Volume | Elegível
--- | --- | --- | --- | --- | ---
BTC/USDT | Não | 55,68 | -17,76% | 0,57× | Não
ETH/USDT | Não | 63,90 | -5,02% | 0,59× | Não
BNB/USDT | Não | 42,83 | -16,30% | 0,53× | Não

### Reversão v3 · correção em tendência de alta

- Caixa · alvo simulado de 0% em BTC. Última entrada histórica em 2026-10-29.
- Entrada exige BTC acima da SMA100 e RSI de dois dias abaixo de 15. Fechamento de 49.282,20 USDT, SMA100 de 68.780,47 USDT e RSI de 55,68.
- Saída ao fechar acima da SMA5 (48.963,14 USDT), atingir o stop móvel de 2,5 ATR no fechamento ou completar cinco dias.
- Estudo selecionado entre 20 combinações com dados de 2025–2026. Fora do consenso e sem ordens. Acompanhar em dados novos.

### Reversão antecipada v1 · BTC

- Carteira experimental em caixa em 2026-12-27 · 15,00 USDT de 15,00 iniciais. Aguarda nova entrada, sem reproduzir compras passadas.
- Simulação histórica · Manter posição · alvo BTC 50% · último sinal de entrada em 2026-12-22.
- Modelo experimental fora do consenso. Não usar como orientação de compra ou venda.
- BTC fechou em 49.282,20 USDT · EMA10 em 48.188,14 · 4/4 acima da EMA10.
- Na última entrada, BTC fechou a 48.033,77 acima da máxima de cinco dias (47.478,00). Queda prévia de 47,63%, volume de 1,16× a mediana e 4/4 acima da EMA10.
- Saída simulada se o fechamento perder a EMA10, atingir o stop móvel (hoje 44.230,86 USDT) ou completar 15 dias. A avaliação é diária.
- Retornos históricos após custos. Caixa rende 0%. BTC representa compra e manutenção com 50% ou 100% do capital. Operações abertas são marcadas a mercado. Amostra exploratória.

Período | Encerradas | Retorno | Custos 2× | Queda máxima | 50% BTC | 100% BTC
--- | --- | --- | --- | --- | --- | ---
2021-03-12 a 2024-12-31 | 27 | 2,43% | -1,64% | -21,15% | 30,91% | 61,73%
2025-01-01 a 2026-12-27 | 10 + 1 aberta | -12,32% | -13,69% | -14,32% | -23,74% | -47,41%

### Reversão v2 · comparação histórica

- Caixa · queda excessiva · alvo simulado 0% em BTC. Sem carteira própria e fora do consenso.
- Maior queda observada nos dez dias anteriores contra o pico móvel de 60 dias · 46,67%. A faixa de entrada é de 15% a 30%.
- A v2 também sai se o fechamento voltar ao nível rompido ou abaixo dele, ou se não superar o fechamento do sinal após três dias.
- Resultados exploratórios após custos. O período desde 2025 já havia sido examinado para a v1.

Período | Retorno v1 | Retorno v2 | Queda máxima v2 | Custos 2× v2 | Fechadas v2
--- | --- | --- | --- | --- | ---
2021-03-12 a 2024-12-31 | 2,43% | 29,29% | -8,79% | 24,89% | 23
2025-01-01 a 2026-12-27 | -12,32% | -5,30% | -5,70% | -6,43% | 8

### Próximo fechamento diário

- SMA200 do BTC em 20 dias -3,16%. Volatilidade de 20 dias no percentil 88 das últimas 365 observações.
- Keltner e EMA exigem BTC acima da SMA200. Dual momentum aplica o filtro por ativo. O filtro de risco do BTC reativa acima de 71.480,35 USDT (SMA150 +2%).
- Limiares aproximados para a próxima vela, recalculados com a média móvel. Passar no filtro não garante entrada. Volume relativo aos 20 dias anteriores.

Ativo | Fechamento | Máxima 20d | Limiar SMA200 | Até o limiar | Volume
--- | --- | --- | --- | --- | ---
BTC/USDT | 49.282,20 | 51.100,24 | 68.403,64 | 38,80% | 0,56×
ETH/USDT | 1.578,97 | 1.625,73 | 2.038,14 | 29,08% | 0,56×
SOL/USDT | 59,79 | 63,27 | 85,07 | 42,29% | 0,50×
BNB/USDT | 464,30 | 476,00 | 627,91 | 35,24% | 0,49×

### Rompimentos sustentados

- Fechamento acima da máxima dos 20 dias anteriores. Entrada na abertura seguinte e saída no quinto fechamento após o sinal, com custos. Eventos do mesmo dia podem estar correlacionados.
- Últimos 20 dias com desfecho conhecido · Sem eventos concluídos
- 20 dias anteriores · Sem eventos concluídos

### Quanto custou ficar em caixa?

- Histórico desde 2021-01-01. Retorno hipotético de comprar BTC na abertura após a transição dos quatro modelos para caixa e vender sete dias depois, contra USDT sem rendimento.
- Após a transição · 23 casos · 47,8% positivos · mediana -0,15%
- Transições desde 2025 · 8 casos · 25,0% positivos · mediana -3,80%
- Com custos dobrados na série completa · 23 casos · 39,1% positivos · mediana -0,45%
- Sem filtro, a cada sete dias · 283 casos · 49,1% positivos · mediana -0,04%
- Janelas completas sem sobreposição dentro de cada série. Custo de 0,15% por ponta. Inclui o período de seleção dos modelos. Estudo descritivo, sem validação prospectiva. Dias consecutivos em caixa não contam como novas transições.

### Alertas das carteiras

- Keltner · Último ciclo rodou 501 min após o fechamento da vela (verifique sleep/horário às 21:00 BRT).
- Dual momentum · Último ciclo rodou 502 min após o fechamento da vela (verifique sleep/horário às 21:00 BRT).
- EMA 10/50 · Último ciclo rodou 502 min após o fechamento da vela (verifique sleep/horário às 21:00 BRT).
- Momentum ajustado ao risco · Último ciclo rodou 502 min após o fechamento da vela (verifique sleep/horário às 21:00 BRT).

## 8. Pedido de Análise para a IA

Com base em todos os dados quantitativos, indicadores, ação de preço recente e histórico OOS acima, atue como meu **Consultor Quantitativo e Gestor de Risco Spot** e me oriente respondendo:

1. **Leitura do Cenário Atual:** qual é o diagnóstico objetivo da estrutura de mercado hoje (tendência primária, força de curto prazo, volatilidade, volume e amplitude)?
2. **Avaliação das Recomendações dos Modelos:** faz sentido seguir exatamente a recomendação atual dos modelos acima hoje, ou há algum risco/nuance nos dados (proximidade de gatilho, exaustão de RSI, compressão de volatilidade, falta de volume ou restrição de `MIN_NOTIONAL` para meu capital) que exige cautela?
3. **O Que Fazer Agora (Plano Prático para `15,00 USDT`):** qual é a sua recomendação direta para hoje (ficar em caixa, comprar, vender ou aguardar confirmação)?
4. **Gatilhos de Monitoramento:** quais níveis exatos de fechamento diário no `BTC/USDT` e nos demais pares mudariam nossa postura nos próximos dias?
