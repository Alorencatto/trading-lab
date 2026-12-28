"""Small, explicit catalog of long-only spot research hypotheses.

The parameter grids are intentionally small: selection is done inside each
walk-forward training window, never using the subsequent test window.
"""

STRATEGIES = (
    {
        "name": "Rompimento de máxima",
        "key": "breakout",
        "timeframe": "1d",
        "hypothesis": "Rompimentos podem acompanhar a reação a resultados corporativos. Pouca profundidade fora do pregão pode criar falsos rompimentos. Saída abaixo da mínima dos últimos exit dias.",
        "grid": ({"lookback": 10, "exit": 5}, {"lookback": 20, "exit": 10}),
    },
    {
        "name": "VWAP da sessão regular",
        "key": "vwap",
        "timeframe": "15m",
        "hypothesis": "Com o mercado americano aberto, desvios abaixo da VWAP podem reverter com a liquidez do subjacente. Notícias podem prolongar a queda. Sair ao recuperar a VWAP ou às 16h de NY.",
        "grid": ({"band_bps": 10, "max_spread_bps": 20},
                 {"band_bps": 20, "max_spread_bps": 20}),
    },
    {
        "name": "Pullback diário",
        "key": "pullback",
        "timeframe": "1d",
        "hypothesis": "O fechamento diário reduz ruído do livro, mas uma queda após balanço pode persistir. Comprar queda superior a dip acima da média de trend dias. Sair ao recuperar a média de 5 dias, cair 6% desde o sinal ou atingir 10 dias.",
        "grid": ({"trend": 30, "dip": 0.01}, {"trend": 50, "dip": 0.02}),
    },
    {
        "name": "Rotação de momentum relativo",
        "key": "rotation",
        "timeframe": "1d",
        "hypothesis": "A liderança relativa pode persistir entre balanços. A banda evita trocas caras, mas atrasa a reação a reversões. Manter líder positivo acima da média de 20 dias, trocar se a vantagem superar band e sair se perder elegibilidade.",
        "grid": ({"lookback": 20, "band": 0.02}, {"lookback": 40, "band": 0.05}),
    },
)
