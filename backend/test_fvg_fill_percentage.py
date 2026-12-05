
from app.services.smc import track_fvg_mitigation

# One bullish FVG between 105 and 110
bullish_fvg = {
    "type": "FVG",
    "direction": "BULLISH",
    "zone_high": 110.0,
    "zone_low": 105.0,
    "formation_index": 0,
    "filled": False,
}

# Test candles: each test uses a separate candle after formation
test_cases = [
    {
        "name": "20% fill",
        "low": 109.0,
        "expected": 20.0,
    },
    {
        "name": "50% fill",
        "low": 107.5,
        "expected": 50.0,
    },
    {
        "name": "100% fill",
        "low": 104.0,
        "expected": 100.0,
    },
]

print("FVG FILL PERCENTAGE RESULTS")
print("---------------------------")

for test in test_cases:
    candles = [
        {
            "timestamp": "1",
            "open": 112,
            "high": 115,
            "low": 111,
            "close": 113,
        },
        {
            "timestamp": "2",
            "open": 110,
            "high": 111,
            "low": test["low"],
            "close": 108,
        },
    ]

    result = track_fvg_mitigation(
        candles,
        [bullish_fvg],
    )[0]

    print(
        f'{test["name"]}: '
        f'{result["fill_percentage"]}%'
    )

    assert result["fill_percentage"] == test["expected"]

    if test["expected"] == 100.0:
        assert result["filled"] is True
    else:
        assert result["filled"] is False

print("\nFVG fill percentage test passed!")
