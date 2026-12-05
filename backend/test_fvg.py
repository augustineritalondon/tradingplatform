
from app.services.smc import detect_fvg


candles = [
    # Candle 0
    {
        "timestamp": "1",
        "open": 100,
        "high": 105,
        "low": 98,
        "close": 103,
    },

    # Candle 1: bullish displacement
    {
        "timestamp": "2",
        "open": 104,
        "high": 115,
        "low": 103,
        "close": 113,
    },

    # Candle 2: bullish FVG
    {
        "timestamp": "3",
        "open": 114,
        "high": 120,
        "low": 110,
        "close": 118,
    },

    # Candle 3
    {
        "timestamp": "4",
        "open": 118,
        "high": 119,
        "low": 108,
        "close": 110,
    },

    # Candle 4: bearish FVG
    {
        "timestamp": "5",
        "open": 106,
        "high": 107,
        "low": 95,
        "close": 97,
    },
]

results = detect_fvg(candles)

print("FAIR VALUE GAP RESULTS")
print("----------------------")

for result in results:
    print(result)

assert len(results) == 2

assert results[0]["direction"] == "BULLISH"
assert results[0]["zone_high"] == 110
assert results[0]["zone_low"] == 105

assert results[1]["direction"] == "BEARISH"
assert results[1]["zone_high"] == 110
assert results[1]["zone_low"] == 107

print("\nFVG detection test passed!")
