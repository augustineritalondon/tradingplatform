
from typing import Any

from app.services.smc import (
    detect_swings,
    detect_bos,
    detect_market_structure,
    detect_equal_levels,
    detect_liquidity_sweeps,
    detect_order_blocks,
    detect_fvg,
    track_fvg_mitigation,
    track_order_block_mitigation,
    detect_premium_discount,
    detect_inducement,
)


def analyze_smc(
    candles: list[dict[str, Any]],
    swing_left_bars: int = 2,
    swing_right_bars: int = 2,
    liquidity_tolerance: float = 0.5,
    fvg_min_gap: float = 0.0,
    order_block_lookback: int = 10,
    inducement_lookback: int = 20,
) -> dict[str, Any]:

    if not candles:
        raise ValueError("No candle data provided")

    # 1. Detect swing highs and lows
    swings = detect_swings(
        candles,
        left_bars=swing_left_bars,
        right_bars=swing_right_bars,
    )

    # 2. Detect Break of Structure
    bos_events = detect_bos(candles, swings)

    # 3. Detect market structure and CHoCH
    market_structure = detect_market_structure(
        candles,
        swings,
    )

    structure_events = market_structure["events"]

    # 4. Detect equal highs and equal lows
    equal_levels = detect_equal_levels(
        swings,
        tolerance=liquidity_tolerance,
    )

    # 5. Detect liquidity sweeps
    liquidity_sweeps = detect_liquidity_sweeps(
        candles,
        equal_levels,
    )

    # 6. Detect Order Blocks using BOS events
    order_blocks = detect_order_blocks(
        candles,
        bos_events,
        lookback=order_block_lookback,
    )

    # 7. Track Order Block mitigation
    order_blocks = track_order_block_mitigation(
        candles,
        order_blocks,
    )

    # 8. Detect Fair Value Gaps
    fvgs = detect_fvg(
        candles,
        min_gap=fvg_min_gap,
    )

    # 9. Track FVG mitigation
    fvgs = track_fvg_mitigation(
        candles,
        fvgs,
    )

    # 10. Detect Premium and Discount zones
    premium_discount = detect_premium_discount(
        candles,
        swings,
    )

    # 11. Detect potential inducement
    inducements = detect_inducement(
        candles,
        swings,
        structure_events,
        lookback=inducement_lookback,
    )

    return {
        "success": True,
        "candles_analyzed": len(candles),

        "latest_candle": {
        "timestamp": candles[-1]["timestamp"],
        "open": float(candles[-1]["open"]),
        "high": float(candles[-1]["high"]),
        "low": float(candles[-1]["low"]),
        "close": float(candles[-1]["close"]),
    },

        "market_structure": {
            "current_structure": market_structure[
                "current_structure"
            ],
            "events": structure_events,
            "bos_events": bos_events,
        },

        "swings": swings,

        "liquidity": {
            "equal_levels": equal_levels,
            "sweeps": liquidity_sweeps,
            "inducements": inducements,
        },

        "order_blocks": order_blocks,

        "fair_value_gaps": fvgs,

        "premium_discount": premium_discount,
    }
