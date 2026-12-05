
from typing import Any


def calculate_ema(
    candles: list[dict[str, Any]],
    period: int,
    price_field: str = "close",
) -> list[float | None]:
    """
    Calculate Exponential Moving Average (EMA).

    Candles must be ordered from oldest to newest.
    Returns None until enough candles are available.
    """

    if period <= 0:
        raise ValueError("EMA period must be greater than zero")

    if len(candles) < period:
        return [None] * len(candles)

    prices = [
        float(candle[price_field])
        for candle in candles
    ]

    ema_values: list[float | None] = [None] * len(prices)

    multiplier = 2 / (period + 1)

    # Calculate initial EMA using Simple Moving Average
    initial_ema = sum(prices[:period]) / period

    ema_values[period - 1] = initial_ema

    previous_ema = initial_ema

    # Calculate subsequent EMA values
    for i in range(period, len(prices)):
        current_ema = (
            (prices[i] - previous_ema) * multiplier
        ) + previous_ema

        ema_values[i] = current_ema
        previous_ema = current_ema

    return ema_values



def calculate_rsi(
    candles: list[dict[str, Any]],
    period: int = 14,
    price_field: str = "close",
) -> list[float | None]:
    """
    Calculate Relative Strength Index (RSI)
    using Wilder's smoothing method.

    Candles must be ordered oldest to newest.
    """

    if period <= 0:
        raise ValueError("RSI period must be greater than zero")

    prices = [
        float(candle[price_field])
        for candle in candles
    ]

    rsi_values: list[float | None] = [None] * len(prices)

    if len(prices) <= period:
        return rsi_values

    gains = []
    losses = []

    # Calculate price changes
    for i in range(1, len(prices)):
        change = prices[i] - prices[i - 1]

        gains.append(max(change, 0))
        losses.append(max(-change, 0))

    # Initial average gain and loss
    average_gain = sum(gains[:period]) / period
    average_loss = sum(losses[:period]) / period

    def calculate_rsi_value(
        avg_gain: float,
        avg_loss: float,
    ) -> float:
        if avg_loss == 0:
            return 100.0 if avg_gain > 0 else 50.0

        relative_strength = avg_gain / avg_loss

        return 100 - (100 / (1 + relative_strength))

    rsi_values[period] = calculate_rsi_value(
        average_gain,
        average_loss,
    )

    # Wilder's smoothing
    for i in range(period + 1, len(prices)):
        average_gain = (
            (average_gain * (period - 1)) + gains[i - 1]
        ) / period

        average_loss = (
            (average_loss * (period - 1)) + losses[i - 1]
        ) / period

        rsi_values[i] = calculate_rsi_value(
            average_gain,
            average_loss,
        )

    return rsi_values



def calculate_macd(
    candles: list[dict[str, Any]],
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
    price_field: str = "close",
) -> dict[str, list[float | None]]:
    """
    Calculate MACD line, signal line, and histogram.

    Uses EMA for all calculations.
    Candles must be ordered oldest to newest.
    """

    if fast_period <= 0 or slow_period <= 0 or signal_period <= 0:
        raise ValueError("MACD periods must be greater than zero")

    if fast_period >= slow_period:
        raise ValueError("Fast period must be smaller than slow period")

    fast_ema = calculate_ema(
        candles,
        fast_period,
        price_field,
    )

    slow_ema = calculate_ema(
        candles,
        slow_period,
        price_field,
    )

    macd_line: list[float | None] = []

    for fast, slow in zip(fast_ema, slow_ema):
        if fast is None or slow is None:
            macd_line.append(None)
        else:
            macd_line.append(fast - slow)

    # Calculate signal EMA using only valid MACD values
    valid_macd = [
        {"value": value}
        for value in macd_line
        if value is not None
    ]

    signal_values = calculate_ema(
        valid_macd,
        signal_period,
        "value",
    )

    signal_line: list[float | None] = (
        [None] * (len(macd_line) - len(signal_values))
        + signal_values
    )

    histogram: list[float | None] = []

    for macd, signal in zip(macd_line, signal_line):
        if macd is None or signal is None:
            histogram.append(None)
        else:
            histogram.append(macd - signal)

    return {
        "macd": macd_line,
        "signal": signal_line,
        "histogram": histogram,
    }



import math


def calculate_bollinger_bands(
    candles: list[dict[str, Any]],
    period: int = 20,
    standard_deviations: float = 2.0,
    price_field: str = "close",
) -> dict[str, list[float | None]]:
    """
    Calculate Bollinger Bands.

    Middle band = Simple Moving Average
    Upper band = SMA + (standard deviations * standard deviation)
    Lower band = SMA - (standard deviations * standard deviation)
    """

    if period <= 0:
        raise ValueError("Period must be greater than zero")

    if standard_deviations <= 0:
        raise ValueError("Standard deviations must be greater than zero")

    prices = [float(candle[price_field]) for candle in candles]

    upper_band: list[float | None] = [None] * len(prices)
    middle_band: list[float | None] = [None] * len(prices)
    lower_band: list[float | None] = [None] * len(prices)

    for i in range(period - 1, len(prices)):
        window = prices[i - period + 1:i + 1]

        sma = sum(window) / period

        variance = sum(
            (price - sma) ** 2
            for price in window
        ) / period

        standard_deviation = math.sqrt(variance)

        middle_band[i] = sma

        upper_band[i] = (
            sma + standard_deviations * standard_deviation
        )

        lower_band[i] = (
            sma - standard_deviations * standard_deviation
        )

    return {
        "upper": upper_band,
        "middle": middle_band,
        "lower": lower_band,
    }



def calculate_atr(
    candles: list[dict[str, Any]],
    period: int = 14,
) -> list[float | None]:
    """
    Calculate Average True Range using Wilder's smoothing method.
    Candles must be ordered oldest to newest.
    """

    if period <= 0:
        raise ValueError("ATR period must be greater than zero")

    atr_values: list[float | None] = [None] * len(candles)

    if len(candles) <= period:
        return atr_values

    true_ranges = []

    for i in range(1, len(candles)):
        high = float(candles[i]["high"])
        low = float(candles[i]["low"])
        previous_close = float(candles[i - 1]["close"])

        true_range = max(
            high - low,
            abs(high - previous_close),
            abs(low - previous_close),
        )

        true_ranges.append(true_range)

    # Initial ATR: simple average of the first period true ranges
    initial_atr = sum(true_ranges[:period]) / period

    atr_values[period] = initial_atr

    previous_atr = initial_atr

    # Subsequent ATR values use Wilder's smoothing
    for i in range(period + 1, len(candles)):
        true_range = true_ranges[i - 1]

        current_atr = (
            (previous_atr * (period - 1)) + true_range
        ) / period

        atr_values[i] = current_atr
        previous_atr = current_atr

    return atr_values



def calculate_stochastic(
    candles: list[dict[str, Any]],
    k_period: int = 14,
    d_period: int = 3,
    slowing: int = 3,
) -> dict[str, list[float | None]]:
    """
    Calculate the Stochastic Oscillator.

    %K = slowed stochastic main line.
    %D = simple moving average of %K.
    """

    if k_period <= 0 or d_period <= 0 or slowing <= 0:
        raise ValueError("Stochastic periods must be greater than zero")

    raw_k: list[float | None] = [None] * len(candles)

    for i in range(k_period - 1, len(candles)):
        window = candles[i - k_period + 1:i + 1]

        highest_high = max(float(candle["high"]) for candle in window)
        lowest_low = min(float(candle["low"]) for candle in window)
        close = float(candles[i]["close"])

        price_range = highest_high - lowest_low

        if price_range == 0:
            raw_k[i] = 50.0
        else:
            raw_k[i] = (
                (close - lowest_low) / price_range
            ) * 100

    # Apply slowing to produce the main %K line
    k_line: list[float | None] = [None] * len(candles)

    for i in range(k_period + slowing - 2, len(candles)):
        window = raw_k[i - slowing + 1:i + 1]

        if all(value is not None for value in window):
            k_line[i] = sum(window) / slowing

    # Calculate %D as the moving average of %K
    d_line: list[float | None] = [None] * len(candles)

    for i in range(k_period + slowing + d_period - 3, len(candles)):
        window = k_line[i - d_period + 1:i + 1]

        if all(value is not None for value in window):
            d_line[i] = sum(window) / d_period

    return {
        "k": k_line,
        "d": d_line,
    }


def calculate_adx(
    candles: list[dict[str, Any]],
    period: int = 14,
) -> dict[str, list[float | None]]:
    """
    Calculate Average Directional Index (ADX),
    Positive Directional Indicator (+DI),
    and Negative Directional Indicator (-DI).

    Uses Wilder's smoothing method.
    Candles must be ordered oldest to newest.
    """

    if period <= 0:
        raise ValueError("ADX period must be greater than zero")

    length = len(candles)

    adx_values: list[float | None] = [None] * length
    plus_di_values: list[float | None] = [None] * length
    minus_di_values: list[float | None] = [None] * length

    if length < (2 * period):
        return {
            "adx": adx_values,
            "plus_di": plus_di_values,
            "minus_di": minus_di_values,
        }

    true_ranges = []
    plus_dm = []
    minus_dm = []

    for i in range(1, length):
        current_high = float(candles[i]["high"])
        current_low = float(candles[i]["low"])

        previous_high = float(candles[i - 1]["high"])
        previous_low = float(candles[i - 1]["low"])
        previous_close = float(candles[i - 1]["close"])

        upward_move = current_high - previous_high
        downward_move = previous_low - current_low

        true_range = max(
            current_high - current_low,
            abs(current_high - previous_close),
            abs(current_low - previous_close),
        )

        positive_dm = (
            upward_move
            if upward_move > downward_move and upward_move > 0
            else 0.0
        )

        negative_dm = (
            downward_move
            if downward_move > upward_move and downward_move > 0
            else 0.0
        )

        true_ranges.append(true_range)
        plus_dm.append(positive_dm)
        minus_dm.append(negative_dm)

    # Initial Wilder sums
    smoothed_tr = sum(true_ranges[:period])
    smoothed_plus_dm = sum(plus_dm[:period])
    smoothed_minus_dm = sum(minus_dm[:period])

    dx_values: list[float | None] = [None] * length

    def calculate_directional_indicators(
        index: int,
        tr: float,
        positive_dm: float,
        negative_dm: float,
    ) -> None:
        if tr == 0:
            plus_di = 0.0
            minus_di = 0.0
        else:
            plus_di = (positive_dm / tr) * 100
            minus_di = (negative_dm / tr) * 100

        plus_di_values[index] = plus_di
        minus_di_values[index] = minus_di

        di_sum = plus_di + minus_di

        dx_values[index] = (
            abs(plus_di - minus_di) / di_sum * 100
            if di_sum != 0
            else 0.0
        )

    calculate_directional_indicators(
        period,
        smoothed_tr,
        smoothed_plus_dm,
        smoothed_minus_dm,
    )

    # Continue Wilder's smoothing
    for i in range(period + 1, length):
        position = i - 1

        smoothed_tr = (
            smoothed_tr
            - (smoothed_tr / period)
            + true_ranges[position]
        )

        smoothed_plus_dm = (
            smoothed_plus_dm
            - (smoothed_plus_dm / period)
            + plus_dm[position]
        )

        smoothed_minus_dm = (
            smoothed_minus_dm
            - (smoothed_minus_dm / period)
            + minus_dm[position]
        )

        calculate_directional_indicators(
            i,
            smoothed_tr,
            smoothed_plus_dm,
            smoothed_minus_dm,
        )

    # Initial ADX: average of the first period DX values
    first_adx_index = (2 * period) - 1

    initial_dx_values = [
        value
        for value in dx_values[period:first_adx_index + 1]
        if value is not None
    ]

    if len(initial_dx_values) < period:
        return {
            "adx": adx_values,
            "plus_di": plus_di_values,
            "minus_di": minus_di_values,
        }

    previous_adx = sum(initial_dx_values) / period
    adx_values[first_adx_index] = previous_adx

    # Wilder's ADX smoothing
    for i in range(first_adx_index + 1, length):
        current_dx = dx_values[i]

        if current_dx is not None:
            previous_adx = (
                (previous_adx * (period - 1)) + current_dx
            ) / period

            adx_values[i] = previous_adx

    return {
        "adx": adx_values,
        "plus_di": plus_di_values,
        "minus_di": minus_di_values,
    }
