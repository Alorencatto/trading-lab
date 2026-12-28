import pandas as pd
import pytest

from crypto_lab.kronos import errors, forecast


class Persistence:
    def __init__(self):
        self.inputs = []

    def predict(self, *, df, x_timestamp, y_timestamp, pred_len, **kwargs):
        assert len(y_timestamp) == pred_len
        assert x_timestamp.iloc[-1] < y_timestamp.iloc[0]
        self.inputs.append(df.close.tolist())
        return pd.DataFrame({"close": df.close.iloc[-1]}, index=y_timestamp)


def candles():
    index = pd.date_range("2024-01-01", periods=8, freq="4h", tz="UTC")
    return pd.DataFrame({col: range(1, 9) for col in ("open", "high", "low", "close", "volume")},
                        index=index)


def test_rolling_holdout():
    predictor = Persistence()
    result = forecast(candles(), predictor, "4h", lookback=4, horizon=2, windows=2)
    assert predictor.inputs == [[1, 2, 3, 4], [3, 4, 5, 6]]
    assert result.actual_close.tolist() == [5, 6, 7, 8]
    metrics = errors(result)
    assert metrics["mae_kronos"] == 1.5
    assert metrics["mae_last_close"] == 1.5
    assert metrics["bias"] == -1.5
    assert metrics["direction_accuracy_percent"] == 0


def test_forecast_excludes_open_candle():
    data = candles()
    now = pd.Timestamp.now(tz="UTC").floor("4h")
    data.index = pd.date_range(end=now, periods=8, freq="4h")
    result = forecast(data, Persistence(), "4h", lookback=4, horizon=2)
    assert result.index.tolist() == [now, now + pd.Timedelta(hours=4)]
    assert result.last_close.tolist() == [7, 7]
    assert "actual_close" not in result


def test_invalid_history():
    data = candles()
    with pytest.raises(ValueError, match="lacunas"):
        forecast(data.drop(data.index[5]), Persistence(), "4h", lookback=5)
    with pytest.raises(ValueError, match="fechadas"):
        forecast(data, Persistence(), "4h", lookback=5, horizon=4, windows=1)
    with pytest.raises(ValueError, match="512"):
        forecast(data, Persistence(), "4h", lookback=513)
