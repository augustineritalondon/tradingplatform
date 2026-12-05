
from app.services.smc import detect_swings


candles = [
    {"timestamp": "1", "high": 10, "low": 5},
    {"timestamp": "2", "high": 12, "low": 6},
    {"timestamp": "3", "high": 15, "low": 7},
    {"timestamp": "4", "high": 11, "low": 4},
    {"timestamp": "5", "high": 10, "low": 2},
    {"timestamp": "6", "high": 13, "low": 6},
    {"timestamp": "7", "high": 11, "low": 5},
]

results = detect_swings(candles, left_bars=2, right_bars=2)

print("SWING DETECTION RESULTS")
print("-----------------------")

for swing in results:
    print(swing)

assert len(results) == 2
assert results[0]["swing_high"] == 15
assert results[1]["swing_low"] == 2

print("\nSwing detection test passed!")
