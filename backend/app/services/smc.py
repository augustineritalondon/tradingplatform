
from typing import Any


def detect_swings(
    candles: list[dict[str, Any]],
    left_bars: int = 2,
    right_bars: int = 2,
) -> list[dict[str, Any]]:

    if left_bars < 1 or right_bars < 1:
        raise ValueError("Swing periods must be at least 1")

    if not candles:
        return []

    swings = []

    for i in range(left_bars, len(candles) - right_bars):
        current = candles[i]

        current_high = float(current["high"])
        current_low = float(current["low"])

        left = candles[i - left_bars:i]
        right = candles[i + 1:i + right_bars + 1]

        left_highs = [float(candle["high"]) for candle in left]
        right_highs = [float(candle["high"]) for candle in right]

        left_lows = [float(candle["low"]) for candle in left]
        right_lows = [float(candle["low"]) for candle in right]

        is_swing_high = (
            current_high > max(left_highs)
            and current_high > max(right_highs)
        )

        is_swing_low = (
            current_low < min(left_lows)
            and current_low < min(right_lows)
        )

        if is_swing_high or is_swing_low:
            swings.append({
                "index": i,
                "timestamp": current["timestamp"],
                "swing_high": current_high if is_swing_high else None,
                "swing_low": current_low if is_swing_low else None,
            })

    return swings


def detect_bos(
    candles: list[dict[str, Any]],
    swings: list[dict[str, Any]],
) -> list[dict[str, Any]]:

    events = []

    broken_highs = set()
    broken_lows = set()

    for i, candle in enumerate(candles):
        close_price = float(candle["close"])

        for swing in swings:
            swing_index = swing["index"]

            if swing_index >= i:
                continue

            swing_high = swing["swing_high"]
            swing_low = swing["swing_low"]

            if (
                swing_high is not None
                and swing_index not in broken_highs
                and close_price > swing_high
            ):
                events.append({
                    "type": "BOS",
                    "direction": "BULLISH",
                    "broken_level": swing_high,
                    "swing_index": swing_index,
                    "break_index": i,
                    "timestamp": candle["timestamp"],
                })

                broken_highs.add(swing_index)

            if (
                swing_low is not None
                and swing_index not in broken_lows
                and close_price < swing_low
            ):
                events.append({
                    "type": "BOS",
                    "direction": "BEARISH",
                    "broken_level": swing_low,
                    "swing_index": swing_index,
                    "break_index": i,
                    "timestamp": candle["timestamp"],
                })

                broken_lows.add(swing_index)

    return events


def detect_market_structure(
    candles: list[dict[str, Any]],
    swings: list[dict[str, Any]],
) -> dict[str, Any]:

    structure = "UNKNOWN"
    events = []

    broken_highs = set()
    broken_lows = set()

    for i, candle in enumerate(candles):
        close_price = float(candle["close"])

        # Check for breaks of previously confirmed swing levels.
        for swing in swings:
            swing_index = swing["index"]

            if swing_index >= i:
                continue

            swing_high = swing["swing_high"]
            swing_low = swing["swing_low"]

            if (
                swing_high is not None
                and swing_index not in broken_highs
                and close_price > swing_high
            ):
                previous_structure = structure

                event_type = (
                    "BOS"
                    if structure in ("BULLISH", "UNKNOWN")
                    else "CHoCH"
                )

                structure = "BULLISH"

                events.append({
                    "type": event_type,
                    "direction": "BULLISH",
                    "previous_structure": previous_structure,
                    "new_structure": structure,
                    "broken_level": swing_high,
                    "swing_index": swing_index,
                    "break_index": i,
                    "timestamp": candle["timestamp"],
                })

                broken_highs.add(swing_index)

            if (
                swing_low is not None
                and swing_index not in broken_lows
                and close_price < swing_low
            ):
                previous_structure = structure

                event_type = (
                    "BOS"
                    if structure in ("BEARISH", "UNKNOWN")
                    else "CHoCH"
                )

                structure = "BEARISH"

                events.append({
                    "type": event_type,
                    "direction": "BEARISH",
                    "previous_structure": previous_structure,
                    "new_structure": structure,
                    "broken_level": swing_low,
                    "swing_index": swing_index,
                    "break_index": i,
                    "timestamp": candle["timestamp"],
                })

                broken_lows.add(swing_index)

    return {
        "current_structure": structure,
        "events": events,
    }



def detect_equal_levels(
    swings: list[dict[str, Any]],
    tolerance: float = 0.5,
) -> list[dict[str, Any]]:

    if tolerance < 0:
        raise ValueError("Tolerance cannot be negative")

    equal_levels = []

    swing_highs = [
        swing for swing in swings
        if swing["swing_high"] is not None
    ]

    swing_lows = [
        swing for swing in swings
        if swing["swing_low"] is not None
    ]

    # Detect equal highs
    for i in range(len(swing_highs)):
        for j in range(i + 1, len(swing_highs)):
            first = swing_highs[i]
            second = swing_highs[j]

            first_price = first["swing_high"]
            second_price = second["swing_high"]

            if abs(first_price - second_price) <= tolerance:
                equal_levels.append({
                    "type": "EQUAL_HIGH",
                    "liquidity": "BUY_SIDE",
                    "level": (first_price + second_price) / 2,
                    "swing_indices": [
                        first["index"],
                        second["index"],
                    ],
                    "timestamps": [
                        first["timestamp"],
                        second["timestamp"],
                    ],
                })

    # Detect equal lows
    for i in range(len(swing_lows)):
        for j in range(i + 1, len(swing_lows)):
            first = swing_lows[i]
            second = swing_lows[j]

            first_price = first["swing_low"]
            second_price = second["swing_low"]

            if abs(first_price - second_price) <= tolerance:
                equal_levels.append({
                    "type": "EQUAL_LOW",
                    "liquidity": "SELL_SIDE",
                    "level": (first_price + second_price) / 2,
                    "swing_indices": [
                        first["index"],
                        second["index"],
                    ],
                    "timestamps": [
                        first["timestamp"],
                        second["timestamp"],
                    ],
                })

    return equal_levels




def detect_liquidity_sweeps(
    candles: list[dict[str, Any]],
    equal_levels: list[dict[str, Any]],
) -> list[dict[str, Any]]:

    sweeps = []
    swept_levels = set()

    for i, candle in enumerate(candles):
        high = float(candle["high"])
        low = float(candle["low"])
        close = float(candle["close"])

        for level_index, level in enumerate(equal_levels):

            if level_index in swept_levels:
                continue

            liquidity_level = float(level["level"])
            liquidity_type = level["liquidity"]

            # A liquidity pool must exist before it can be swept.
            formation_index = max(level["swing_indices"])

            if i <= formation_index:
                continue

            # Buy-side liquidity sweep
            if (
                liquidity_type == "BUY_SIDE"
                and high > liquidity_level
                and close < liquidity_level
            ):
                sweeps.append({
                    "type": "LIQUIDITY_SWEEP",
                    "direction": "BEARISH",
                    "liquidity": "BUY_SIDE",
                    "level": liquidity_level,
                    "sweep_index": i,
                    "timestamp": candle["timestamp"],
                    "wick_high": high,
                    "close": close,
                })

                swept_levels.add(level_index)

            # Sell-side liquidity sweep
            elif (
                liquidity_type == "SELL_SIDE"
                and low < liquidity_level
                and close > liquidity_level
            ):
                sweeps.append({
                    "type": "LIQUIDITY_SWEEP",
                    "direction": "BULLISH",
                    "liquidity": "SELL_SIDE",
                    "level": liquidity_level,
                    "sweep_index": i,
                    "timestamp": candle["timestamp"],
                    "wick_low": low,
                    "close": close,
                })

                swept_levels.add(level_index)

    return sweeps


def detect_order_blocks(
    candles: list[dict[str, Any]],
    bos_events: list[dict[str, Any]],
    lookback: int = 10,
) -> list[dict[str, Any]]:

    if lookback < 1:
        raise ValueError("Lookback must be at least 1")

    order_blocks = []

    for event in bos_events:
        break_index = event["break_index"]
        direction = event["direction"]

        if break_index >= len(candles):
            continue

        search_start = max(0, break_index - lookback)

        # Search backwards for the last opposing candle.
        for i in range(break_index - 1, search_start - 1, -1):
            candle = candles[i]

            open_price = float(candle["open"])
            close_price = float(candle["close"])
            high_price = float(candle["high"])
            low_price = float(candle["low"])

            # Bullish order block:
            # Last bearish candle before bullish BOS.
            if direction == "BULLISH" and close_price < open_price:
                order_blocks.append({
                    "type": "ORDER_BLOCK",
                    "direction": "BULLISH",
                    "candle_index": i,
                    "timestamp": candle["timestamp"],
                    "zone_high": open_price,
                    "zone_low": low_price,
                    "bos_index": break_index,
                })
                break

            # Bearish order block:
            # Last bullish candle before bearish BOS.
            if direction == "BEARISH" and close_price > open_price:
                order_blocks.append({
                    "type": "ORDER_BLOCK",
                    "direction": "BEARISH",
                    "candle_index": i,
                    "timestamp": candle["timestamp"],
                    "zone_high": high_price,
                    "zone_low": open_price,
                    "bos_index": break_index,
                })
                break

    return order_blocks


def detect_fvg(
    candles: list[dict[str, Any]],
    min_gap: float = 0.0,
) -> list[dict[str, Any]]:

    if min_gap < 0:
        raise ValueError("Minimum gap cannot be negative")

    fvgs = []

    for i in range(2, len(candles)):
        first_candle = candles[i - 2]
        third_candle = candles[i]

        first_high = float(first_candle["high"])
        first_low = float(first_candle["low"])

        third_high = float(third_candle["high"])
        third_low = float(third_candle["low"])

        # Bullish FVG
        if third_low > first_high:
            gap_size = third_low - first_high

            if gap_size >= min_gap:
                fvgs.append({
                    "type": "FVG",
                    "direction": "BULLISH",
                    "zone_high": third_low,
                    "zone_low": first_high,
                    "gap_size": gap_size,
                    "formation_index": i,
                    "timestamp": third_candle["timestamp"],
                    "filled": False,
                })

        # Bearish FVG
        elif third_high < first_low:
            gap_size = first_low - third_high

            if gap_size >= min_gap:
                fvgs.append({
                    "type": "FVG",
                    "direction": "BEARISH",
                    "zone_high": first_low,
                    "zone_low": third_high,
                    "gap_size": gap_size,
                    "formation_index": i,
                    "timestamp": third_candle["timestamp"],
                    "filled": False,
                })

    return fvgs



def track_fvg_mitigation(
    candles: list[dict[str, Any]],
    fvgs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    updated_fvgs = []

    for fvg in fvgs:
        zone_high = float(fvg["zone_high"])
        zone_low = float(fvg["zone_low"])
        formation_index = fvg["formation_index"]
        direction = fvg["direction"]

        gap_size = zone_high - zone_low

        if gap_size <= 0:
            raise ValueError("FVG zone must have a positive size")

        mitigated = False
        filled = False
        mitigation_index = None
        fill_percentage = 0.0

        for i in range(formation_index + 1, len(candles)):
            candle = candles[i]

            candle_high = float(candle["high"])
            candle_low = float(candle["low"])

            entered_zone = (
                candle_low <= zone_high
                and candle_high >= zone_low
            )

            if not entered_zone:
                continue

            if mitigation_index is None:
                mitigation_index = i

            mitigated = True

            if direction == "BULLISH":
                penetration = zone_high - candle_low

            elif direction == "BEARISH":
                penetration = candle_high - zone_low

            else:
                raise ValueError(
                    f"Unsupported FVG direction: {direction}"
                )

            current_fill = min(
                100.0,
                max(0.0, (penetration / gap_size) * 100)
            )

            fill_percentage = max(
                fill_percentage,
                current_fill
            )

            if fill_percentage >= 100.0:
                filled = True

        updated_fvg = {
            **fvg,
            "mitigated": mitigated,
            "filled": filled,
            "mitigation_index": mitigation_index,
            "fill_percentage": round(fill_percentage, 2),
        }

        updated_fvgs.append(updated_fvg)

    return updated_fvgs


def track_order_block_mitigation(
    candles: list[dict[str, Any]],
    order_blocks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    updated_blocks = []

    for block in order_blocks:
        zone_high = float(block["zone_high"])
        zone_low = float(block["zone_low"])
        formation_index = block["candle_index"]
        direction = block["direction"]

        if zone_high <= zone_low:
            raise ValueError("Order Block zone must have a positive size")

        mitigated = False
        fully_mitigated = False
        invalidated = False
        mitigation_index = None
        invalidation_index = None
        fill_percentage = 0.0

        for i in range(formation_index + 1, len(candles)):
            candle = candles[i]

            candle_high = float(candle["high"])
            candle_low = float(candle["low"])
            candle_close = float(candle["close"])

            entered_zone = (
                candle_low <= zone_high
                and candle_high >= zone_low
            )

            if entered_zone:
                mitigated = True

                if mitigation_index is None:
                    mitigation_index = i

                if direction == "BULLISH":
                    penetration = zone_high - candle_low
                    invalidation_condition = candle_close < zone_low

                elif direction == "BEARISH":
                    penetration = candle_high - zone_low
                    invalidation_condition = candle_close > zone_high

                else:
                    raise ValueError(
                        f"Unsupported Order Block direction: {direction}"
                    )

                current_fill = min(
                    100.0,
                    max(0.0, (penetration / (zone_high - zone_low)) * 100)
                )

                fill_percentage = max(fill_percentage, current_fill)

                if fill_percentage >= 100.0:
                    fully_mitigated = True

                if invalidation_condition:
                    invalidated = True
                    invalidation_index = i
                    break

        updated_block = {
            **block,
            "mitigated": mitigated,
            "fully_mitigated": fully_mitigated,
            "invalidated": invalidated,
            "mitigation_index": mitigation_index,
            "invalidation_index": invalidation_index,
            "fill_percentage": round(fill_percentage, 2),
        }

        updated_blocks.append(updated_block)

    return updated_blocks


def detect_premium_discount(
    candles: list[dict[str, Any]],
    swings: list[dict[str, Any]],
) -> dict[str, Any]:
    if not candles:
        raise ValueError("No candle data provided")

    swing_highs = [
        swing for swing in swings
        if swing["swing_high"] is not None
    ]

    swing_lows = [
        swing for swing in swings
        if swing["swing_low"] is not None
    ]

    if not swing_highs or not swing_lows:
        return {
            "success": False,
            "message": "Insufficient swing data",
        }

    latest_swing_high = max(
        swing_highs,
        key=lambda swing: swing["index"],
    )

    latest_swing_low = max(
        swing_lows,
        key=lambda swing: swing["index"],
    )

    range_high = float(latest_swing_high["swing_high"])
    range_low = float(latest_swing_low["swing_low"])

    if range_high <= range_low:
        raise ValueError("Invalid trading range")

    equilibrium = (range_high + range_low) / 2

    current_price = float(candles[-1]["close"])

    if current_price > equilibrium:
        current_zone = "PREMIUM"

    elif current_price < equilibrium:
        current_zone = "DISCOUNT"

    else:
        current_zone = "EQUILIBRIUM"

    return {
        "success": True,
        "range_high": range_high,
        "range_low": range_low,
        "equilibrium": equilibrium,
        "premium": {
            "high": range_high,
            "low": equilibrium,
        },
        "discount": {
            "high": equilibrium,
            "low": range_low,
        },
        "current_price": current_price,
        "current_zone": current_zone,
        "swing_high_index": latest_swing_high["index"],
        "swing_low_index": latest_swing_low["index"],
    }


def detect_inducement(
    candles: list[dict[str, Any]],
    swings: list[dict[str, Any]],
    structure_events: list[dict[str, Any]],
    lookback: int = 20,
) -> list[dict[str, Any]]:
    if lookback < 1:
        raise ValueError("Lookback must be at least 1")

    inducements = []
    detected_levels = set()

    for event in structure_events:
        direction = event["direction"]
        break_index = event["break_index"]

        if direction not in ("BULLISH", "BEARISH"):
            continue

        if break_index >= len(candles):
            continue

        search_start = max(0, break_index - lookback)

        for swing in reversed(swings):
            swing_index = swing["index"]

            if swing_index < search_start:
                break

            if swing_index >= break_index:
                continue

            if direction == "BULLISH":
                swing_level = swing["swing_low"]

                if swing_level is None:
                    continue

            else:
                swing_level = swing["swing_high"]

                if swing_level is None:
                    continue

            level_key = (direction, swing_index)

            if level_key in detected_levels:
                continue

            # Look for a liquidity sweep after the swing formed
            # and before the structural break.
            for i in range(swing_index + 1, break_index):
                candle = candles[i]

                high = float(candle["high"])
                low = float(candle["low"])
                close = float(candle["close"])

                if direction == "BULLISH":
                    swept = low < swing_level and close > swing_level
                else:
                    swept = high > swing_level and close < swing_level

                if swept:
                    inducements.append({
                        "type": "INDUCEMENT",
                        "direction": direction,
                        "liquidity_level": float(swing_level),
                        "swing_index": swing_index,
                        "sweep_index": i,
                        "break_index": break_index,
                        "timestamp": candle["timestamp"],
                    })

                    detected_levels.add(level_key)
                    break

    return inducements
