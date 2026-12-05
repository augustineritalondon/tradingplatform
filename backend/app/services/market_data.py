
from typing import Any


def validate_candle(candle: dict[str, Any]) -> bool:
    """
    Validate the structure and values of a market candle.
    """

    required_fields = [
        "timestamp",
        "open",
        "high",
        "low",
        "close",
        "tick_volume",
        "spread",
    ]

    for field in required_fields:
        if field not in candle:
            return False

    try:
        open_price = float(candle["open"])
        high_price = float(candle["high"])
        low_price = float(candle["low"])
        close_price = float(candle["close"])

        tick_volume = int(candle["tick_volume"])
        spread = int(candle["spread"])

    except (ValueError, TypeError):
        return False

    if min(open_price, high_price, low_price, close_price) <= 0:
        return False

    if high_price < max(open_price, close_price, low_price):
        return False

    if low_price > min(open_price, close_price, high_price):
        return False

    if tick_volume < 0 or spread < 0:
        return False

    return True


def process_candles(candles: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Validate, clean, and organize candle data.
    """

    valid_candles = []
    rejected_count = 0

    for candle in candles:
        if validate_candle(candle):
            valid_candles.append(candle)
        else:
            rejected_count += 1

    valid_candles.sort(
        key=lambda candle: candle["timestamp"]
    )

    return {
        "total_received": len(candles),
        "valid_count": len(valid_candles),
        "rejected_count": rejected_count,
        "candles": valid_candles,
    }
