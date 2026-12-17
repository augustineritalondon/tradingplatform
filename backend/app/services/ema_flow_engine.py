from __future__ import annotations

import math
from typing import Any

from app.services.indicators import calculate_atr, calculate_ema


def analyze_h4_flow(
    closed_candles: list[dict[str, Any]],
    min_separation_atr: float = 0.10,
) -> dict[str, Any]:
    """
    Classify H4 market flow using fully closed candles only.

    The caller is responsible for excluding any currently forming candle.
    Candles must be ordered oldest to newest.
    """

    if not math.isfinite(min_separation_atr) or min_separation_atr <= 0:
        raise ValueError("min_separation_atr must be a positive finite number")

    if len(closed_candles) < 52:
        return {
            "flow_state": "NO_FLOW",
            "reason": "INSUFFICIENT_DATA",
            "candles_used": len(closed_candles),
            "minimum_candles_required": 52,
        }

    ema20_values = calculate_ema(closed_candles, 20)
    ema50_values = calculate_ema(closed_candles, 50)
    atr_values = calculate_atr(closed_candles, 14)

    ema20 = ema20_values[-1]
    ema50 = ema50_values[-1]
    atr14 = atr_values[-1]

    if ema20 is None or ema50 is None or atr14 is None:
        return {
            "flow_state": "NO_FLOW",
            "reason": "INSUFFICIENT_INDICATOR_DATA",
            "candles_used": len(closed_candles),
        }

    if atr14 <= 0 or not all(
        math.isfinite(value) for value in (ema20, ema50, atr14)
    ):
        return {
            "flow_state": "NO_FLOW",
            "reason": "INVALID_INDICATOR_VALUES",
            "candles_used": len(closed_candles),
        }

    separation_atr = abs(ema20 - ema50) / atr14

    ema20_rising = (
        ema20_values[-1] > ema20_values[-2]
        and ema20_values[-2] > ema20_values[-3]
    )
    ema20_falling = (
        ema20_values[-1] < ema20_values[-2]
        and ema20_values[-2] < ema20_values[-3]
    )

    ema50_rising = all(
        ema50_values[index] > ema50_values[index - 1]
        for index in range(len(ema50_values) - 2, len(ema50_values))
    )
    ema50_falling = all(
        ema50_values[index] < ema50_values[index - 1]
        for index in range(len(ema50_values) - 2, len(ema50_values))
    )

    result = {
        "flow_state": "NO_FLOW",
        "reason": "SLOPES_NOT_ALIGNED",
        "ema20": ema20,
        "ema50": ema50,
        "atr14": atr14,
        "separation_atr": separation_atr,
        "minimum_separation_atr": min_separation_atr,
        "ema20_rising": ema20_rising,
        "ema20_falling": ema20_falling,
        "ema50_rising": ema50_rising,
        "ema50_falling": ema50_falling,
        "last_closed_candle_timestamp": closed_candles[-1].get("timestamp"),
        "candles_used": len(closed_candles),
    }

    if separation_atr < min_separation_atr:
        result["reason"] = "EMA_SEPARATION_COMPRESSED"
    elif ema20 > ema50 and ema20_rising and ema50_rising:
        result["flow_state"] = "BULLISH_FLOW"
        result["reason"] = "BULLISH_ALIGNMENT_AND_SLOPES"
    elif ema20 < ema50 and ema20_falling and ema50_falling:
        result["flow_state"] = "BEARISH_FLOW"
        result["reason"] = "BEARISH_ALIGNMENT_AND_SLOPES"

    return result
