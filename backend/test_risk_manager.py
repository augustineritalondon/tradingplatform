from app.services.risk_manager import (
    DEFAULT_RISK_CONFIG,
    validate_risk_config,
)


# Test default configuration
result = validate_risk_config(DEFAULT_RISK_CONFIG)

print("\nDEFAULT RISK CONFIG TEST")
print("------------------------")
print(result)

assert result["valid"] is True


# Test missing configuration fields
incomplete_config = {
    "risk_per_trade": 1.0,
}

result = validate_risk_config(incomplete_config)

print("\nMISSING CONFIGURATION TEST")
print("--------------------------")
print(result)

assert result["valid"] is False
assert "Missing risk configuration field:" in result["message"]


# Test excessive risk per trade
invalid_config = DEFAULT_RISK_CONFIG.copy()
invalid_config["risk_per_trade"] = 2.0

result = validate_risk_config(invalid_config)

print("\nINVALID TRADE RISK TEST")
print("-----------------------")
print(result)

assert result["valid"] is False


# Test excessive daily loss
invalid_config = DEFAULT_RISK_CONFIG.copy()
invalid_config["max_daily_loss"] = 5.0

result = validate_risk_config(invalid_config)

print("\nINVALID DAILY LOSS TEST")
print("-----------------------")
print(result)

assert result["valid"] is False


print("\nAll risk configuration tests passed!")


from app.services.risk_manager import calculate_risk_amount


# Test 1% risk on a $1,000 account
result = calculate_risk_amount(
    balance=1000,
    risk_per_trade=1.0,
)

print("\nRISK AMOUNT TEST")
print("----------------")
print(result)

assert result["success"] is True
assert result["risk_amount"] == 10.0


# Test 0.5% risk on a $2,000 account
result = calculate_risk_amount(
    balance=2000,
    risk_per_trade=0.5,
)

print("\nCUSTOM RISK TEST")
print("----------------")
print(result)

assert result["success"] is True
assert result["risk_amount"] == 10.0


# Test invalid account balance
result = calculate_risk_amount(
    balance=0,
    risk_per_trade=1.0,
)

print("\nINVALID BALANCE TEST")
print("--------------------")
print(result)

assert result["success"] is False


print("\nAll risk amount tests passed!")

from app.services.risk_manager import calculate_stop_loss_take_profit


# Test BUY trade
buy_result = calculate_stop_loss_take_profit(
    entry_price=3000,
    stop_loss=2990,
    direction="BUY",
    risk_reward_ratio=2.0,
)

print("\nBUY SL/TP TEST")
print("--------------")
print(buy_result)

assert buy_result["success"] is True
assert buy_result["take_profit"] == 3020


# Test SELL trade
sell_result = calculate_stop_loss_take_profit(
    entry_price=3000,
    stop_loss=3010,
    direction="SELL",
    risk_reward_ratio=2.0,
)

print("\nSELL SL/TP TEST")
print("---------------")
print(sell_result)

assert sell_result["success"] is True
assert sell_result["take_profit"] == 2980


# Test invalid BUY stop loss
invalid_buy = calculate_stop_loss_take_profit(
    entry_price=3000,
    stop_loss=3010,
    direction="BUY",
)

print("\nINVALID BUY STOP LOSS TEST")
print("--------------------------")
print(invalid_buy)

assert invalid_buy["success"] is False


# Test invalid SELL stop loss
invalid_sell = calculate_stop_loss_take_profit(
    entry_price=3000,
    stop_loss=2990,
    direction="SELL",
)

print("\nINVALID SELL STOP LOSS TEST")
print("---------------------------")
print(invalid_sell)

assert invalid_sell["success"] is False


print("\nAll Stop Loss and Take Profit tests passed!")

from app.services.risk_manager import calculate_position_size


# Test BUY position sizing
buy_position = calculate_position_size(
    risk_amount=10,
    entry_price=3000,
    stop_loss=2990,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
    direction="BUY",
)

print("\nBUY POSITION SIZE TEST")
print("----------------------")
print(buy_position)

assert buy_position["success"] is True
assert buy_position["volume"] == 1.0
assert buy_position["estimated_risk"] == 10.0


# Test SELL position sizing
sell_position = calculate_position_size(
    risk_amount=10,
    entry_price=3000,
    stop_loss=3010,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
    direction="SELL",
)

print("\nSELL POSITION SIZE TEST")
print("-----------------------")
print(sell_position)

assert sell_position["success"] is True
assert sell_position["volume"] == 1.0


# Test invalid tick specifications
invalid_ticks = calculate_position_size(
    risk_amount=10,
    entry_price=3000,
    stop_loss=2990,
    tick_size=0,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
    direction="BUY",
)

print("\nINVALID TICK SPECIFICATIONS TEST")
print("--------------------------------")
print(invalid_ticks)

assert invalid_ticks["success"] is False


# Test minimum volume exceeding risk limit
minimum_volume_test = calculate_position_size(
    risk_amount=0.01,
    entry_price=3000,
    stop_loss=2990,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
    direction="BUY",
)

print("\nMINIMUM VOLUME RISK TEST")
print("------------------------")
print(minimum_volume_test)

assert minimum_volume_test["success"] is False


print("\nAll position sizing tests passed!")


from app.services.risk_manager import validate_daily_limits


# Test normal trading conditions
result = validate_daily_limits(
    daily_loss_percentage=1.0,
    open_trades=1,
    trades_today=2,
    config=DEFAULT_RISK_CONFIG,
)

print("\nNORMAL DAILY LIMITS TEST")
print("------------------------")
print(result)

assert result["allowed"] is True


# Test maximum daily loss reached
result = validate_daily_limits(
    daily_loss_percentage=3.0,
    open_trades=0,
    trades_today=1,
    config=DEFAULT_RISK_CONFIG,
)

print("\nMAXIMUM DAILY LOSS TEST")
print("-----------------------")
print(result)

assert result["allowed"] is False


# Test maximum open trades reached
result = validate_daily_limits(
    daily_loss_percentage=0.5,
    open_trades=2,
    trades_today=2,
    config=DEFAULT_RISK_CONFIG,
)

print("\nMAXIMUM OPEN TRADES TEST")
print("------------------------")
print(result)

assert result["allowed"] is False


# Test maximum daily trade count reached
result = validate_daily_limits(
    daily_loss_percentage=0.5,
    open_trades=0,
    trades_today=5,
    config=DEFAULT_RISK_CONFIG,
)

print("\nMAXIMUM DAILY TRADE COUNT TEST")
print("------------------------------")
print(result)

assert result["allowed"] is False


print("\nAll daily risk limit tests passed!")

from app.services.risk_manager import assess_trade_risk


# Test a complete BUY trade
buy_assessment = assess_trade_risk(
    balance=1000,
    entry_price=3000,
    stop_loss=2990,
    direction="BUY",
    config=DEFAULT_RISK_CONFIG,
    open_trades=0,
    trades_today=1,
    daily_loss_percentage=0.5,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
)

print("\nUNIFIED BUY RISK ASSESSMENT")
print("---------------------------")
print(buy_assessment)

assert buy_assessment["approved"] is True
assert buy_assessment["direction"] == "BUY"
assert buy_assessment["volume"] == 1.0
assert buy_assessment["stop_loss"] == 2990
assert buy_assessment["take_profit"] == 3020


# Test a complete SELL trade
sell_assessment = assess_trade_risk(
    balance=1000,
    entry_price=3000,
    stop_loss=3010,
    direction="SELL",
    config=DEFAULT_RISK_CONFIG,
    open_trades=0,
    trades_today=1,
    daily_loss_percentage=0.5,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
)

print("\nUNIFIED SELL RISK ASSESSMENT")
print("----------------------------")
print(sell_assessment)

assert sell_assessment["approved"] is True
assert sell_assessment["direction"] == "SELL"
assert sell_assessment["volume"] == 1.0
assert sell_assessment["stop_loss"] == 3010
assert sell_assessment["take_profit"] == 2980


# Test rejection when daily loss limit is reached
rejected_assessment = assess_trade_risk(
    balance=1000,
    entry_price=3000,
    stop_loss=2990,
    direction="BUY",
    config=DEFAULT_RISK_CONFIG,
    open_trades=0,
    trades_today=1,
    daily_loss_percentage=3.0,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
)

print("\nDAILY LOSS REJECTION TEST")
print("-------------------------")
print(rejected_assessment)

assert rejected_assessment["approved"] is False
assert rejected_assessment["stage"] == "DAILY_LIMITS"


print("\nAll unified risk assessment tests passed!")