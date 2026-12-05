
from app.services.smc import detect_inducement

# Bullish inducement test
bullish_candles = [
    {"timestamp": "1", "open": 105, "high": 108, "low": 103, "close": 106},
    {"timestamp": "2", "open": 106, "high": 107, "low": 104, "close": 105},
    {"timestamp": "3", "open": 105, "high": 106, "low": 99, "close": 102},
    {"timestamp": "4", "open": 102, "high": 110, "low": 101, "close": 109},
]

bullish_swings = [
    {
        "index": 1,
        "swing_high": None,
        "swing_low": 100.0,
    }
]

bullish_events = [
    {
        "type": "BOS",
        "direction": "BULLISH",
        "break_index": 3,
    }
]

bullish_results = detect_inducement(
    bullish_candles,
    bullish_swings,
    bullish_events,
)

assert len(bullish_results) == 1
assert bullish_results[0]["direction"] == "BULLISH"
assert bullish_results[0]["liquidity_level"] == 100.0
assert bullish_results[0]["sweep_index"] == 2
assert bullish_results[0]["break_index"] == 3


# Bearish inducement test
bearish_candles = [
    {"timestamp": "1", "open": 95, "high": 98, "low": 92, "close": 94},
    {"timestamp": "2", "open": 94, "high": 100, "low": 93, "close": 95},
    {"timestamp": "3", "open": 95, "high": 106, "low": 94, "close": 98},
    {"timestamp": "4", "open": 98, "high": 99, "low": 90, "close": 91},
]

bearish_swings = [
    {
        "index": 1,
        "swing_high": 100.0,
        "swing_low": None,
    }
]

bearish_events = [
    {
        "type": "BOS",
        "direction": "BEARISH",
        "break_index": 3,
    }
]

bearish_results = detect_inducement(
    bearish_candles,
    bearish_swings,
    bearish_events,
)

assert len(bearish_results) == 1
assert bearish_results[0]["direction"] == "BEARISH"
assert bearish_results[0]["liquidity_level"] == 100.0
assert bearish_results[0]["sweep_index"] == 2
assert bearish_results[0]["break_index"] == 3


print("INDUCEMENT DETECTION RESULTS")
print("----------------------------")
print("Bullish inducement: PASSED")
print("Bearish inducement: PASSED")
print("\nInducement detection test passed!")
