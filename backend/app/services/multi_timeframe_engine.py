
from typing import Any

from app.services.indicator_engine import calculate_indicator_snapshot


def calculate_multi_timeframe_snapshot(
    timeframe_candles: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """
    Calculate indicator snapshots across multiple timeframes.
    """

    if not timeframe_candles:
        raise ValueError("No timeframe candle data provided")

    results = {}

    for timeframe, candles in timeframe_candles.items():

        if not candles:
            results[timeframe] = {
                "success": False,
                "message": "No candle data available",
                "candles_used": 0,
                "indicators": None,
            }
            continue

        indicators = calculate_indicator_snapshot(candles)

        results[timeframe] = {
            "success": True,
            "candles_used": len(candles),
            "indicators": indicators,
        }

    return {
        "success": True,
        "timeframes_analyzed": len(results),
        "results": results,
    }
