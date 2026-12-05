
from app.services.smc import detect_premium_discount

# Trading range: 100–120
swings = [
    {
        "index": 2,
        "swing_high": 120.0,
        "swing_low": None,
    },
    {
        "index": 4,
        "swing_high": None,
        "swing_low": 100.0,
    },
]

def create_candles(price):
    return [
        {
            "timestamp": "1",
            "open": 110,
            "high": 115,
            "low": 105,
            "close": price,
        }
    ]

# Test 1: Premium
premium_result = detect_premium_discount(
    create_candles(115),
    swings,
)

assert premium_result["current_zone"] == "PREMIUM"
assert premium_result["equilibrium"] == 110.0

# Test 2: Discount
discount_result = detect_premium_discount(
    create_candles(105),
    swings,
)

assert discount_result["current_zone"] == "DISCOUNT"

# Test 3: Equilibrium
equilibrium_result = detect_premium_discount(
    create_candles(110),
    swings,
)

assert equilibrium_result["current_zone"] == "EQUILIBRIUM"

print("PREMIUM AND DISCOUNT RESULTS")
print("----------------------------")
print("Premium zone: PASSED")
print("Discount zone: PASSED")
print("Equilibrium zone: PASSED")
print("\nPremium and Discount test passed!")
