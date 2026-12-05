
from app.services.smc import detect_swings, detect_bos


candles = [
    {"timestamp": "1", "high": 10, "low": 5, "close": 8},
    {"timestamp": "2", "high": 12, "low": 6, "close": 10},
    {"timestamp": "3", "high": 15, "low": 7, "close": 14},
    {"timestamp": "4", "high": 11, "low": 4, "close": 8},
    {"timestamp": "5", "high": 10, "low": 2, "close": 7},
    {"timestamp": "6", "high": 13, "low": 6, "close": 12},
    {"timestamp": "7", "high": 11, "low": 5, "close": 10},

    # Price closes above the swing high at 15.
    {"timestamp": "8", "high": 17, "low": 9, "close": 16},
]

swings = detect_swings(candles, left_bars=2, right_bars=2)

bos_events = detect_bos(candles, swings)

print("BOS DETECTION RESULTS")
print("---------------------")

for event in bos_events:
    print(event)

assert len(bos_events) == 1
assert bos_events[0]["direction"] == "BULLISH"
assert bos_events[0]["broken_level"] == 15.0
assert bos_events[0]["break_index"] == 7

print("\nBOS detection test passed!")
