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

    required_timeframes = ["H4", "H1"]

    for timeframe in required_timeframes:
        if timeframe not in indicator_data:
            return {
                "success": False,
                "message": f"Missing indicator data for {timeframe}",
                "bias": "NEUTRAL",
            }

        indicators = indicator_data[timeframe]

        if indicators.get("ema20") is None or indicators.get("ema50") is None:
            return {
                "success": False,
                "message": f"Missing EMA values for {timeframe}",
                "bias": "NEUTRAL",
            }

    h4_ema20 = indicator_data["H4"]["ema20"]
    h4_ema50 = indicator_data["H4"]["ema50"]

    h1_ema20 = indicator_data["H1"]["ema20"]
    h1_ema50 = indicator_data["H1"]["ema50"]

    if h4_ema20 > h4_ema50 and h1_ema20 > h1_ema50:
        bias = "BULLISH"

    elif h4_ema20 < h4_ema50 and h1_ema20 < h1_ema50:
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
            "H1": {
                "ema20": h1_ema20,
                "ema50": h1_ema50,
            },
        },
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
        if (
            market_structure == "BULLISH"
            and current_zone == "DISCOUNT"
        ):
            return {
                "success": True,
                "setup": "POTENTIAL_BUY",
                "market_bias": market_bias,
                "market_structure": market_structure,
                "price_zone": current_zone,
                "message": "Bullish M15 setup conditions identified",
            }

    elif market_bias == "BEARISH":
        if (
            market_structure == "BEARISH"
            and current_zone == "PREMIUM"
        ):
            return {
                "success": True,
                "setup": "POTENTIAL_SELL",
                "market_bias": market_bias,
                "market_structure": market_structure,
                "price_zone": current_zone,
                "message": "Bearish M15 setup conditions identified",
            }

    return {
        "success": True,
        "setup": "NO_SETUP",
        "market_bias": market_bias,
        "market_structure": market_structure,
        "price_zone": current_zone,
        "message": "M15 setup conditions not satisfied",
    }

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

    if setup == "POTENTIAL_BUY":
        confirmed = (
            market_structure == "BULLISH"
            and ema20 > ema50
            and rsi > 50
        )

    else:
        confirmed = (
            market_structure == "BEARISH"
            and ema20 < ema50
            and rsi < 50
        )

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
        "message": (
            "M5 confirmation successful"
            if confirmed
            else "M5 confirmation conditions not satisfied"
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
        entry_ready = (
            market_structure == "BULLISH"
            and ema20 > ema50
            and rsi > 50
        )

        direction = "BUY"

    elif setup == "POTENTIAL_SELL":
        entry_ready = (
            market_structure == "BEARISH"
            and ema20 < ema50
            and rsi < 50
        )

        direction = "SELL"

    else:
        return {
            "success": False,
            "entry_ready": False,
            "message": "Unknown trading setup",
        }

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
) -> dict[str, Any]:

    required_timeframes = ["M1", "M5", "M15", "H1", "H4"]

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
            "message": "Incomplete strategy analysis data",
            "missing_indicators": missing_indicators,
            "missing_smc": missing_smc,
        }

    # 1. Determine higher-timeframe market bias
    bias_result = determine_market_bias(indicator_data)

    if not bias_result["success"]:
        return {
            "success": False,
            "symbol": symbol,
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
            "market_bias": market_bias,
            "message": m15_result["message"],
        }

    if m15_result["setup"] == "NO_SETUP":
        return {
            "success": True,
            "symbol": symbol,
            "market_bias": market_bias,
            "m15_setup": m15_result,
            "m5_confirmation": None,
            "m1_entry": None,
            "trade_signal": "NO_TRADE",
            "message": "No valid M15 setup identified",
        }

    # 3. Confirm setup using M5
    m5_result = confirm_m5_setup(
        setup=m15_result["setup"],
        m5_smc=smc_data["M5"],
        m5_indicators=indicator_data["M5"],
    )

    if not m5_result["success"] or not m5_result["confirmed"]:
        return {
            "success": True,
            "symbol": symbol,
            "market_bias": market_bias,
            "m15_setup": m15_result,
            "m5_confirmation": m5_result,
            "m1_entry": None,
            "trade_signal": "NO_TRADE",
            "message": "M5 confirmation failed",
        }

    # 4. Identify entry using M1
    m1_result = identify_m1_entry(
        m5_confirmation=m5_result,
        m1_smc=smc_data["M1"],
        m1_indicators=indicator_data["M1"],
    )

    if not m1_result["success"] or not m1_result["entry_ready"]:
        return {
            "success": True,
            "symbol": symbol,
            "market_bias": market_bias,
            "m15_setup": m15_result,
            "m5_confirmation": m5_result,
            "m1_entry": m1_result,
            "trade_signal": "NO_TRADE",
            "message": "M1 entry conditions not satisfied",
        }

    # 5. Return consolidated strategy result
    return {
        "success": True,
        "symbol": symbol,
        "market_bias": market_bias,
        "m15_setup": m15_result,
        "m5_confirmation": m5_result,
        "m1_entry": m1_result,
        "trade_signal": m1_result["direction"],
        "message": "Strategy conditions satisfied",
    }

