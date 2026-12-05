import app.services.risk_manager as risk_manager


# Temporarily simulate a position-sizing result
# that exceeds the permitted risk.

original_calculate_position_size = (
    risk_manager.calculate_position_size
)

risk_manager.calculate_position_size = lambda **kwargs: {
    "success": True,
    "volume": 1.05,
    "estimated_risk": 10.5,
    "risk_amount": 10.0,
    "price_distance": 10,
}


result = risk_manager.assess_trade_risk(
    balance=1000,
    entry_price=3000,
    stop_loss=2990,
    direction="BUY",
    config=risk_manager.DEFAULT_RISK_CONFIG,
    open_trades=0,
    trades_today=0,
    daily_loss_percentage=0,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
)

# Restore original function
risk_manager.calculate_position_size = (
    original_calculate_position_size
)

print("FINAL RISK VALIDATION TEST")
print("--------------------------")
print(result)

assert result["approved"] is False
assert result["stage"] == "RISK_VALIDATION"
assert result["message"] == (
    "Estimated trade risk exceeds the allowed risk amount"
)

print("\nFINAL RISK VALIDATION TEST PASSED!")