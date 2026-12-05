
from app.services.smc import detect_liquidity_sweeps


candles = [
    {"timestamp": str(i), "high": 98, "low": 96, "close": 97}
    for i in range(14)
]

# Sweep buy-side liquidity after swing index 5.
candles[6] = {
    "timestamp": "6",
    "high": 101,
    "low": 97,
    "close": 99,
}

# Sweep sell-side liquidity after swing index 11.
candles[12] = {
    "timestamp": "12",
    "high": 97,
    "low": 94,
    "close": 96,
}

equal_levels = [
    {
        "type": "EQUAL_HIGH",
        "liquidity": "BUY_SIDE",
        "level": 100.0,
        "swing_indices": [2, 5],
        "timestamps": ["2", "5"],
    },
    {
        "type": "EQUAL_LOW",
        "liquidity": "SELL_SIDE",
        "level": 95.0,
        "swing_indices": [8, 11],
        "timestamps": ["8", "11"],
    },
]

results = detect_liquidity_sweeps(candles, equal_levels)

print("LIQUIDITY SWEEP RESULTS")
print("-----------------------")

for result in results:
    print(result)

assert len(results) == 2
assert results[0]["sweep_index"] == 6
assert results[0]["direction"] == "BEARISH"
assert results[1]["sweep_index"] == 12
assert results[1]["direction"] == "BULLISH"

print("\nLiquidity sweep test passed!")
