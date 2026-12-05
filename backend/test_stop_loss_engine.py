
from app.services.stop_loss_engine import generate_swing_stop_loss


smc_analysis = {
    "swings": [
        {
            "index": 10,
            "swing_high": 3100.0,
            "swing_low": None,
        },
        {
            "index": 15,
            "swing_high": None,
            "swing_low": 3080.0,
        },
        {
            "index": 20,
            "swing_high": 3120.0,
            "swing_low": None,
        },
        {
            "index": 25,
            "swing_high": None,
            "swing_low": 3090.0,
        },
    ]
}


print("\nBUY STOP-LOSS TEST")
print("------------------")

buy_result = generate_swing_stop_loss(
    smc_analysis=smc_analysis,
    direction="BUY",
    entry_price=3110.0,
    atr=5.0,
    tick_size=0.001,
)

print(buy_result)

assert buy_result["success"] is True
assert buy_result["swing_price"] == 3090.0
assert buy_result["stop_loss"] == 3089.5


print("\nSELL STOP-LOSS TEST")
print("-------------------")

sell_result = generate_swing_stop_loss(
    smc_analysis=smc_analysis,
    direction="SELL",
    entry_price=3070.0,
    atr=5.0,
    tick_size=0.001,
)

print(sell_result)

assert sell_result["success"] is True
assert sell_result["swing_price"] == 3120.0
assert sell_result["stop_loss"] == 3120.5


print("\nMISSING SWING TEST")
print("------------------")

missing_swing = generate_swing_stop_loss(
    smc_analysis={"swings": []},
    direction="BUY",
    entry_price=3110.0,
    atr=5.0,
    tick_size=0.001,
)

print(missing_swing)

assert missing_swing["success"] is False

print("\nALL STOP-LOSS TESTS PASSED")
