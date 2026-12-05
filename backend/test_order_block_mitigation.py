
from app.services.smc import track_order_block_mitigation

bullish_ob = {
    "type": "ORDER_BLOCK",
    "direction": "BULLISH",
    "candle_index": 0,
    "zone_high": 100.0,
    "zone_low": 95.0,
}

bearish_ob = {
    "type": "ORDER_BLOCK",
    "direction": "BEARISH",
    "candle_index": 0,
    "zone_high": 110.0,
    "zone_low": 105.0,
}

# Test 1: Untouched bullish Order Block
untouched_candles = [
    {"open": 102, "high": 105, "low": 101, "close": 103},
    {"open": 104, "high": 108, "low": 102, "close": 106},
]

result = track_order_block_mitigation(
    untouched_candles,
    [bullish_ob],
)[0]

assert result["mitigated"] is False
assert result["fill_percentage"] == 0.0

# Test 2: Partially mitigated bullish Order Block
partial_candles = [
    {"open": 102, "high": 105, "low": 101, "close": 103},
    {"open": 101, "high": 102, "low": 97.5, "close": 99},
]

result = track_order_block_mitigation(
    partial_candles,
    [bullish_ob],
)[0]

assert result["mitigated"] is True
assert result["fully_mitigated"] is False
assert result["fill_percentage"] == 50.0

# Test 3: Invalidated bullish Order Block
invalidated_candles = [
    {"open": 102, "high": 105, "low": 101, "close": 103},
    {"open": 96, "high": 98, "low": 93, "close": 94},
]

result = track_order_block_mitigation(
    invalidated_candles,
    [bullish_ob],
)[0]

assert result["invalidated"] is True
assert result["invalidation_index"] == 1

# Test 4: Fully mitigated bearish Order Block
bearish_candles = [
    {"open": 112, "high": 115, "low": 111, "close": 113},
    {"open": 108, "high": 112, "low": 107, "close": 109},
]

result = track_order_block_mitigation(
    bearish_candles,
    [bearish_ob],
)[0]

assert result["mitigated"] is True
assert result["fully_mitigated"] is True
assert result["fill_percentage"] == 100.0
assert result["invalidated"] is False

print("ORDER BLOCK MITIGATION RESULTS")
print("------------------------------")
print("Untouched bullish OB: PASSED")
print("Partial bullish OB: PASSED")
print("Invalidated bullish OB: PASSED")
print("Fully mitigated bearish OB: PASSED")
print("\nOrder Block mitigation test passed!")
