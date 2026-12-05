
from app.services.smc_engine import analyze_smc

candles = [
    {"timestamp": str(i + 1), "open": (h + l) / 2, "high": h, "low": l, "close": (h + l) / 2}
    for i, (h, l) in enumerate([
        (105, 100),
        (108, 102),
        (115, 108),
        (110, 105),
        (107, 101),
        (109, 103),
        (112, 107),
        (108, 102),
        (104, 98),
        (107, 101),
        (111, 106),
        (106, 100),
    ])
]

results = analyze_smc(candles)

print("UNIFIED SMC ENGINE RESULTS")
print("--------------------------")

print("Candles analyzed:", results["candles_analyzed"])
print("Current structure:", results["market_structure"]["current_structure"])
print("Swing points:", len(results["swings"]))
print("Equal liquidity levels:", len(results["liquidity"]["equal_levels"]))
print("Liquidity sweeps:", len(results["liquidity"]["sweeps"]))
print("Inducements:", len(results["liquidity"]["inducements"]))
print("Order Blocks:", len(results["order_blocks"]))
print("Fair Value Gaps:", len(results["fair_value_gaps"]))
print("Premium/Discount:", results["premium_discount"]["current_zone"])

# Verify the unified result structure
assert results["success"] is True
assert results["candles_analyzed"] == 12
assert "market_structure" in results
assert "swings" in results
assert "liquidity" in results
assert "order_blocks" in results
assert "fair_value_gaps" in results
assert "premium_discount" in results

print("\nUnified SMC engine test passed!")
