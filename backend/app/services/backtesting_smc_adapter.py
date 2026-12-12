from typing import Any


def adapt_smc_snapshot(
    snapshot: dict[str, Any],
    candles: list[dict[str, Any]],
) -> dict[str, Any]:
    """Translate incremental SMC output into the existing strategy schema."""

    current_index = len(candles) - 1
    current_candle = candles[-1] if candles else None

    structure_events = [
        {
            "type": event["type"],
            "direction": event["direction"],
            "break_index": event["break_index"],
            "swing_index": event["swing_index"],
            "timestamp": event["timestamp"],
        }
        for event in snapshot.get("structure_events", [])
    ]

    sweeps = [
        {
            "type": "LIQUIDITY_SWEEP",
            "direction": (
                sweep["type"]
            ),
            "price": sweep["price"],
            "sweep_index": sweep["sweep_index"],
            "timestamp": sweep["timestamp"],
        }
        for sweep in snapshot.get("liquidity_sweeps", [])
    ]

    inducements = [
        dict(event)
        for event in snapshot.get("inducements", [])
    ]

    order_blocks = [
        {
            "type": "ORDER_BLOCK",
            "direction": block["direction"],
            "candle_index": block["candle_index"],
            "bos_index": block["formation_index"],
            "zone_high": block["high"],
            "zone_low": block["low"],
            "invalidated": block["invalidated"],
            "fully_mitigated": block["fully_mitigated"],
            "mitigated": block["mitigated"],
            "mitigation_index": block["mitigation_index"],
            "invalidation_index": block["invalidation_index"],
            "fill_percentage": block["fill_percentage"],
            "timestamp": block["timestamp"],
        }
        for block in snapshot.get("order_blocks", [])
    ]

    premium_discount_data = snapshot.get("premium_discount")
    current_zone = "UNKNOWN"

    if premium_discount_data and current_candle:
        equilibrium = premium_discount_data.get("equilibrium")
        current_price = current_candle.get("close")

        if equilibrium is not None and current_price is not None:
            if current_price > equilibrium:
                current_zone = "PREMIUM"
            elif current_price < equilibrium:
                current_zone = "DISCOUNT"
            else:
                current_zone = "EQUILIBRIUM"

    fair_value_gaps = [
        {
            "type": "FAIR_VALUE_GAP",
            "direction": fvg["direction"],
            "zone_high": fvg["high"],
            "zone_low": fvg["low"],
            "formation_index": fvg["formation_index"],
            "mitigated": fvg["mitigated"],
            "filled": fvg.get("filled", False),
            "mitigation_index": fvg["mitigation_index"],
        }
        for fvg in snapshot.get("fair_value_gaps", [])
    ]

    swings = [
        {
            "index": swing["index"],
            "timestamp": swing.get("timestamp"),
            "swing_high": (
                float(swing["price"]) if swing["type"] == "HIGH" else None
            ),
            "swing_low": (
                float(swing["price"]) if swing["type"] == "LOW" else None
            ),
        }
        for swing in snapshot.get("swings", [])
    ]

    return {
        "success": True,
        "candles_analyzed": len(candles),
        "latest_candle": current_candle,
        "swings": swings,
        "market_structure": {
            "current_structure": snapshot.get("current_structure", "UNKNOWN"),
            "events": structure_events,
        },
        "liquidity": {
            "sweeps": sweeps,
            "inducements": inducements,
        },
        "order_blocks": order_blocks,
        "fair_value_gaps": fair_value_gaps,
        "premium_discount": {
            **(premium_discount_data or {}),
            "current_zone": current_zone,
        },
    }
