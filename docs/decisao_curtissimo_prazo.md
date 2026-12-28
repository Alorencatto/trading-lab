# Decisão de Curtíssimo Prazo e Intraday

Data do registro: 28/12/2026 (America/Sao_Paulo).
Status: **NÃO PROMOVER** setups intraday ou de curtíssimo prazo no momento. **NÃO CONSTRUIR** infraestrutura de scalping, market making, arbitragem ou WebSocket.

## Evidência verificada no repositório

- **Pullback de BTC em 15m** (`results/btc_pullback_comparison/report.md`): +4,95% sem custo, -1,48% com taxa maker realista e -14,03% com taxa taker padrão. A vantagem bruta não cobre os custos de execução.
- **Pullback de BTC em 1h** (`results/btc_pullback_comparison/report.md`): -4,21% mesmo sem custo e -14,58% com taxa taker padrão.
- **Rompimento Donchian em 15m** (`results/donchian_15m_btc/STATUS.md`): -88,44% a -98,28% com custos taker; marcado como não promovido.
- **Microestrutura (segundos a minutos):** o laboratório opera hoje apenas com velas OHLCV via REST, sem livro de ofertas, sem fila de execução e sem fluxo agressor. Construir infraestrutura de baixa latência sem hipótese validada adicionaria complexidade operacional sem evidência de retorno líquido.

## Condição para reabrir o tema no futuro

Só retomar pesquisa intraday ou de curtíssimo prazo se surgir uma hipótese nova que cumpra, antes de qualquer engenharia de execução:

1. Vantagem bruta demonstrada acima do custo real de ida e volta (taxa + spread + slippage) para o tipo de ordem previsto (maker ou taker).
2. Validação em período novo e independente, sem contaminação do histórico já examinado.
3. Sensibilidade a atraso de execução e taxa de preenchimento documentada.
