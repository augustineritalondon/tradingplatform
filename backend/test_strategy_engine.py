from typing import Any

from app.services.strategy_engine import analyze_market

timeframe_data = {
    "M1": [{"close": 100}],
    "M5": [{"close": 101}],
    "M15": [{"close": 102}],
    "H1": [{"close": 103}],
    "H4": [{"close": 104}],
}

results = analyze_market(
    symbol="Volatility 25 Index",
    timeframe_data=timeframe_data,
)

print("STRATEGY ENGINE TEST RESULTS")
print("----------------------------")
print(results)

assert results["success"] is True
assert len(results["timeframes_available"]) == 5

print("\nComplete timeframe test passed!")


# Test missing timeframe data
incomplete_data = {
    "M1": [{"close": 100}],
    "M5": [{"close": 101}],
    "M15": [{"close": 102}],
}

missing_results = analyze_market(
    symbol="Volatility 25 Index",
    timeframe_data=incomplete_data,
)

print("\nMISSING TIMEFRAME TEST")
print("----------------------")
print(missing_results)

assert missing_results["success"] is False
assert "H1" in missing_results["missing_timeframes"]
assert "H4" in missing_results["missing_timeframes"]

print("\nMissing timeframe test passed!")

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

        if not indicators.get("ema20") or not indicators.get("ema50"):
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

from app.services.strategy_engine import determine_market_bias


# Test bullish market bias
bullish_data = {
    "H4": {"ema20": 3100, "ema50": 3050},
    "H1": {"ema20": 3080, "ema50": 3060},
}

bullish_result = determine_market_bias(bullish_data)

print("\nBULLISH MARKET TEST")
print("-------------------")
print(bullish_result)

assert bullish_result["bias"] == "BULLISH"


# Test bearish market bias
bearish_data = {
    "H4": {"ema20": 3000, "ema50": 3050},
    "H1": {"ema20": 3020, "ema50": 3060},
}

bearish_result = determine_market_bias(bearish_data)

print("\nBEARISH MARKET TEST")
print("-------------------")
print(bearish_result)

assert bearish_result["bias"] == "BEARISH"


# Test neutral market bias (H4 EMA20 == EMA50)
neutral_data = {
    "H4": {"ema20": 3050, "ema50": 3050},
    "H1": {"ema20": 3020, "ema50": 3060},
}

neutral_result = determine_market_bias(neutral_data)

print("\nNEUTRAL MARKET TEST")
print("-------------------")
print(neutral_result)

assert neutral_result["bias"] == "NEUTRAL"

# H4 bullish with H1 bearish still produces BULLISH (H4 sole bias)
h4_bull_h1_bear = determine_market_bias({
    "H4": {"ema20": 3100, "ema50": 3050},
    "H1": {"ema20": 3020, "ema50": 3060},
})
assert h4_bull_h1_bear["bias"] == "BULLISH"

print("\nAll market bias tests passed!")


from app.services.strategy_engine import identify_m15_setup


# Test potential BUY setup

bullish_smc = {
    "success": True,
    "candles_analyzed": 100,
    "market_structure": {
        "current_structure": "BULLISH"
    },
    "premium_discount": {
        "current_zone": "DISCOUNT"
    },
    "liquidity": {
        "sweeps": [
            {
                "direction": "BULLISH",
                "liquidity": "SELL_SIDE",
                "sweep_index": 96,
            }
        ],
        "inducements": [],
    },
    "order_blocks": [
        {
            "direction": "BULLISH",
            "invalidated": False,
            "fully_mitigated": False,
            "bos_index": 97,
        }
    ],
    "fair_value_gaps": [],
}


buy_result = identify_m15_setup(
    market_bias="BULLISH",
    smc_analysis=bullish_smc,
)

print("\nPOTENTIAL BUY SETUP TEST")
print("------------------------")
print(buy_result)

assert buy_result["setup"] == "POTENTIAL_BUY"


# Test potential SELL setup

bearish_smc = {
    "success": True,
    "candles_analyzed": 100,
    "market_structure": {
        "current_structure": "BEARISH"
    },
    "premium_discount": {
        "current_zone": "PREMIUM"
    },
    "liquidity": {
        "sweeps": [
            {
                "direction": "BEARISH",
                "liquidity": "BUY_SIDE",
                "sweep_index": 96,
            }
        ],
        "inducements": [],
    },
    "order_blocks": [],
    "fair_value_gaps": [
        {
            "direction": "BEARISH",
            "formation_index": 97,
            "filled": False,
        }
    ],
}


sell_result = identify_m15_setup(
    market_bias="BEARISH",
    smc_analysis=bearish_smc,
)

print("\nPOTENTIAL SELL SETUP TEST")
print("-------------------------")
print(sell_result)

assert sell_result["setup"] == "POTENTIAL_SELL"


# Test rejected setup
rejected_result = identify_m15_setup(
    market_bias="BULLISH",
    smc_analysis=bearish_smc,
)

print("\nREJECTED SETUP TEST")
print("-------------------")
print(rejected_result)

assert rejected_result["setup"] == "NO_SETUP"


print("\nAll M15 setup tests passed!")

from app.services.strategy_engine import confirm_m5_setup


# Test BUY confirmation
buy_m5_smc = {
    "success": True,
    "candles_analyzed": 100,
    "latest_candle": {
        "timestamp": "2026-12-06T13:00:00",
        "open": 100,
        "high": 106,
        "low": 99,
        "close": 104,
    },
    "market_structure": {
        "current_structure": "BULLISH",
        "events": [
            {
                "type": "BOS",
                "direction": "BULLISH",
                "break_index": 97,
            }
        ],
    },
    "order_blocks": [
        {
            "direction": "BULLISH",
            "invalidated": False,
            "fully_mitigated": False,
            "bos_index": 97,
            "zone_high": 105,
            "zone_low": 100,
        }
    ],
    "fair_value_gaps": [],
}

buy_m5_indicators = {
    "ema20": 3100,
    "ema50": 3050,
    "rsi": 65,
}

buy_confirmation = confirm_m5_setup(
    setup="POTENTIAL_BUY",
    m5_smc=buy_m5_smc,
    m5_indicators=buy_m5_indicators,
)

print("\nM5 BUY CONFIRMATION TEST")
print("------------------------")
print(buy_confirmation)

assert buy_confirmation["confirmed"] is True


# Test SELL confirmation
sell_m5_smc = {
    "success": True,
    "candles_analyzed": 100,
    "latest_candle": {
        "timestamp": "2026-12-06T13:00:00",
        "open": 104,
        "high": 105,
        "low": 99,
        "close": 100,
    },
    "market_structure": {
        "current_structure": "BEARISH",
        "events": [
            {
                "type": "CHoCH",
                "direction": "BEARISH",
                "break_index": 97,
            }
        ],
    },
    "order_blocks": [],
    "fair_value_gaps": [
        {
            "direction": "BEARISH",
            "formation_index": 97,
            "filled": False,
            "zone_high": 103,
            "zone_low": 100,
        }
    ],
}

sell_m5_indicators = {
    "ema20": 3000,
    "ema50": 3050,
    "rsi": 35,
}

sell_confirmation = confirm_m5_setup(
    setup="POTENTIAL_SELL",
    m5_smc=sell_m5_smc,
    m5_indicators=sell_m5_indicators,
)

print("\nM5 SELL CONFIRMATION TEST")
print("-------------------------")
print(sell_confirmation)

assert sell_confirmation["confirmed"] is True

# Test rejection when latest candle does not interact with the order block

no_interaction_m5_smc = {
    **buy_m5_smc,
    "latest_candle": {
        "timestamp": "2026-12-06T13:05:00",
        "open": 110,
        "high": 115,
        "low": 109,
        "close": 112,
    },
}

no_interaction_result = confirm_m5_setup(
    setup="POTENTIAL_BUY",
    m5_smc=no_interaction_m5_smc,
    m5_indicators=buy_m5_indicators,
)

assert no_interaction_result["confirmed"] is False
print("M5 zone non-interaction rejection passed!")

# Test rejected confirmation
rejected_confirmation = confirm_m5_setup(
    setup="POTENTIAL_BUY",
    m5_smc=sell_m5_smc,
    m5_indicators=buy_m5_indicators,
)

print("\nM5 REJECTED CONFIRMATION TEST")
print("-----------------------------")
print(rejected_confirmation)

assert rejected_confirmation["confirmed"] is False


print("\nAll M5 confirmation tests passed!")

# Test stale M5 structure rejection
stale_m5_smc = {
    **buy_m5_smc,
    "market_structure": {
        "current_structure": "BULLISH",
        "events": [
            {
                "type": "BOS",
                "direction": "BULLISH",
                "break_index": 70,
            }
        ],
    },
}

stale_m5_result = confirm_m5_setup(
    setup="POTENTIAL_BUY",
    m5_smc=stale_m5_smc,
    m5_indicators=buy_m5_indicators,
)

assert stale_m5_result["confirmed"] is False
print("Stale M5 structure rejection passed!")

# Test invalidated M5 order block rejection
invalidated_m5_smc = {
    **buy_m5_smc,
    "order_blocks": [
        {
            **buy_m5_smc["order_blocks"][0],
            "invalidated": True,
        }
    ],
}

invalidated_m5_result = confirm_m5_setup(
    setup="POTENTIAL_BUY",
    m5_smc=invalidated_m5_smc,
    m5_indicators=buy_m5_indicators,
)

assert invalidated_m5_result["confirmed"] is False
print("Invalidated M5 order block rejection passed!")

# Test fully mitigated M5 order block rejection
fully_mitigated_m5_smc = {
    **buy_m5_smc,
    "order_blocks": [
        {
            **buy_m5_smc["order_blocks"][0],
            "fully_mitigated": True,
        }
    ],
}

fully_mitigated_m5_result = confirm_m5_setup(
    setup="POTENTIAL_BUY",
    m5_smc=fully_mitigated_m5_smc,
    m5_indicators=buy_m5_indicators,
)

assert fully_mitigated_m5_result["confirmed"] is False
print("Fully mitigated M5 order block rejection passed!")

# Test filled M5 fair value gap rejection
filled_m5_smc = {
    **sell_m5_smc,
    "fair_value_gaps": [
        {
            **sell_m5_smc["fair_value_gaps"][0],
            "filled": True,
        }
    ],
}

filled_m5_result = confirm_m5_setup(
    setup="POTENTIAL_SELL",
    m5_smc=filled_m5_smc,
    m5_indicators=sell_m5_indicators,
)

assert filled_m5_result["confirmed"] is False
print("Filled M5 fair value gap rejection passed!")

from app.services.strategy_engine import identify_m1_entry


# Test BUY entry
buy_m1_smc = {
    "success": True,
    "candles_analyzed": 100,
    "market_structure": {
        "current_structure": "BULLISH",
        "events": [
            {
                "type": "BOS",
                "direction": "BULLISH",
                "break_index": 97,
            }
        ],
    },
}

buy_m1_indicators = {
    "ema20": 3100,
    "ema50": 3050,
    "rsi": 65,
}

buy_m5_confirmation = {
    "success": True,
    "confirmed": True,
    "setup": "POTENTIAL_BUY",
}

buy_entry = identify_m1_entry(
    m5_confirmation=buy_m5_confirmation,
    m1_smc=buy_m1_smc,
    m1_indicators=buy_m1_indicators,
)

print("\nM1 BUY ENTRY TEST")
print("-----------------")
print(buy_entry)

assert buy_entry["entry_ready"] is True
assert buy_entry["direction"] == "BUY"


# Test SELL entry
sell_m1_smc = {
    "success": True,
    "candles_analyzed": 100,
    "market_structure": {
        "current_structure": "BEARISH",
        "events": [
            {
                "type": "CHoCH",
                "direction": "BEARISH",
                "break_index": 97,
            }
        ],
    },
}

sell_m1_indicators = {
    "ema20": 3000,
    "ema50": 3050,
    "rsi": 35,
}

sell_m5_confirmation = {
    "success": True,
    "confirmed": True,
    "setup": "POTENTIAL_SELL",
}

sell_entry = identify_m1_entry(
    m5_confirmation=sell_m5_confirmation,
    m1_smc=sell_m1_smc,
    m1_indicators=sell_m1_indicators,
)

print("\nM1 SELL ENTRY TEST")
print("------------------")
print(sell_entry)

assert sell_entry["entry_ready"] is True
assert sell_entry["direction"] == "SELL"


# Test rejected entry
rejected_entry = identify_m1_entry(
    m5_confirmation=buy_m5_confirmation,
    m1_smc=sell_m1_smc,
    m1_indicators=buy_m1_indicators,
)

print("\nM1 REJECTED ENTRY TEST")
print("----------------------")
print(rejected_entry)

assert rejected_entry["entry_ready"] is False
assert rejected_entry["direction"] is None


print("\nAll M1 entry tests passed!")

# Test stale M1 structure rejection
stale_m1_smc = {
    **buy_m1_smc,
    "market_structure": {
        "current_structure": "BULLISH",
        "events": [
            {
                "type": "BOS",
                "direction": "BULLISH",
                "break_index": 90,
            }
        ],
    },
}

stale_m1_result = identify_m1_entry(
    m5_confirmation=buy_m5_confirmation,
    m1_smc=stale_m1_smc,
    m1_indicators=buy_m1_indicators,
)

assert stale_m1_result["entry_ready"] is False
assert stale_m1_result["direction"] is None

print("Stale M1 structure rejection passed!")

# Test wrong-direction M1 structure rejection
wrong_direction_m1_smc = {
    **buy_m1_smc,
    "market_structure": {
        "current_structure": "BULLISH",
        "events": [
            {
                "type": "CHoCH",
                "direction": "BEARISH",
                "break_index": 98,
            }
        ],
    },
}

wrong_direction_m1_result = identify_m1_entry(
    m5_confirmation=buy_m5_confirmation,
    m1_smc=wrong_direction_m1_smc,
    m1_indicators=buy_m1_indicators,
)

assert wrong_direction_m1_result["entry_ready"] is False
assert wrong_direction_m1_result["direction"] is None

print("Wrong-direction M1 structure rejection passed!")

from app.services.strategy_engine import analyze_strategy


# Prepare bullish indicator data
strategy_indicators = {
    "H4": {"ema20": 3100, "ema50": 3050, "rsi": 65},
    "H1": {"ema20": 3080, "ema50": 3060, "rsi": 60},
    "M15": {"ema20": 3070, "ema50": 3050, "rsi": 58},
    "M5": {"ema20": 3100, "ema50": 3050, "rsi": 65},
    "M1": {"ema20": 3100, "ema50": 3050, "rsi": 65},
}

# Prepare SMC data
strategy_smc = {
    "H4": {"success": True},
    "H1": {"success": True},

    "M15": bullish_smc,

    "M5": buy_m5_smc,

    "M1": buy_m1_smc,
}


# Test complete BUY strategy
strategy_result = analyze_strategy(
    symbol="Volatility 25 Index",
    indicator_data=strategy_indicators,
    smc_data=strategy_smc,
)

print("\nUNIFIED STRATEGY TEST")
print("---------------------")
print(strategy_result)

assert strategy_result["success"] is True
assert strategy_result["market_bias"] == "BULLISH"
assert strategy_result["trade_signal"] == "BUY"

print("\nUnified BUY strategy test passed!")


# Test missing timeframe data
incomplete_smc = {
    "M15": strategy_smc["M15"],
}

incomplete_result = analyze_strategy(
    symbol="Volatility 25 Index",
    indicator_data=strategy_indicators,
    smc_data=incomplete_smc,
)

print("\nINCOMPLETE DATA TEST")
print("--------------------")
print(incomplete_result)

assert incomplete_result["success"] is False

print("\nIncomplete data test passed!")


# Test stale liquidity sweep rejection
stale_sweep_smc = {
    **bullish_smc,
    "liquidity": {
        "sweeps": [
            {
                "direction": "BULLISH",
                "liquidity": "SELL_SIDE",
                "sweep_index": 70,
            }
        ],
        "inducements": [],
    },
}

stale_result = identify_m15_setup("BULLISH", stale_sweep_smc)

assert stale_result["setup"] == "NO_SETUP"
print("Stale liquidity sweep rejection passed!")


# Test invalidated order block rejection
invalid_ob_smc = {
    **bullish_smc,
    "order_blocks": [
        {
            "direction": "BULLISH",
            "invalidated": True,
            "fully_mitigated": False,
            "bos_index": 97,
        }
    ],
}

invalid_ob_result = identify_m15_setup("BULLISH", invalid_ob_smc)

assert invalid_ob_result["setup"] == "NO_SETUP"
print("Invalidated order block rejection passed!")


# Test fully mitigated order block rejection
mitigated_ob_smc = {
    **bullish_smc,
    "order_blocks": [
        {
            "direction": "BULLISH",
            "invalidated": False,
            "fully_mitigated": True,
            "bos_index": 97,
        }
    ],
}

mitigated_ob_result = identify_m15_setup("BULLISH", mitigated_ob_smc)

assert mitigated_ob_result["setup"] == "NO_SETUP"
print("Fully mitigated order block rejection passed!")


# Test filled FVG rejection
filled_fvg_smc = {
    **bearish_smc,
    "fair_value_gaps": [
        {
            "direction": "BEARISH",
            "formation_index": 97,
            "filled": True,
        }
    ],
}

filled_fvg_result = identify_m15_setup("BEARISH", filled_fvg_smc)

assert filled_fvg_result["setup"] == "NO_SETUP"
print("Filled FVG rejection passed!")


# Test valid inducement confirmation
inducement_smc = {
    **bullish_smc,
    "liquidity": {
        "sweeps": [],
        "inducements": [
            {
                "direction": "BULLISH",
                "sweep_index": 95,
                "break_index": 98,
            }
        ],
    },
}

inducement_result = identify_m15_setup("BULLISH", inducement_smc)

assert inducement_result["setup"] == "POTENTIAL_BUY"
assert inducement_result["smc_confirmation"]["recent_inducement"] is True
print("Valid inducement confirmation passed!")

print("\nAll additional M15 SMC tests passed!")
