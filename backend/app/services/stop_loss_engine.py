
import math


def generate_swing_stop_loss(
    smc_analysis,
    direction,
    entry_price,
    atr,
    tick_size,
    buffer_atr_multiplier=0.1,
):
    """
    Generate a stop-loss using the latest valid market swing.

    BUY: below the latest valid swing low.
    SELL: above the latest valid swing high.
    """

    if not isinstance(smc_analysis, dict):
        return {
            "success": False,
            "message": "Invalid SMC analysis",
        }

    if direction not in ("BUY", "SELL"):
        return {
            "success": False,
            "message": "Direction must be BUY or SELL",
        }

    values = {
        "entry_price": entry_price,
        "atr": atr,
        "tick_size": tick_size,
        "buffer_atr_multiplier": buffer_atr_multiplier,
    }

    for name, value in values.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            return {
                "success": False,
                "message": f"Invalid {name}",
            }

    if entry_price <= 0 or atr <= 0 or tick_size <= 0:
        return {
            "success": False,
            "message": "Entry price, ATR and tick size must be positive",
        }

    if buffer_atr_multiplier < 0:
        return {
            "success": False,
            "message": "Buffer multiplier cannot be negative",
        }

    swings = smc_analysis.get("swings", [])

    if not isinstance(swings, list):
        return {
            "success": False,
            "message": "Invalid swing data",
        }

    swing_field = "swing_low" if direction == "BUY" else "swing_high"

    valid_swings = []

    for swing in swings:
        if not isinstance(swing, dict):
            continue

        swing_price = swing.get(swing_field)

        if (
            isinstance(swing_price, bool)
            or not isinstance(swing_price, (int, float))
            or not math.isfinite(swing_price)
        ):
            continue

        if direction == "BUY" and 0 < swing_price < entry_price:
            valid_swings.append(swing)

        elif direction == "SELL" and swing_price > entry_price:
            valid_swings.append(swing)

    if not valid_swings:
        return {
            "success": False,
            "message": f"No valid swing found for {direction}",
        }

    latest_swing = max(
        valid_swings,
        key=lambda swing: swing.get("index", -1),
    )

    swing_price = float(latest_swing[swing_field])

    buffer = max(
        atr * buffer_atr_multiplier,
        tick_size * 2,
    )

    if direction == "BUY":
        stop_loss = swing_price - buffer
    else:
        stop_loss = swing_price + buffer

    if direction == "BUY" and stop_loss >= entry_price:
        return {
            "success": False,
            "message": "Generated BUY stop-loss is invalid",
        }

    if direction == "SELL" and stop_loss <= entry_price:
        return {
            "success": False,
            "message": "Generated SELL stop-loss is invalid",
        }

    return {
        "success": True,
        "direction": direction,
        "entry_price": entry_price,
        "stop_loss": stop_loss,
        "swing_price": swing_price,
        "swing_index": latest_swing.get("index"),
        "buffer": buffer,
        "buffer_atr_multiplier": buffer_atr_multiplier,
    }
