# Agendamento do Paper Trading Diário

Este documento explica como agendar `scripts/daily_local.py` logo após o fechamento da vela diária da Binance (`00:00 UTC`, equivalente a **21:00 no horário de Brasília, America/Sao_Paulo**).

> Importante: o repositório **não instala nenhum agendamento automaticamente** na sua máquina. Ative apenas se desejar acumular histórico diário de paper trading.

## Por que agendar às 21:05 (horário de Brasília)

- A vela diária da Binance fecha às `00:00:00 UTC` (21:00 BRT).
- Rodar às **21:05 BRT** (`00:05 UTC`) dá 5 minutos de margem para a API pública consolidar a vela fechada e reduz o atraso de execução de horas (8h a 19h nos testes manuais anteriores) para poucos minutos.
- O script usa trava de arquivo exclusiva (`paper_state/daily_local.lock` e `<db>.lock` no `runner.py`), impedindo execuções concorrentes caso dois disparos coincidam.

## Meta antes de considerar modo live

- Acumular **60 a 90 dias** de histórico contínuo em paper trading;
- Atraso médio abaixo de **10 minutos** após o fechamento de `00:00 UTC`;
- Auditoria (`scripts/paper_report.py`) com status `OK` e divergência contra o backtest sombra compatível com o slippage configurado.

## Exemplos de agendamento manual

### Linux / macOS (cron)

Com o fuso da máquina em `America/Sao_Paulo`:

```cron
5 21 * * * cd /caminho/para/trading-lab && .venv/bin/python scripts/daily_local.py >> paper_state/daily_local_cron.log 2>&1
```

Se o servidor estiver em `UTC`:

```cron
5 0 * * * cd /caminho/para/trading-lab && .venv/bin/python scripts/daily_local.py >> paper_state/daily_local_cron.log 2>&1
```

### Windows (Agendador de Tarefas)

- Gatilho: Diariamente às **21:05** (horário de Brasília).
- Ação: iniciar `C:\caminho\para\trading-lab\.venv\Scripts\python.exe` com argumento `scripts\daily_local.py` e diretório inicial `C:\caminho\para\trading-lab`.
- Observação: se o computador estiver suspenso às 21:05, o atraso volta a crescer; marque a opção de acordar o computador ou execute em máquina sempre ligada.
