from typing import Any


def analyze_market(
    symbol: str,
    timeframe_data: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:

    if not timeframe_data:
        raise ValueError("No timeframe data provided")

    required_timeframes = ["M1", "M5", "M15", "H1", "H4"]

    missing_timeframes = [
        timeframe
        for timeframe in required_timeframes
        if not timeframe_data.get(timeframe)
    ]

    if missing_timeframes:
        return {
            "success": False,
            "symbol": symbol,
            "message": "Missing timeframe data",
            "missing_timeframes": missing_timeframes,
        }

    return {
        "success": True,
        "symbol": symbol,
        "message": "Market data ready for strategy analysis",
        "timeframes_available": required_timeframes,
    }

def determine_market_bias(
    indicator_data: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    if "H4" not in indicator_data:
        return {
            "success": False,
            "message": "Missing indicator data for H4",
            "bias": "NEUTRAL",
        }

    h4_indicators = indicator_data["H4"]
    if h4_indicators.get("ema20") is None or h4_indicators.get("ema50") is None:
        return {
            "success": False,
            "message": "Missing EMA values for H4",
            "bias": "NEUTRAL",
        }

    h4_ema20 = h4_indicators["ema20"]
    h4_ema50 = h4_indicators["ema50"]

    if h4_ema20 > h4_ema50:
        bias = "BULLISH"
    elif h4_ema20 < h4_ema50:
        bias = "BEARISH"
    else:
        bias = "NEUTRAL"

    return {
        "success": True,
        "bias": bias,
        "timeframe_analysis": {
            "H4": {
                "ema20": h4_ema20,
                "ema50": h4_ema50,
            },
        },
    }


def _has_recent_m15_confirmation(
    smc_analysis: dict[str, Any],
    direction: str,
    max_age: int = 20,
) -> dict[str, Any]:
    """
    Require a recent directional liquidity event and
    at least one valid directional order block or FVG.
    """

    current_index = smc_analysis.get("candles_analyzed", 0) - 1

    if current_index < 0:
        return {
            "confirmed": False,
            "message": "Missing candle index information",
        }

    def is_recent(index: Any) -> bool:
        if not isinstance(index, int):
            return False

        age = current_index - index
        return 0 <= age <= max_age

    liquidity = smc_analysis.get("liquidity", {})

    recent_sweep = any(
        event.get("direction") == direction
        and is_recent(event.get("sweep_index"))
        for event in liquidity.get("sweeps", [])
    )

    recent_inducement = any(
        event.get("direction") == direction
        and is_recent(event.get("break_index"))
        and is_recent(event.get("sweep_index"))
        for event in liquidity.get("inducements", [])
    )

    liquidity_confirmed = recent_sweep or recent_inducement

    valid_order_block = any(
        block.get("direction") == direction
        and block.get("invalidated") is False
        and block.get("fully_mitigated") is False
        and is_recent(block.get("bos_index"))
        for block in smc_analysis.get("order_blocks", [])
    )

    valid_fvg = any(
        fvg.get("direction") == direction
        and fvg.get("filled") is False
        and is_recent(fvg.get("formation_index"))
        for fvg in smc_analysis.get("fair_value_gaps", [])
    )

    zone_confirmed = valid_order_block or valid_fvg

    return {
        "confirmed": liquidity_confirmed and zone_confirmed,
        "liquidity_confirmed": liquidity_confirmed,
        "recent_sweep": recent_sweep,
        "recent_inducement": recent_inducement,
        "valid_order_block": valid_order_block,
        "valid_fvg": valid_fvg,
        "message": (
            "M15 SMC confirmations satisfied"
            if liquidity_confirmed and zone_confirmed
            else "Required M15 SMC confirmations not satisfied"
        ),
    }


def identify_m15_setup(
    market_bias: str,
    smc_analysis: dict[str, Any],
) -> dict[str, Any]:

    if not smc_analysis.get("success"):
        return {
            "success": False,
            "setup": "NO_SETUP",
            "message": "Invalid SMC analysis",
        }

    market_structure = smc_analysis.get(
        "market_structure", {}
    ).get("current_structure", "UNKNOWN")

    current_zone = smc_analysis.get(
        "premium_discount", {}
    ).get("current_zone", "UNKNOWN")

    if market_bias == "BULLISH":
        direction = "BULLISH"
        expected_structure = "BULLISH"
        expected_zone = "DISCOUNT"
        setup_name = "POTENTIAL_BUY"

    elif market_bias == "BEARISH":
        direction = "BEARISH"
        expected_structure = "BEARISH"
        expected_zone = "PREMIUM"
        setup_name = "POTENTIAL_SELL"

    else:
        return {
            "success": True,
            "setup": "NO_SETUP",
            "market_bias": market_bias,
            "message": "Higher-timeframe market bias is neutral",
        }

    if (
        market_structure != expected_structure
        or current_zone != expected_zone
    ):
        return {
            "success": True,
            "setup": "NO_SETUP",
            "market_bias": market_bias,
            "market_structure": market_structure,
            "price_zone": current_zone,
            "message": "M15 structure or price zone does not align",
        }

    confirmation = _has_recent_m15_confirmation(
        smc_analysis=smc_analysis,
        direction=direction,
    )

    if not confirmation["confirmed"]:
        return {
            "success": True,
            "setup": "NO_SETUP",
            "market_bias": market_bias,
            "market_structure": market_structure,
            "price_zone": current_zone,
            "smc_confirmation": confirmation,
            "message": confirmation["message"],
        }

    return {
        "success": True,
        "setup": setup_name,
        "market_bias": market_bias,
        "market_structure": market_structure,
        "price_zone": current_zone,
        "smc_confirmation": confirmation,
        "message": "M15 structure, liquidity and zone confirmations satisfied",
    }

def _candle_interacts_with_zone(candle, zone):
    if not candle or not zone:
        return False

    try:
        candle_high = float(candle["high"])
        candle_low = float(candle["low"])
        zone_high = float(zone["zone_high"])
        zone_low = float(zone["zone_low"])
    except (KeyError, TypeError, ValueError):
        return False

    if candle_high < candle_low or zone_high < zone_low:
        return False

    return candle_low <= zone_high and candle_high >= zone_low



def confirm_m5_setup(
    setup: str,
    m5_smc: dict[str, Any],
    m5_indicators: dict[str, Any],
) -> dict[str, Any]:

    if setup not in ["POTENTIAL_BUY", "POTENTIAL_SELL"]:
        return {
            "success": True,
            "confirmed": False,
            "message": "No valid M15 setup to confirm",
        }

    if not m5_smc.get("success"):
        return {
            "success": False,
            "confirmed": False,
            "message": "Invalid M5 SMC analysis",
        }

    market_structure = m5_smc.get(
        "market_structure", {}
    ).get("current_structure", "UNKNOWN")

    ema20 = m5_indicators.get("ema20")
    ema50 = m5_indicators.get("ema50")
    rsi = m5_indicators.get("rsi")

    if ema20 is None or ema50 is None or rsi is None:
        return {
            "success": False,
            "confirmed": False,
            "message": "Missing M5 indicator values",
        }

    direction = (
        "BULLISH"
        if setup == "POTENTIAL_BUY"
        else "BEARISH"
    )

    expected_structure = direction

    if market_structure != expected_structure:
        return {
            "success": True,
            "confirmed": False,
            "setup": setup,
            "market_structure": market_structure,
            "message": "M5 market structure does not align",
        }

    if direction == "BULLISH":
        indicators_confirmed = ema20 > ema50 and rsi > 50
    else:
        indicators_confirmed = ema20 < ema50 and rsi < 50

    if not indicators_confirmed:
        return {
            "success": True,
            "confirmed": False,
            "setup": setup,
            "market_structure": market_structure,
            "message": "M5 indicator confirmation failed",
        }

    current_index = m5_smc.get("candles_analyzed", 0) - 1

    if current_index < 0:
        return {
            "success": True,
            "confirmed": False,
            "setup": setup,
            "message": "Missing M5 candle index information",
        }

    max_age = 12

    def is_recent(index: Any) -> bool:
        if not isinstance(index, int):
            return False

        age = current_index - index
        return 0 <= age <= max_age

    structure_events = m5_smc.get(
        "market_structure", {}
    ).get("events", [])

    recent_structure_confirmation = any(
        event.get("direction") == direction
        and event.get("type") in ["BOS", "CHoCH"]
        and is_recent(event.get("break_index"))
        for event in structure_events
    )

    latest_candle = m5_smc.get("latest_candle")

    valid_order_block = any(
        block.get("direction") == direction
        and block.get("invalidated") is False
        and block.get("fully_mitigated") is False
        and is_recent(block.get("bos_index"))
        and _candle_interacts_with_zone(latest_candle, block)
        for block in m5_smc.get("order_blocks", [])
    )

    valid_fvg = any(
        fvg.get("direction") == direction
        and fvg.get("filled") is False
        and is_recent(fvg.get("formation_index"))
        and _candle_interacts_with_zone(latest_candle, fvg)
        for fvg in m5_smc.get("fair_value_gaps", [])
    )

    zone_confirmed = valid_order_block or valid_fvg

    confirmed = (
        recent_structure_confirmation
        and zone_confirmed
    )

    smc_confirmation = {
        "recent_structure_confirmation": recent_structure_confirmation,
        "valid_order_block": valid_order_block,
        "valid_fvg": valid_fvg,
        "confirmed": confirmed,
    }

    return {
        "success": True,
        "confirmed": confirmed,
        "setup": setup,
        "market_structure": market_structure,
        "indicators": {
            "ema20": ema20,
            "ema50": ema50,
            "rsi": rsi,
        },
        "smc_confirmation": smc_confirmation,
        "message": (
            "M5 indicator and SMC confirmation successful"
            if confirmed
            else "M5 SMC confirmation conditions not satisfied"
        ),
    }



def identify_m1_entry(
    m5_confirmation: dict[str, Any],
    m1_smc: dict[str, Any],
    m1_indicators: dict[str, Any],
) -> dict[str, Any]:

    if not m5_confirmation.get("success"):
        return {
            "success": False,
            "entry_ready": False,
            "message": "Invalid M5 confirmation result",
        }

    if not m5_confirmation.get("confirmed"):
        return {
            "success": True,
            "entry_ready": False,
            "message": "M5 setup has not been confirmed",
        }

    if not m1_smc.get("success"):
        return {
            "success": False,
            "entry_ready": False,
            "message": "Invalid M1 SMC analysis",
        }

    setup = m5_confirmation.get("setup")

    market_structure = m1_smc.get(
        "market_structure", {}
    ).get("current_structure", "UNKNOWN")

    ema20 = m1_indicators.get("ema20")
    ema50 = m1_indicators.get("ema50")
    rsi = m1_indicators.get("rsi")

    if ema20 is None or ema50 is None or rsi is None:
        return {
            "success": False,
            "entry_ready": False,
            "message": "Missing M1 indicator values",
        }

    if setup == "POTENTIAL_BUY":
        direction = "BUY"
        smc_direction = "BULLISH"
        entry_conditions_met = (
            market_structure == "BULLISH"
            and ema20 > ema50
            and rsi > 50
        )

    elif setup == "POTENTIAL_SELL":
        direction = "SELL"
        smc_direction = "BEARISH"
        entry_conditions_met = (
            market_structure == "BEARISH"
            and ema20 < ema50
            and rsi < 50
        )

    else:
        return {
            "success": False,
            "entry_ready": False,
            "message": "Unknown trading setup",
        }

    current_index = m1_smc.get("candles_analyzed", 0) - 1

    if current_index < 0:
        return {
            "success": True,
            "entry_ready": False,
            "message": "Missing M1 candle index information",
        }

    max_age = 5

    def is_recent(index: Any) -> bool:
        if not isinstance(index, int):
            return False

        age = current_index - index
        return 0 <= age <= max_age

    structure_events = m1_smc.get(
        "market_structure", {}
    ).get("events", [])

    recent_structure_confirmation = any(
        event.get("direction") == smc_direction
        and event.get("type") in ["BOS", "CHoCH"]
        and is_recent(event.get("break_index"))
        for event in structure_events
    )

    entry_ready = (
        entry_conditions_met
        and recent_structure_confirmation
    )

    return {
        "success": True,
        "entry_ready": entry_ready,
        "direction": direction if entry_ready else None,
        "market_structure": market_structure,
        "indicators": {
            "ema20": ema20,
            "ema50": ema50,
            "rsi": rsi,
        },
        "smc_confirmation": {
            "recent_structure_confirmation": recent_structure_confirmation,
        },
        "message": (
            "M1 entry conditions satisfied"
            if entry_ready
            else "M1 entry conditions not satisfied"
        ),
    }



def analyze_strategy(
    symbol: str,
    indicator_data: dict[str, dict[str, Any]],
    smc_data: dict[str, dict[str, Any]],
    entry_timeframe: str = "M5",
) -> dict[str, Any]:
    if entry_timeframe not in ("M15", "M5"):
        return {
            "success": False,
            "symbol": symbol,
            "message": f"Unsupported entry timeframe: {entry_timeframe}",
        }

    required_timeframes = (
        ["H4", "M15"] if entry_timeframe == "M15" else ["H4", "M15", "M5"]
    )

    missing_indicators = [
        tf for tf in required_timeframes
        if tf not in indicator_data
    ]

    missing_smc = [
        tf for tf in required_timeframes
        if tf not in smc_data
    ]

    if missing_indicators or missing_smc:
        return {
            "success": False,
            "symbol": symbol,
            "entry_timeframe": entry_timeframe,
            "message": "Incomplete strategy analysis data",
            "missing_indicators": missing_indicators,
            "missing_smc": missing_smc,
        }

    # 1. Determine higher-timeframe market bias (H4 only)
    bias_result = determine_market_bias(indicator_data)

    if not bias_result["success"]:
        return {
            "success": False,
            "symbol": symbol,
            "entry_timeframe": entry_timeframe,
            "message": bias_result["message"],
        }

    market_bias = bias_result["bias"]

    # 2. Identify M15 setup
    m15_result = identify_m15_setup(
        market_bias=market_bias,
        smc_analysis=smc_data["M15"],
    )

    if not m15_result["success"]:
        return {
            "success": False,
            "symbol": symbol,
            "entry_timeframe": entry_timeframe,
            "market_bias": market_bias,
            "message": m15_result["message"],
        }

    if m15_result["setup"] == "NO_SETUP":
        return {
            "success": True,
            "symbol": symbol,
            "entry_timeframe": entry_timeframe,
            "market_bias": market_bias,
            "m15_setup": m15_result,
            "m5_confirmation": None,
            "m1_entry": None,
            "trade_signal": "NO_TRADE",
            "message": m15_result.get("message", "No valid M15 setup identified"),
        }

    direction = "BUY" if m15_result["setup"] == "POTENTIAL_BUY" else "SELL"

    # Mode A: M15 Entry (M5 confirmation is not required)
    if entry_timeframe == "M15":
        return {
            "success": True,
            "symbol": symbol,
            "entry_timeframe": "M15",
            "market_bias": market_bias,
            "m15_setup": m15_result,
            "m5_confirmation": None,
            "m1_entry": None,
            "trade_signal": direction,
            "message": "M15 entry conditions satisfied",
        }

    # Mode B: M5 Entry (M5 confirmation required)
    m5_result = confirm_m5_setup(
        setup=m15_result["setup"],
        m5_smc=smc_data["M5"],
        m5_indicators=indicator_data["M5"],
    )

    if not m5_result["success"] or not m5_result["confirmed"]:
        return {
            "success": True,
            "symbol": symbol,
            "entry_timeframe": "M5",
            "market_bias": market_bias,
            "m15_setup": m15_result,
            "m5_confirmation": m5_result,
            "m1_entry": None,
            "trade_signal": "NO_TRADE",
            "message": m5_result.get("message", "M5 confirmation failed"),
        }

    return {
        "success": True,
        "symbol": symbol,
        "entry_timeframe": "M5",
        "market_bias": market_bias,
        "m15_setup": m15_result,
        "m5_confirmation": m5_result,
        "m1_entry": None,
        "trade_signal": direction,
        "message": "M5 entry conditions satisfied",
    }

