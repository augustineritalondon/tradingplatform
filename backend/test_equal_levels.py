
from app.services.smc import detect_equal_levels


swings = [
    {
        "index": 2,
        "timestamp": "3",
        "swing_high": 100.0,
        "swing_low": None,
    },
    {
        "index": 5,
        "timestamp": "6",
        "swing_high": 100.3,
        "swing_low": None,
    },
    {
        "index": 8,
        "timestamp": "9",
        "swing_high": None,
        "swing_low": 90.0,
    },
    {
        "index": 11,
        "timestamp": "12",
        "swing_high": None,
        "swing_low": 90.2,
    },
]

results = detect_equal_levels(swings, tolerance=0.5)

print("EQUAL LEVELS RESULTS")
print("--------------------")

for level in results:
    print(level)

assert len(results) == 2

assert results[0]["type"] == "EQUAL_HIGH"
assert results[0]["liquidity"] == "BUY_SIDE"

assert results[1]["type"] == "EQUAL_LOW"
assert results[1]["liquidity"] == "SELL_SIDE"

print("\nEqual levels test passed!")
