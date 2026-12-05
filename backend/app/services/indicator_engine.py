
from typing import Any

from app.services.indicators import (
    calculate_ema,
    calculate_rsi,
    calculate_macd,
    calculate_bollinger_bands,
    calculate_atr,
    calculate_stochastic,
    calculate_adx,
)


def calculate_indicator_snapshot(
    candles: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Calculate all supported indicators and return
    their latest available values.
    """

    if not candles:
        raise ValueError("No candle data provided")

    # Moving averages
    ema_20 = calculate_ema(candles, period=20)
    ema_50 = calculate_ema(candles, period=50)

    # Momentum indicators
    rsi = calculate_rsi(candles, period=14)
    macd = calculate_macd(candles)
    stochastic = calculate_stochastic(candles)
    adx = calculate_adx(candles)

    # Volatility indicators
    bollinger = calculate_bollinger_bands(candles)
    atr = calculate_atr(candles)

    return {
        "ema": {
            "ema_20": ema_20[-1],
            "ema_50": ema_50[-1],
        },
        "rsi": rsi[-1],
        "macd": {
            "macd": macd["macd"][-1],
            "signal": macd["signal"][-1],
            "histogram": macd["histogram"][-1],
        },
        "bollinger_bands": {
            "upper": bollinger["upper"][-1],
            "middle": bollinger["middle"][-1],
            "lower": bollinger["lower"][-1],
        },
        "atr": atr[-1],
        "stochastic": {
            "k": stochastic["k"][-1],
            "d": stochastic["d"][-1],
        },
        "adx": {
            "adx": adx["adx"][-1],
            "plus_di": adx["plus_di"][-1],
            "minus_di": adx["minus_di"][-1],
        },
    }
