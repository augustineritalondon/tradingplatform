import math
from app.services.strategy_engine import analyze_strategy
from app.services.risk_manager import assess_trade_risk
from app.services.stop_loss_engine import generate_swing_stop_loss



def validate_trade_inputs(
    account_data,
    market_data,
    trading_state,
    direction,
):
    required_fields = {
        "account_data": ["balance"],
        "market_data": [
            "entry_price",
            "stop_loss",
            "tick_size",
            "tick_value",
            "min_volume",
            "max_volume",
            "volume_step",
        ],
        "trading_state": [
            "open_trades",
            "trades_today",
            "daily_loss_percentage",
        ],
    }

    data_sources = {
        "account_data": account_data,
        "market_data": market_data,
        "trading_state": trading_state,
    }

    # 1. Check required fields and numeric values
    for source_name, fields in required_fields.items():
        source = data_sources[source_name]

        if not isinstance(source, dict):
            return {
                "valid": False,
                "message": f"{source_name} must be a dictionary",
            }

        for field in fields:
            if field not in source:
                return {
                    "valid": False,
                    "message": f"Missing required field: {field}",
                }

            value = source[field]

            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return {
                    "valid": False,
                    "message": f"{field} must be numeric",
                }

            if not math.isfinite(value):
                return {
                    "valid": False,
                    "message": f"{field} must be a finite number",
                }

    # 2. Validate account balance
    if account_data["balance"] <= 0:
        return {
            "valid": False,
            "message": "Account balance must be greater than zero",
        }

    # 3. Validate entry price and stop loss
    entry_price = market_data["entry_price"]

    if entry_price <= 0:
        return {
            "valid": False,
            "message": "Entry price must be greater than zero",
    }

    # Validate stop loss only when it has been generated
    if "stop_loss" in market_data:
        stop_loss = market_data["stop_loss"]

        if stop_loss <= 0:
            return {
            "valid": False,
            "message": "Stop loss must be greater than zero",
        }

    if stop_loss == entry_price:
        return {
            "valid": False,
            "message": "Stop loss cannot equal entry price",
        }

    if direction == "BUY" and stop_loss >= entry_price:
        return {
            "valid": False,
            "message": "BUY stop loss must be below entry price",
        }

    if direction == "SELL" and stop_loss <= entry_price:
        return {
            "valid": False,
            "message": "SELL stop loss must be above entry price",
        }

    if entry_price <= 0 or stop_loss <= 0:
        return {
            "valid": False,
            "message": "Entry price and stop loss must be greater than zero",
        }

    if stop_loss == entry_price:
        return {
            "valid": False,
            "message": "Stop loss cannot equal entry price",
        }

    # 4. Validate trade direction
    if direction not in ["BUY", "SELL"]:
        return {
            "valid": False,
            "message": "Invalid trade direction",
        }

    if direction == "BUY" and stop_loss >= entry_price:
        return {
            "valid": False,
            "message": "BUY stop loss must be below entry price",
        }

    if direction == "SELL" and stop_loss <= entry_price:
        return {
            "valid": False,
            "message": "SELL stop loss must be above entry price",
        }

    # 5. Validate trading specifications
    positive_fields = [
        "tick_size",
        "tick_value",
        "min_volume",
        "max_volume",
        "volume_step",
    ]

    for field in positive_fields:
        if market_data[field] <= 0:
            return {
                "valid": False,
                "message": f"{field} must be greater than zero",
            }

    if market_data["max_volume"] < market_data["min_volume"]:
        return {
            "valid": False,
            "message": "Maximum volume cannot be less than minimum volume",
        }

    if not isinstance(trading_state["open_trades"], int):
        return {
            "valid": False,
            "message": "Open trades must be an integer",
        }

    if not isinstance(trading_state["trades_today"], int):
        return {
            "valid": False,
            "message": "Trades today must be an integer",
        }

    if trading_state["open_trades"] < 0:
        return {
            "valid": False,
            "message": "Open trades cannot be negative",
        }

    if trading_state["trades_today"] < 0:
        return {
            "valid": False,
            "message": "Trades today cannot be negative",
        }

    if trading_state["daily_loss_percentage"] < 0:
        return {
            "valid": False,
            "message": "Daily loss percentage cannot be negative",
        }
    
    if trading_state["daily_loss_percentage"] > 100:
        return {
            "valid": False,
            "message": "Daily loss percentage cannot exceed 100",
        }

    # 6. All validations passed
    return {
        "valid": True,
        "message": "Trade inputs are valid",
    }


def analyze_trade_opportunity(
    symbol,
    indicator_data,
    smc_data,
    account_data,
    risk_config,
    market_data,
    trading_state,
):
    # 1. Run strategy analysis
    strategy_result = analyze_strategy(
        symbol=symbol,
        indicator_data=indicator_data,
        smc_data=smc_data,
    )

    if not strategy_result["success"]:
        return {
            "success": False,
            "status": "REJECTED",
            "stage": "STRATEGY",
            "message": strategy_result["message"],
        }

    trade_signal = strategy_result["trade_signal"]

    if trade_signal not in ["BUY", "SELL"]:
        return {
            "success": True,
            "status": "NO_TRADE",
            "message": "No valid trading opportunity identified",
            "strategy": strategy_result,
        }

    # Validate inputs before generating stop loss
    preliminary_market_data = dict(market_data)

    preliminary_validation = validate_trade_inputs(
        account_data,
        preliminary_market_data,
        trading_state,
        direction=trade_signal,
    )

    if not preliminary_validation["valid"]:
        return {
            "success": False,
            "status": "REJECTED",
            "stage": "INPUT_VALIDATION",
            "message": preliminary_validation["message"],
        }

    # 2. Generate swing-based stop loss using M5 market structure
    market_data = dict(market_data)

    stop_loss_result = generate_swing_stop_loss(
        smc_analysis=smc_data.get("M5", {}),
        direction=trade_signal,
        entry_price=market_data.get("entry_price"),
        atr=indicator_data.get("M5", {}).get("atr"),
        tick_size=market_data.get("tick_size"),
    )

    if not stop_loss_result["success"]:
        return {
            "success": False,
            "status": "REJECTED",
            "stage": "STOP_LOSS",
            "message": stop_loss_result["message"],
    }

    market_data["stop_loss"] = stop_loss_result["stop_loss"]

    validation_result = validate_trade_inputs(
        account_data,
        market_data,
        trading_state,
        direction=trade_signal,
    )

    if not validation_result["valid"]:
        return {
            "success": False,
            "status": "REJECTED",
            "stage": "INPUT_VALIDATION",
            "message": validation_result["message"],
        }

    # 2. Prepare market and account information
    entry_price = market_data["entry_price"]

    stop_loss = market_data["stop_loss"]

    # 3. Assess trade risk
    risk_result = assess_trade_risk(
        balance=account_data["balance"],
        entry_price=entry_price,
        stop_loss=stop_loss,
        direction=trade_signal,
        config=risk_config,
        open_trades=trading_state["open_trades"],
        trades_today=trading_state["trades_today"],
        daily_loss_percentage=trading_state["daily_loss_percentage"],
        tick_size=market_data["tick_size"],
        tick_value=market_data["tick_value"],
        min_volume=market_data["min_volume"],
        max_volume=market_data["max_volume"],
        volume_step=market_data["volume_step"],
    )

    if not risk_result["approved"]:
        return {
            "success": False,
            "status": "REJECTED",
            "stage": "RISK_MANAGEMENT",
            "message": risk_result["message"],
            "risk_assessment": risk_result,
        }

    # 4. Return approved trade opportunity
    return {
        "success": True,
        "status": "APPROVED",
        "symbol": symbol,
        "strategy": strategy_result,
        "risk_assessment": risk_result,
        "message": "Trade opportunity passed strategy and risk checks",
    }


