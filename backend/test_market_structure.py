
from app.services.smc import (
    detect_swings,
    detect_market_structure,
)


candles = [
    {"timestamp": "1", "high": 10, "low": 5, "close": 8},
    {"timestamp": "2", "high": 12, "low": 6, "close": 10},
    {"timestamp": "3", "high": 15, "low": 7, "close": 14},
    {"timestamp": "4", "high": 11, "low": 4, "close": 8},
    {"timestamp": "5", "high": 10, "low": 2, "close": 7},
    {"timestamp": "6", "high": 13, "low": 6, "close": 12},
    {"timestamp": "7", "high": 11, "low": 5, "close": 10},

    # Bullish break above 15.
    {"timestamp": "8", "high": 17, "low": 9, "close": 16},

    # Bearish break below the previous swing low at 2.
    {"timestamp": "9", "high": 12, "low": 1, "close": 1},
]

swings = detect_swings(candles, left_bars=2, right_bars=2)

result = detect_market_structure(candles, swings)

print("MARKET STRUCTURE RESULTS")
print("------------------------")

for event in result["events"]:
    print(event)

print("\nCurrent structure:", result["current_structure"])

assert len(result["events"]) == 2
assert result["events"][0]["type"] == "BOS"
assert result["events"][0]["direction"] == "BULLISH"
assert result["events"][1]["type"] == "CHoCH"
assert result["events"][1]["direction"] == "BEARISH"
assert result["current_structure"] == "BEARISH"

print("\nMarket structure test passed!")
