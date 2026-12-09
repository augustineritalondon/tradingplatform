
from app.services.trade_engine import analyze_trade_opportunity
from app.services.risk_manager import DEFAULT_RISK_CONFIG


# Simulated bullish indicator data
indicator_data = {
    "H4": {"ema20": 3100, "ema50": 3050, "rsi": 65},
    "H1": {"ema20": 3080, "ema50": 3060, "rsi": 60},
    "M15": {"ema20": 3070, "ema50": 3050, "rsi": 58},
    "M5": {"ema20": 3100, "ema50": 3050, "rsi": 65, "atr": 3.0},
    "M1": {"ema20": 3100, "ema50": 3050, "rsi": 65},
}


# Simulated SMC data
smc_data = {
    "H4": {"success": True},
    "H1": {"success": True},
    "M15": {
        "success": True,
        "candles_analyzed": 100,
        "market_structure": {"current_structure": "BULLISH"},
        "premium_discount": {"current_zone": "DISCOUNT"},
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
    },
    "M5": {
        "success": True,
        "candles_analyzed": 100,
        "latest_candle": {
            "timestamp": "2026-12-06T13:00:00",
            "open": 100,
            "high": 105,
            "low": 99,
            "close": 100,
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
        "swings": [
            {
                "swing_low": 2992,
                "swing_high": 3010,
                "index": 25,
            }
        ],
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
    },
    "M1": {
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
    },
}


account_data = {
    "balance": 1000,
}


market_data = {
    "entry_price": 3000,
    "stop_loss": 2990,
    "tick_size": 1,
    "tick_value": 1,
    "min_volume": 0.01,
    "max_volume": 100,
    "volume_step": 0.01,
}


trading_state = {
    "open_trades": 0,
    "trades_today": 1,
    "daily_loss_percentage": 0.5,
}


# Test approved BUY opportunity
result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=market_data,
    trading_state=trading_state,
)

print("\nAPPROVED TRADE TEST")
print("-------------------")
print(result)

assert result["success"] is True
assert result["status"] == "APPROVED"
assert result["risk_assessment"]["direction"] == "BUY"
assert result["risk_assessment"]["volume"] == 1.0


# Test rejection when daily loss limit is reached
blocked_state = trading_state.copy()
blocked_state["daily_loss_percentage"] = 3.0

blocked_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=market_data,
    trading_state=blocked_state,
)

print("\nREJECTED TRADE TEST")
print("-------------------")
print(blocked_result)

assert blocked_result["success"] is False
assert blocked_result["status"] == "REJECTED"
assert blocked_result["stage"] == "RISK_MANAGEMENT"


# Test rejection when required market data is missing
invalid_market_data = market_data.copy()
del invalid_market_data["tick_value"]

invalid_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=invalid_market_data,
    trading_state=trading_state,
)

print("\nINVALID INPUT TEST")
print("------------------")
print(invalid_result)

assert invalid_result["success"] is False
assert invalid_result["status"] == "REJECTED"
assert invalid_result["stage"] == "INPUT_VALIDATION"
assert "tick_value" in invalid_result["message"]


# Test rejection when account balance is zero
invalid_account = {"balance": 0}

balance_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=invalid_account,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=market_data,
    trading_state=trading_state,
)

print("\nINVALID BALANCE TEST")
print("--------------------")
print(balance_result)

assert balance_result["success"] is False
assert balance_result["stage"] == "INPUT_VALIDATION"


# Test rejection when entry price is zero
invalid_price_data = market_data.copy()
invalid_price_data["entry_price"] = 0

price_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=invalid_price_data,
    trading_state=trading_state,
)

print("\nINVALID ENTRY PRICE TEST")
print("------------------------")
print(price_result)

assert price_result["success"] is False
assert price_result["stage"] == "INPUT_VALIDATION"


# Test rejection when stop loss is negative
invalid_sl_data = market_data.copy()
invalid_sl_data["stop_loss"] = -10

sl_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=invalid_sl_data,
    trading_state=trading_state,
)

print("\nINVALID STOP LOSS TEST")
print("----------------------")
print(sl_result)

assert sl_result["success"] is False
assert sl_result["stage"] == "INPUT_VALIDATION"


# Test rejection when stop loss equals entry price
equal_price_data = market_data.copy()
equal_price_data["stop_loss"] = equal_price_data["entry_price"]

equal_price_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=equal_price_data,
    trading_state=trading_state,
)

print("\nEQUAL ENTRY AND STOP LOSS TEST")
print("------------------------------")
print(equal_price_result)

assert equal_price_result["success"] is False
assert equal_price_result["stage"] == "INPUT_VALIDATION"
assert "cannot equal" in equal_price_result["message"]


# Test BUY rejection when stop loss is above entry
invalid_buy_data = market_data.copy()
invalid_buy_data["stop_loss"] = 3010

buy_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=invalid_buy_data,
    trading_state=trading_state,
)

print("\nINVALID BUY STOP LOSS TEST")
print("--------------------------")
print(buy_result)

assert buy_result["success"] is False
assert buy_result["stage"] == "INPUT_VALIDATION"
assert "BUY stop loss" in buy_result["message"]


# Simulated bearish data for SELL validation
bearish_indicators = {
    "H4": {"ema20": 3000, "ema50": 3050},
    "H1": {"ema20": 3020, "ema50": 3060},
    "M15": {"ema20": 3030, "ema50": 3050},
    "M5": {"ema20": 3000, "ema50": 3050, "rsi": 35},
    "M1": {"ema20": 3000, "ema50": 3050, "rsi": 35},
}

bearish_smc = {
    "H4": {"success": True},
    "H1": {"success": True},
    "M15": {
        "success": True,
        "candles_analyzed": 100,
        "market_structure": {"current_structure": "BEARISH"},
        "premium_discount": {"current_zone": "PREMIUM"},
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
    },
    "M5": {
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
    },
    "M1": {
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
    },
}


# Test SELL rejection when stop loss is below entry
invalid_sell_data = market_data.copy()
invalid_sell_data["stop_loss"] = 2990

sell_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=bearish_indicators,
    smc_data=bearish_smc,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=invalid_sell_data,
    trading_state=trading_state,
)

print("\nINVALID SELL STOP LOSS TEST")
print("---------------------------")
print(sell_result)

assert sell_result["success"] is False
assert sell_result["stage"] == "INPUT_VALIDATION"
assert "SELL stop loss" in sell_result["message"]


# Test rejection when tick size is zero
invalid_tick_data = market_data.copy()
invalid_tick_data["tick_size"] = 0

tick_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=invalid_tick_data,
    trading_state=trading_state,
)

print("\nINVALID TICK SIZE TEST")
print("----------------------")
print(tick_result)

assert tick_result["success"] is False
assert tick_result["stage"] == "INPUT_VALIDATION"
assert "tick_size" in tick_result["message"]


# Test rejection when maximum volume is below minimum volume
invalid_volume_data = market_data.copy()
invalid_volume_data["min_volume"] = 10
invalid_volume_data["max_volume"] = 5

volume_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=invalid_volume_data,
    trading_state=trading_state,
)

print("\nINVALID VOLUME RANGE TEST")
print("-------------------------")
print(volume_result)

assert volume_result["success"] is False
assert volume_result["stage"] == "INPUT_VALIDATION"
assert "Maximum volume" in volume_result["message"]


# Test rejection when open trades is negative
negative_open_trades = trading_state.copy()
negative_open_trades["open_trades"] = -1

open_trades_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=market_data,
    trading_state=negative_open_trades,
)

print("\nNEGATIVE OPEN TRADES TEST")
print("-------------------------")
print(open_trades_result)

assert open_trades_result["success"] is False
assert open_trades_result["status"] == "REJECTED"
assert open_trades_result["stage"] == "INPUT_VALIDATION"
assert "Open trades cannot be negative" in open_trades_result["message"]


# Test rejection when trades today is negative
negative_trades_today = trading_state.copy()
negative_trades_today["trades_today"] = -1

trades_today_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=market_data,
    trading_state=negative_trades_today,
)

print("\nNEGATIVE TRADES TODAY TEST")
print("--------------------------")
print(trades_today_result)

assert trades_today_result["success"] is False
assert trades_today_result["status"] == "REJECTED"
assert trades_today_result["stage"] == "INPUT_VALIDATION"
assert "Trades today cannot be negative" in trades_today_result["message"]


# Test rejection when daily loss percentage is negative
negative_daily_loss = trading_state.copy()
negative_daily_loss["daily_loss_percentage"] = -1

daily_loss_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=market_data,
    trading_state=negative_daily_loss,
)

print("\nNEGATIVE DAILY LOSS TEST")
print("------------------------")
print(daily_loss_result)

assert daily_loss_result["success"] is False
assert daily_loss_result["status"] == "REJECTED"
assert daily_loss_result["stage"] == "INPUT_VALIDATION"
assert "Daily loss percentage cannot be negative" in daily_loss_result["message"]


print("\nALL TRADE ENGINE TESTS PASSED!")

fractional_open_trades = trading_state.copy()
fractional_open_trades["open_trades"] = 1.5

fractional_open_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=market_data,
    trading_state=fractional_open_trades,
)

print("\nFRACTIONAL OPEN TRADES TEST")
print("---------------------------")
print(fractional_open_result)

assert fractional_open_result["success"] is False
assert fractional_open_result["stage"] == "INPUT_VALIDATION"
assert "Open trades must be an integer" in fractional_open_result["message"]

fractional_trades_today = trading_state.copy()
fractional_trades_today["trades_today"] = 2.7

fractional_today_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=market_data,
    trading_state=fractional_trades_today,
)

print("\nFRACTIONAL TRADES TODAY TEST")
print("----------------------------")
print(fractional_today_result)

assert fractional_today_result["success"] is False
assert fractional_today_result["stage"] == "INPUT_VALIDATION"
assert "Trades today must be an integer" in fractional_today_result["message"]

print("\nALL TRADE ENGINE TESTS PASSED!")

# Test rejection when daily loss percentage exceeds 100
excessive_daily_loss = trading_state.copy()
excessive_daily_loss["daily_loss_percentage"] = 101

excessive_loss_result = analyze_trade_opportunity(
    symbol="Volatility 25 Index",
    indicator_data=indicator_data,
    smc_data=smc_data,
    account_data=account_data,
    risk_config=DEFAULT_RISK_CONFIG,
    market_data=market_data,
    trading_state=excessive_daily_loss,
)

print("\nEXCESSIVE DAILY LOSS TEST")
print("-------------------------")
print(excessive_loss_result)

assert excessive_loss_result["success"] is False
assert excessive_loss_result["stage"] == "INPUT_VALIDATION"
assert "cannot exceed 100" in excessive_loss_result["message"]

print("\nALL TRADE ENGINE TESTS PASSED!")