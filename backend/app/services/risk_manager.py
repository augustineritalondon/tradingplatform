from decimal import Decimal
import math

ALLOWED_SIZING_MODES = ("RISK_BASED", "FIXED_LOT")

DEFAULT_RISK_CONFIG = {
    "risk_per_trade": 1.0,       # Percentage of balance risked per trade
    "risk_reward_ratio": 2.0,    # Target 1:2 risk-to-reward
    "max_daily_loss": 3.0,       # Maximum daily loss (%)
    "max_open_trades": 2,
    "max_trades_per_day": 5,
    "sizing_mode": "RISK_BASED",
    "fixed_lot_size": None,
}


def validate_risk_config(config):
    if not isinstance(config, dict):
        return {
            "valid": False,
            "message": "Risk configuration must be a dictionary",
        }

    required_fields = [
        "risk_per_trade",
        "risk_reward_ratio",
        "max_daily_loss",
        "max_open_trades",
        "max_trades_per_day",
    ]

    for field in required_fields:
        if field not in config:
            return {
                "valid": False,
                "message": f"Missing risk configuration field: {field}",
            }

        value = config[field]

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

    if not 0 < config["risk_per_trade"] <= 1:
        return {
            "valid": False,
            "message": "Risk per trade must be greater than 0 and at most 1%",
        }

    if config["risk_reward_ratio"] <= 0:
        return {
            "valid": False,
            "message": "Risk reward ratio must be greater than zero",
        }

    if not 0 < config["max_daily_loss"] <= 3:
        return {
            "valid": False,
            "message": "Maximum daily loss must be greater than 0 and at most 3%",
        }

    if config["max_open_trades"] < 1:
        return {
            "valid": False,
            "message": "Maximum open trades must be at least 1",
        }

    if config["max_trades_per_day"] < 1:
        return {
            "valid": False,
            "message": "Maximum trades per day must be at least 1",
        }

    if not isinstance(config["max_open_trades"], int):
        return {
            "valid": False,
            "message": "Maximum open trades must be an integer",
        }

    if not isinstance(config["max_trades_per_day"], int):
        return {
            "valid": False,
            "message": "Maximum trades per day must be an integer",
        }

    sizing_mode = config.get("sizing_mode", "RISK_BASED")
    if not isinstance(sizing_mode, str) or sizing_mode not in ALLOWED_SIZING_MODES:
        return {
            "valid": False,
            "message": f"sizing_mode must be one of {list(ALLOWED_SIZING_MODES)}",
        }

    fixed_lot_size = config.get("fixed_lot_size")
    if sizing_mode == "FIXED_LOT":
        if (
            isinstance(fixed_lot_size, bool)
            or not isinstance(fixed_lot_size, (int, float))
            or not math.isfinite(fixed_lot_size)
            or fixed_lot_size <= 0
        ):
            return {
                "valid": False,
                "message": "fixed_lot_size must be a finite positive number when sizing_mode is FIXED_LOT",
            }
    elif fixed_lot_size is not None:
        if (
            isinstance(fixed_lot_size, bool)
            or not isinstance(fixed_lot_size, (int, float))
            or not math.isfinite(fixed_lot_size)
            or fixed_lot_size <= 0
        ):
            return {
                "valid": False,
                "message": "fixed_lot_size must be a finite positive number or null",
            }

    return {
        "valid": True,
        "message": "Risk configuration is valid",
    }


def validate_fixed_volume(
    fixed_lot_size,
    min_volume,
    max_volume,
    volume_step,
):
    if (
        isinstance(fixed_lot_size, bool)
        or not isinstance(fixed_lot_size, (int, float))
        or not math.isfinite(fixed_lot_size)
        or fixed_lot_size <= 0
    ):
        return {
            "valid": False,
            "message": "Fixed lot size must be a finite positive number",
        }

    for name, val in (
        ("min_volume", min_volume),
        ("max_volume", max_volume),
        ("volume_step", volume_step),
    ):
        if (
            isinstance(val, bool)
            or not isinstance(val, (int, float))
            or not math.isfinite(val)
            or val <= 0
        ):
            return {
                "valid": False,
                "message": f"Invalid symbol {name}",
            }

    lot_dec = Decimal(str(fixed_lot_size))
    min_dec = Decimal(str(min_volume))
    max_dec = Decimal(str(max_volume))
    step_dec = Decimal(str(volume_step))

    if lot_dec < min_dec:
        return {
            "valid": False,
            "message": f"Fixed lot size {float(lot_dec)} is below symbol minimum volume {float(min_dec)}",
        }

    if lot_dec > max_dec:
        return {
            "valid": False,
            "message": f"Fixed lot size {float(lot_dec)} exceeds symbol maximum volume {float(max_dec)}",
        }

    steps_ratio = lot_dec / step_dec
    nearest_step = steps_ratio.to_integral_value()
    if abs(steps_ratio - nearest_step) > Decimal("1e-8"):
        return {
            "valid": False,
            "message": f"Fixed lot size {float(lot_dec)} is not a valid multiple of volume step {float(step_dec)}",
        }

    return {
        "valid": True,
        "volume": float(lot_dec),
        "message": "Fixed lot size is valid",
    }
    
def calculate_risk_amount(balance, risk_per_trade):
    if balance <= 0:
        return {
            "success": False,
            "message": "Account balance must be greater than zero",
        }

    if not 0 < risk_per_trade <= 1:
        return {
            "success": False,
            "message": "Risk per trade must be greater than 0 and at most 1%",
        }

    risk_amount = balance * (risk_per_trade / 100)

    return {
        "success": True,
        "balance": balance,
        "risk_percentage": risk_per_trade,
        "risk_amount": round(risk_amount, 2),
    }

def calculate_stop_loss_take_profit(
    entry_price,
    stop_loss,
    direction,
    risk_reward_ratio=2.0,
):
    if entry_price <= 0 or stop_loss <= 0:
        return {
            "success": False,
            "message": "Entry price and stop loss must be greater than zero",
        }

    if risk_reward_ratio <= 0:
        return {
            "success": False,
            "message": "Risk reward ratio must be greater than zero",
        }

    if direction not in ["BUY", "SELL"]:
        return {
            "success": False,
            "message": "Direction must be BUY or SELL",
        }

    if direction == "BUY":
        if stop_loss >= entry_price:
            return {
                "success": False,
                "message": "BUY stop loss must be below entry price",
            }

        risk_distance = entry_price - stop_loss
        take_profit = entry_price + (
            risk_distance * risk_reward_ratio
        )

    else:
        if stop_loss <= entry_price:
            return {
                "success": False,
                "message": "SELL stop loss must be above entry price",
            }

        risk_distance = stop_loss - entry_price
        take_profit = entry_price - (
            risk_distance * risk_reward_ratio
        )

    return {
        "success": True,
        "direction": direction,
        "entry_price": entry_price,
        "stop_loss": round(stop_loss, 5),
        "take_profit": round(take_profit, 5),
        "risk_distance": round(risk_distance, 5),
        "risk_reward_ratio": risk_reward_ratio,
    }

def calculate_position_size(
    risk_amount,
    entry_price,
    stop_loss,
    tick_size,
    tick_value,
    min_volume,
    max_volume,
    volume_step,
    direction,
):
    if risk_amount <= 0:
        return {
            "success": False,
            "message": "Risk amount must be greater than zero",
        }

    if tick_size <= 0 or tick_value <= 0:
        return {
            "success": False,
            "message": "Invalid tick specifications",
        }

    if volume_step <= 0 or min_volume <= 0 or max_volume < min_volume:
        return {
            "success": False,
            "message": "Invalid volume specifications",
        }

    if direction not in ["BUY", "SELL"]:
        return {
            "success": False,
            "message": "Direction must be BUY or SELL",
        }

    if direction == "BUY" and stop_loss >= entry_price:
        return {
            "success": False,
            "message": "BUY stop loss must be below entry price",
        }

    if direction == "SELL" and stop_loss <= entry_price:
        return {
            "success": False,
            "message": "SELL stop loss must be above entry price",
        }

    price_distance = abs(entry_price - stop_loss)

    loss_per_lot = (price_distance / tick_size) * tick_value

    raw_volume = risk_amount / loss_per_lot

    # Round volume down so the risk limit is not exceeded.
    volume_steps = math.floor(
        (raw_volume / volume_step) + 1e-9
    )

    volume = round(volume_steps * volume_step, 8)

    if volume < min_volume:
        return {
            "success": False,
            "message": "Minimum trade volume would exceed the risk limit",
            "calculated_volume": volume,
            "minimum_volume": min_volume,
        }

    max_volume_steps = math.floor(
        (max_volume / volume_step) + 1e-9
    )

    max_allowed_volume = round(
        max_volume_steps * volume_step,
        8,
    )

    volume = min(volume, max_allowed_volume)

    if volume < min_volume:
        return {
            "success": False,
            "message": "Maximum volume is incompatible with minimum volume and volume step",
        }

    estimated_risk = loss_per_lot * volume

    return {
        "success": True,
        "volume": volume,
            "estimated_risk": round(estimated_risk, 2),
            "risk_amount": risk_amount,
            "price_distance": price_distance,
        }

    
def validate_daily_limits(
    daily_loss_percentage,
    open_trades,
    trades_today,
    config,
):
    if daily_loss_percentage < 0:
        return {
            "allowed": False,
            "message": "Daily loss percentage cannot be negative",
        }

    if open_trades < 0 or trades_today < 0:
        return {
            "allowed": False,
            "message": "Trade counts cannot be negative",
        }

    if daily_loss_percentage >= config["max_daily_loss"]:
        return {
            "allowed": False,
            "message": "Maximum daily loss limit reached",
        }

    if open_trades >= config["max_open_trades"]:
        return {
            "allowed": False,
            "message": "Maximum open trades reached",
        }

    if trades_today >= config["max_trades_per_day"]:
        return {
            "allowed": False,
            "message": "Maximum daily trade count reached",
        }

    return {
        "allowed": True,
        "message": "Daily risk limits satisfied",
    }

def assess_trade_risk(
    balance,
    entry_price,
    stop_loss,
    direction,
    config,
    open_trades,
    trades_today,
    daily_loss_percentage,
    tick_size,
    tick_value,
    min_volume,
    max_volume,
    volume_step,
):
    # 1. Validate risk configuration
    config_result = validate_risk_config(config)

    if not config_result["valid"]:
        return {
            "approved": False,
            "stage": "CONFIGURATION",
            "message": config_result["message"],
        }

    # 2. Check daily risk limits
    limits_result = validate_daily_limits(
        daily_loss_percentage=daily_loss_percentage,
        open_trades=open_trades,
        trades_today=trades_today,
        config=config,
    )

    if not limits_result["allowed"]:
        return {
            "approved": False,
            "stage": "DAILY_LIMITS",
            "message": limits_result["message"],
        }

    # 3. Calculate monetary risk
    risk_result = calculate_risk_amount(
        balance=balance,
        risk_per_trade=config["risk_per_trade"],
    )

    if not risk_result["success"]:
        return {
            "approved": False,
            "stage": "RISK_AMOUNT",
            "message": risk_result["message"],
        }

    # 4. Calculate Stop Loss and Take Profit
    levels_result = calculate_stop_loss_take_profit(
        entry_price=entry_price,
        stop_loss=stop_loss,
        direction=direction,
        risk_reward_ratio=config["risk_reward_ratio"],
    )

    if not levels_result["success"]:
        return {
            "approved": False,
            "stage": "PRICE_LEVELS",
            "message": levels_result["message"],
        }

    sizing_mode = config.get("sizing_mode", "RISK_BASED")

    if sizing_mode == "FIXED_LOT":
        fixed_check = validate_fixed_volume(
            fixed_lot_size=config.get("fixed_lot_size"),
            min_volume=min_volume,
            max_volume=max_volume,
            volume_step=volume_step,
        )
        if not fixed_check["valid"]:
            return {
                "approved": False,
                "stage": "POSITION_SIZE",
                "message": fixed_check["message"],
            }

        if (
            not isinstance(tick_size, (int, float))
            or not isinstance(tick_value, (int, float))
            or tick_size <= 0
            or tick_value <= 0
        ):
            return {
                "approved": False,
                "stage": "POSITION_SIZE",
                "message": "Tick size and tick value must be greater than zero",
            }

        volume = fixed_check["volume"]
        price_distance = abs(entry_price - stop_loss)
        estimated_risk = round(((price_distance / tick_size) * tick_value) * volume, 2)
        return {
            "approved": True,
            "message": "Trade passed all risk checks",
            "direction": direction,
            "entry_price": entry_price,
            "stop_loss": levels_result["stop_loss"],
            "take_profit": levels_result["take_profit"],
            "sizing_mode": "FIXED_LOT",
            "risk_amount": estimated_risk,
            "volume": volume,
            "estimated_risk": estimated_risk,
            "risk_reward_ratio": config["risk_reward_ratio"],
        }

    # 5. Calculate position size (RISK_BASED)
    position_result = calculate_position_size(
        risk_amount=risk_result["risk_amount"],
        entry_price=entry_price,
        stop_loss=stop_loss,
        tick_size=tick_size,
        tick_value=tick_value,
        min_volume=min_volume,
        max_volume=max_volume,
        volume_step=volume_step,
        direction=direction,
    )

    if not position_result["success"]:
        return {
            "approved": False,
            "stage": "POSITION_SIZE",
            "message": position_result["message"],
        }

    if position_result["estimated_risk"] > risk_result["risk_amount"] + 1e-8:
        return {
            "approved": False,
            "stage": "RISK_VALIDATION",
            "message": "Estimated trade risk exceeds the allowed risk amount",
        }

    # All risk checks passed
    return {
        "approved": True,
        "message": "Trade passed all risk checks",
        "direction": direction,
        "entry_price": entry_price,
        "stop_loss": levels_result["stop_loss"],
        "take_profit": levels_result["take_profit"],
        "sizing_mode": "RISK_BASED",
        "risk_amount": risk_result["risk_amount"],
        "volume": position_result["volume"],
        "estimated_risk": position_result["estimated_risk"],
        "risk_reward_ratio": config["risk_reward_ratio"],
    }