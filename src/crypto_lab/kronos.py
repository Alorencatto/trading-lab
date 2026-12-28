"""Previsão de fechamento e avaliação temporal com Kronos-small."""
from __future__ import annotations

KRONOS_PAUSED = True
KRONOS_PAUSE_REASON = (
    "Kronos pausado como sinal: MAE de 7.705,01 USDT na avaliação de 28 dias "
    "contra 3.385,68 USDT da referência ingênua de último fechamento (acerto direcional 50,0%). "
    "Só retomar após superar o último fechamento fora da amostra."
)

import sys

import numpy as np
import pandas as pd

from crypto_lab.data import COLUMNS, ROOT, TF_MS


def load_predictor(seed: int = 42, device: str = "cpu"):
    """Carrega as dependências opcionais apenas para inferência."""
    repo = ROOT / ".vendor" / "Kronos"
    if not (repo / "model/kronos.py").is_file():
        raise RuntimeError("Instale o Kronos em .vendor/Kronos conforme o README.")
    import torch

    original_path = sys.path.copy()
    try:
        sys.path.insert(0, str(repo))
        from model import Kronos, KronosPredictor, KronosTokenizer
    finally:
        sys.path[:] = original_path  # O próprio Kronos também altera sys.path.

    model = Kronos.from_pretrained(
        "NeoQuasar/Kronos-small", revision="901c26c1332695a2a8f243eb2f37243a37bea320"
    )
    tokenizer = KronosTokenizer.from_pretrained(
        "NeoQuasar/Kronos-Tokenizer-base", revision="0e0117387f39004a9016484a186a908917e22426"
    )
    torch.manual_seed(seed)
    return KronosPredictor(model.eval(), tokenizer.eval(), device=device, max_context=512)


def forecast(
    candles: pd.DataFrame, predictor, timeframe: str = "1d", *,
    lookback: int = 400, horizon: int = 7, samples: int = 10, windows: int = 0,
) -> pd.DataFrame:
    """Com windows=0 projeta após o cache. Caso contrário reserva windows × horizon velas."""
    if not 1 <= lookback <= 512 or not 1 <= horizon <= 512 or samples < 1 or windows < 0:
        raise ValueError("Use lookback e horizonte de 1 a 512, amostras positivas e janelas >= 0.")
    step = pd.Timedelta(milliseconds=TF_MS[timeframe])
    if not isinstance(candles.index, pd.DatetimeIndex) or candles.index.tz is None:
        raise ValueError("Índice temporal com fuso horário obrigatório.")
    candles = candles.tz_convert("UTC")
    closed = candles.loc[candles.index + step <= pd.Timestamp.now(tz="UTC"), COLUMNS[1:]]
    required = lookback + windows * horizon
    if len(closed) < required:
        raise ValueError(f"São necessárias {required} velas fechadas.")
    data = closed.tail(required).astype(float)
    if not (data.index[1:] - data.index[:-1] == step).all():
        raise ValueError("Velas com lacunas, duplicadas ou fora de ordem.")
    if not np.isfinite(data.values).all() or (data.close <= 0).any():
        raise ValueError("OHLCV inválido.")

    results = []
    for i in range(max(1, windows)):
        start = i * horizon
        history = data.iloc[start:start + lookback]
        cutoff = history.index[-1] + step
        target = pd.date_range(cutoff, periods=horizon, freq=step, name="timestamp")
        pred = predictor.predict(
            df=history.reset_index(drop=True), x_timestamp=pd.Series(history.index),
            y_timestamp=pd.Series(target), pred_len=horizon, sample_count=samples,
            top_p=0.9, T=1.0, verbose=False,
        )
        if not pred.index.equals(target) or not np.isfinite(pred.close).all():
            raise ValueError("Previsão inválida ou desalinhada.")
        result = pd.DataFrame(
            {"cutoff_utc": cutoff, "last_close": history.close.iloc[-1],
             "predicted_close": pred.close}, index=target,
        )
        if windows:
            result["actual_close"] = data.loc[target, "close"]
        results.append(result)
    return pd.concat(results)


def errors(result: pd.DataFrame) -> dict[str, float]:
    """Métricas por fechamento e MAE da referência de último fechamento."""
    error = result.predicted_close - result.actual_close
    return {
        "mae_kronos": float(error.abs().mean()),
        "rmse_kronos": float(np.sqrt((error ** 2).mean())),
        "mape_percent": float((error.abs() / result.actual_close).mean() * 100),
        "bias": float(error.mean()),
        "mae_last_close": float((result.last_close - result.actual_close).abs().mean()),
        "direction_accuracy_percent": float(((result.predicted_close - result.last_close).apply(np.sign) == (result.actual_close - result.last_close).apply(np.sign)).mean() * 100),
    }
