
from app.services.smc import detect_order_blocks


candles = [
    # Candle 0
    {
        "timestamp": "1",
        "open": 100,
        "high": 102,
        "low": 98,
        "close": 101,
    },

    # Candle 1: bearish candle (bullish order block)
    {
        "timestamp": "2",
        "open": 101,
        "high": 103,
        "low": 97,
        "close": 99,
    },

    # Candle 2
    {
        "timestamp": "3",
        "open": 99,
        "high": 104,
        "low": 98,
        "close": 103,
    },

    # Candle 3: bullish BOS
    {
        "timestamp": "4",
        "open": 103,
        "high": 110,
        "low": 102,
        "close": 108,
    },
]

bos_events = [
    {
        "type": "BOS",
        "direction": "BULLISH",
        "broken_level": 105,
        "swing_index": 0,
        "break_index": 3,
        "timestamp": "4",
    }
]

results = detect_order_blocks(candles, bos_events)

print("ORDER BLOCK RESULTS")
print("-------------------")

for result in results:
    print(result)

assert len(results) == 1

assert results[0]["direction"] == "BULLISH"
assert results[0]["candle_index"] == 1
assert results[0]["zone_high"] == 101
assert results[0]["zone_low"] == 97

print("\nOrder block detection test passed!")


