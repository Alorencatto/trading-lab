# Regra Congelada de Promoção do Paper Trading

Data de congelamento: 28/12/2026 (America/Sao_Paulo).
Objetivo: definir por escrito, antes de observar qualquer dado novo, os critérios mínimos para avaliar se uma estratégia pode avançar de simulação local para testes controlados adicionais ou revisão de modo live.

## 1. Janela de avaliação estritamente prospectiva

- Somente dados de velas fechadas a partir de **28/12/2026** (`>= 2026-12-28`) contam para decisão de promoção.
- Nenhum resultado até **27/12/2026** (treino, validação ou teste cego de 2025 a 2026) pode ser usado para promover ou trocar a estratégia congelada.
- Regra anticontaminação: estratégias que se destacaram no teste cego de 2025 a 2026 (como a família Keltner 30) **não podem** ser promovidas com base nesse teste. Qualquer candidata precisa cumprir a janela prospectiva completa.

## 2. Estratégias acompanhadas na janela prospectiva

- Referência congelada do Research Loop: `keltner_20_14_b2_x0` (`research/best_spec.json`), em ledger próprio de 10.000 USDT e em ledger de referência de 15 USDT (`cap15`).
- Grupo de controle: as quatro carteiras originais do radar (`keltner_50_20_b25_btc_sma200`, `dual_momentum_30_top2_asset_sma200_atr3`, `ema_10_50_btc_sma200`, `risk_mom_20_20_top2_btc150_buf2_invvol`), preservando o histórico existente.
- Ensemble padrão: `ensemble_diversified` em ledger isolado por slug (`paper_trading_ensemble_diversified.db`).
- Reversões exploratórias de swing: `reversal_v3.jsonl` (BTC RSI-2) e `reversal_v4_20d.jsonl` (lookback 20d), com capital de referência de 15 USDT.

## 3. Critérios objetivos obrigatórios

Uma estratégia só se torna elegível para revisão de promoção quando **todos** os critérios abaixo forem atendidos simultaneamente na janela `>= 2026-12-28`:

1. **Duração e continuidade:** mínimo de **60 dias** contínuos de paper trading (meta de **60 a 90 dias**), sem lacunas de vela (`continuidade_velas` OK).
2. **Pontualidade operacional:** atraso médio de execução **menor ou igual a 10 minutos** após o fechamento de `00:00 UTC` (21:00 BRT), conforme `docs/agendamento_paper.md`.
3. **Auditoria técnica:** `scripts/paper_report.py` com status **OK** (zero `FAIL` e zero `WARN` operacional), reconciliação contábil exata e desvio contra o backtest sombra compatível com o slippage configurado.
4. **Exequibilidade com capital de referência (15 USDT):** nenhuma ordem bloqueada por ficar abaixo do mínimo nocional de 5 USDT na Binance Spot, com a regra explícita de concentração (`filter_small_capital_weights`) auditada sem divergência.
5. **Risco e preservação de capital:** drawdown máximo dentro do limite da carteira (menor que 25% no paper e menor que 15% para qualquer discussão de live), sem acionamento de kill switch.
6. **Resultado líquido e contexto de regime:** retorno líquido positivo após custos (0,10% taxa + 0,05% slippage por lado) ou preservação de capital superior ao Buy & Hold de BTC em regime de baixa documentado, sempre com decomposição por regime (alta, lateral e baixa).

## 4. O que esta regra não autoriza

- Atender aos critérios acima **não** ativa modo live automaticamente.
- O modo live permanece bloqueado por dupla confirmação explícita (`LIVE_ENABLED=1` e `--confirm-live`), com teto de capital e kill switch, dependendo sempre de decisão manual do Augusto.
- Setups intraday (15m e 1h) permanecem fora de promoção, conforme `docs/decisao_curtissimo_prazo.md`.
