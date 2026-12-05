
from app.services.smc import track_fvg_mitigation

candles = [
    # Bullish FVG forms at index 2
    {"timestamp": "1", "open": 100, "high": 105, "low": 98, "close": 103},
    {"timestamp": "2", "open": 104, "high": 115, "low": 103, "close": 113},
    {"timestamp": "3", "open": 114, "high": 120, "low": 110, "close": 118},

    # Price enters bullish FVG
    {"timestamp": "4", "open": 112, "high": 113, "low": 108, "close": 109},

    # Price fully fills bullish FVG
    {"timestamp": "5", "open": 108, "high": 109, "low": 104, "close": 105},

    # Bearish FVG forms at index 7
    {"timestamp": "6", "open": 108, "high": 112, "low": 107, "close": 109},
    {"timestamp": "7", "open": 108, "high": 111, "low": 106, "close": 107},
    {"timestamp": "8", "open": 105, "high": 106, "low": 100, "close": 102},

    # Price enters bearish FVG
    {"timestamp": "9", "open": 104, "high": 107, "low": 103, "close": 106},

    # Price fully fills bearish FVG
    {"timestamp": "10", "open": 108, "high": 111, "low": 107, "close": 110},
]

fvgs = [
    {
        "type": "FVG",
        "direction": "BULLISH",
        "zone_high": 110.0,
        "zone_low": 105.0,
        "formation_index": 2,
        "filled": False,
    },
    {
        "type": "FVG",
        "direction": "BEARISH",
        "zone_high": 111.0,
        "zone_low": 106.0,
        "formation_index": 7,
        "filled": False,
    },
]

results = track_fvg_mitigation(candles, fvgs)

print("FVG MITIGATION RESULTS")
print("----------------------")

for result in results:
    print(result)

assert len(results) == 2

assert results[0]["mitigated"] is True
assert results[0]["filled"] is True
assert results[0]["mitigation_index"] == 3

assert results[1]["mitigated"] is True
assert results[1]["filled"] is True
assert results[1]["mitigation_index"] == 8

print("\nFVG mitigation test passed!")
