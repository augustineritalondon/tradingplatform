from app.services.risk_manager import calculate_position_size


# Test 1: Normal volume calculation
result = calculate_position_size(
    risk_amount=100,
    entry_price=3000,
    stop_loss=2990,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
    direction="BUY",
)

print("TEST 1 - Normal calculation:")
print(result)
assert result["success"] is True
assert result["volume"] == 10.0


# Test 2: Maximum volume must respect volume step
result = calculate_position_size(
    risk_amount=100,
    entry_price=3000,
    stop_loss=2990,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=1.005,
    volume_step=0.01,
    direction="BUY",
)

print("\nTEST 2 - Maximum volume precision:")
print(result)
assert result["success"] is True
assert result["volume"] == 1.0
assert result["volume"] <= 1.005


# Test 3: Reject incompatible volume specifications
result = calculate_position_size(
    risk_amount=100,
    entry_price=3000,
    stop_loss=2990,
    tick_size=1,
    tick_value=1,
    min_volume=0.015,
    max_volume=0.019,
    volume_step=0.01,
    direction="BUY",
)

print("\nTEST 3 - Incompatible volume specifications:")
print(result)
assert result["success"] is False


print("\nALL VOLUME PRECISION TESTS PASSED!")

# Test 4: Estimated risk must never exceed risk amount

result = calculate_position_size(
    risk_amount=15,
    entry_price=3000,
    stop_loss=2990,
    tick_size=1,
    tick_value=1,
    min_volume=0.01,
    max_volume=100,
    volume_step=0.01,
    direction="BUY",
)

print("\nTEST 4 - Risk limit protection:")
print(result)

assert result["success"] is True
assert result["estimated_risk"] <= result["risk_amount"]

print("\nRISK LIMIT TEST PASSED!")