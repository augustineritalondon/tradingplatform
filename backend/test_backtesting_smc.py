from app.services.backtesting_smc_engine import IncrementalSMC


def test_swing_is_available_only_after_two_confirmation_candles():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 6, "high": high,
         "low": low, "close": 6}
        for i, (high, low) in enumerate([
            (8, 4),
            (9, 5),
            (12, 6),
            (10, 5),
            (9, 4),
        ])
    ]

    for candle in candles[:4]:
        engine.update(candle)

    assert not any(
        swing["index"] == 2
        for swing in engine.snapshot()["swings"]
    )

    engine.update(candles[4])

    confirmed = [
        swing for swing in engine.snapshot()["swings"]
        if swing["index"] == 2
    ]

    assert len(confirmed) == 1
    assert confirmed[0]["confirmation_index"] == 4



def test_bos_cannot_occur_before_swing_confirmation():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 7 if i == 4 else 6,
         "high": high, "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (8, 4, 6),
            (9, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 4, 6),
            (13, 6, 13),
        ])
    ]

    for candle in candles[:5]:
        engine.update(candle)

    assert engine.snapshot()["structure_events"] == []

    engine.update(candles[5])

    events = engine.snapshot()["structure_events"]
    bullish_breaks = [
        event for event in events
        if event["direction"] == "BULLISH"
    ]

    assert len(bullish_breaks) == 1
    assert bullish_breaks[0]["swing_index"] == 2
    assert bullish_breaks[0]["confirmation_index"] == 4
    assert bullish_breaks[0]["break_index"] == 5



def test_bearish_break_after_bullish_structure_is_choch():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 6, "high": high,
         "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (8, 4, 6),
            (9, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 4, 6),
            (13, 6, 13),
            (11, 5, 10),
            (10, 4, 8),
            (9, 3, 7),
            (8, 2, 3),
        ])
    ]

    for candle in candles:
        engine.update(candle)

    events = engine.snapshot()["structure_events"]

    assert len(events) >= 2
    assert events[0]["type"] == "BOS"
    assert events[0]["direction"] == "BULLISH"
    assert events[-1]["type"] == "CHoCH"
    assert events[-1]["direction"] == "BEARISH"
    assert events[-1]["break_index"] > events[-1]["confirmation_index"]



def test_equal_high_pool_is_available_only_after_both_swings_confirm():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 6, "high": high,
         "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (8, 4, 6),
            (9, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 4, 6),
            (10, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 4, 6),
        ])
    ]

    for candle in candles[:8]:
        engine.update(candle)

    assert engine.snapshot()["equal_levels"] == []

    engine.update(candles[8])

    levels = engine.snapshot()["equal_levels"]
    equal_highs = [
        level for level in levels
        if level["type"] == "EQUAL_HIGH"
    ]

    assert len(equal_highs) == 1
    assert equal_highs[0]["swing_indices"] == [2, 6]
    assert equal_highs[0]["formation_index"] == 8



def test_liquidity_sweep_requires_previously_confirmed_equal_high():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 6, "high": high,
         "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (8, 4, 6),
            (9, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 4, 6),
            (10, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 4, 6),
            (13, 7, 11),
        ])
    ]

    for candle in candles[:9]:
        engine.update(candle)

    assert engine.snapshot()["liquidity_sweeps"] == []

    engine.update(candles[9])

    sweeps = engine.snapshot()["liquidity_sweeps"]
    assert len(sweeps) == 1
    assert sweeps[0]["type"] == "BEARISH"
    assert sweeps[0]["level_formation_index"] == 8
    assert sweeps[0]["sweep_index"] == 9



def test_order_block_cannot_be_mitigated_before_formation():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 7 if i == 4 else 6, "high": high,
         "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (8, 4, 6),
            (9, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 4, 6),
            (13, 6, 13),
        ])
    ]

    for candle in candles[:5]:
        engine.update(candle)

    assert engine.snapshot()["order_blocks"] == []

    engine.update(candles[5])

    blocks = engine.snapshot()["order_blocks"]
    assert len(blocks) == 1
    assert blocks[0]["formation_index"] == 5
    assert blocks[0]["mitigated"] is False




def test_order_block_is_invalidated_when_price_gaps_beyond_zone():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 7 if i == 4 else 6,
         "high": high, "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (8, 4, 6),
            (9, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 4, 6),
            (13, 6, 13),
            (3, 1, 2),
        ])
    ]

    for candle in candles[:6]:
        engine.update(candle)

    blocks = engine.snapshot()["order_blocks"]
    assert len(blocks) == 1
    assert blocks[0]["formation_index"] == 5
    assert blocks[0]["invalidated"] is False

    engine.update(candles[6])

    block = engine.snapshot()["order_blocks"][0]
    assert block["invalidated"] is True
    assert block["invalidation_index"] == 6
    assert block["mitigated"] is False


def test_fvg_is_formed_on_third_candle_and_mitigated_afterward():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 6, "high": high,
         "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (10, 5, 7),
            (11, 6, 8),
            (14, 11, 13),
            (12, 10.5, 11),
        ])
    ]

    for candle in candles[:3]:
        engine.update(candle)

    gaps = engine.snapshot()["fair_value_gaps"]
    assert len(gaps) == 1
    assert gaps[0]["direction"] == "BULLISH"
    assert gaps[0]["formation_index"] == 2
    assert gaps[0]["mitigated"] is False

    engine.update(candles[3])

    gaps = engine.snapshot()["fair_value_gaps"]
    assert gaps[0]["mitigated"] is True
    assert gaps[0]["mitigation_index"] == 3



def test_premium_discount_uses_only_confirmed_swings():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 6, "high": high,
         "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (8, 4, 6),
            (9, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 3, 6),
            (10, 4, 7),
            (11, 5, 8),
        ])
    ]

    for candle in candles[:6]:
        engine.update(candle)

    assert engine.snapshot()["premium_discount"] is None

    engine.update(candles[6])

    zone = engine.snapshot()["premium_discount"]
    assert zone["swing_high"] == 12
    assert zone["swing_low"] == 3
    assert zone["equilibrium"] == 7.5



def test_bullish_inducement_requires_sweep_after_swing_confirmation():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        (8, 5, 6),
        (9, 4, 6),
        (10, 3, 7),
        (9, 4, 6),
        (8, 5, 6),
        (8, 2, 4),
        (11, 5, 9),
        (10, 6, 8),
        (9, 7, 8),
        (13, 8, 12),
    ]

    for i, (high, low, close) in enumerate(candles):
        engine.update({
            "timestamp": str(i),
            "open": close,
            "high": high,
            "low": low,
            "close": close,
        })

    inducements = engine.snapshot()["inducements"]

    assert len(inducements) == 1
    assert inducements[0]["direction"] == "BULLISH"
    assert inducements[0]["swing_index"] == 2
    assert inducements[0]["sweep_index"] == 5
    assert inducements[0]["break_index"] == 9


def test_smc_adapter_maps_structure_and_liquidity():
    from app.services.backtesting_smc_adapter import adapt_smc_snapshot

    snapshot = {
        "current_structure": "BULLISH",
        "structure_events": [{
            "type": "BOS",
            "direction": "BULLISH",
            "break_index": 8,
            "swing_index": 4,
            "timestamp": "8",
        }],
        "liquidity_sweeps": [{
            "type": "BULLISH",
            "price": 10.0,
            "sweep_index": 6,
            "timestamp": "6",
        }],
        "inducements": [{
            "type": "INDUCEMENT",
            "direction": "BULLISH",
            "liquidity_level": 10.0,
            "swing_index": 4,
            "sweep_index": 6,
            "break_index": 8,
            "timestamp": "6",
        }],
    }

    candles = [{"timestamp": str(i)} for i in range(9)]
    result = adapt_smc_snapshot(snapshot, candles)

    assert result["success"] is True
    assert result["candles_analyzed"] == 9
    assert result["market_structure"]["current_structure"] == "BULLISH"
    assert result["market_structure"]["events"][0]["type"] == "BOS"
    assert result["liquidity"]["sweeps"][0]["direction"] == "BULLISH"
    assert result["liquidity"]["inducements"][0]["break_index"] == 8


def test_smc_adapter_maps_order_blocks():
    from app.services.backtesting_smc_adapter import adapt_smc_snapshot

    snapshot = {
        "order_blocks": [{
            "direction": "BULLISH",
            "candle_index": 5,
            "formation_index": 8,
            "high": 100.0,
            "low": 95.0,
            "invalidated": False,
            "fully_mitigated": False,
            "mitigated": True,
            "mitigation_index": 10,
            "invalidation_index": None,
            "fill_percentage": 40.0,
            "timestamp": "8",
        }]
    }

    result = adapt_smc_snapshot(snapshot, [{"timestamp": "10"}])
    block = result["order_blocks"][0]

    assert block["direction"] == "BULLISH"
    assert block["bos_index"] == 8
    assert block["zone_high"] == 100.0
    assert block["zone_low"] == 95.0
    assert block["mitigated"] is True
    assert block["fully_mitigated"] is False
    assert block["invalidated"] is False
    assert block["fill_percentage"] == 40.0

def test_smc_adapter_maps_fair_value_gaps():
    from app.services.backtesting_smc_adapter import adapt_smc_snapshot

    snapshot = {
        "current_structure": "BULLISH",
        "swings": [],
        "structure_events": [],
        "equal_levels": [],
        "liquidity_sweeps": [],
        "inducements": [],
        "order_blocks": [],
        "fair_value_gaps": [
            {
                "direction": "BULLISH",
                "high": 105.0,
                "low": 103.0,
                "formation_index": 8,
                "mitigated": True,
                "mitigation_index": 10,
            }
        ],
        "premium_discount": None,
    }

    candles = [
        {"timestamp": i, "open": 100, "high": 101, "low": 99, "close": 100}
        for i in range(11)
    ]
    result = adapt_smc_snapshot(snapshot, candles)
    fvgs = result["fair_value_gaps"]

    assert len(fvgs) == 1
    assert fvgs[0]["direction"] == "BULLISH"
    assert fvgs[0]["zone_high"] == 105.0
    assert fvgs[0]["zone_low"] == 103.0
    assert fvgs[0]["formation_index"] == 8
    assert fvgs[0]["mitigated"] is True
    assert fvgs[0]["filled"] is False

def test_smc_adapter_maps_premium_discount():
    from app.services.backtesting_smc_adapter import adapt_smc_snapshot

    snapshot = {
        "current_structure": "BULLISH",
        "swings": [
            {"type": "HIGH", "index": 7, "price": 114, "confirmation_index": 9},
            {"type": "LOW", "index": 9, "price": 99, "confirmation_index": 11},
        ],
        "structure_events": [],
        "equal_levels": [],
        "liquidity_sweeps": [],
        "inducements": [],
        "order_blocks": [],
        "fair_value_gaps": [],
        "premium_discount": {
            "swing_high": 114,
            "swing_low": 99,
            "equilibrium": 106.5,
        },
    }

    candles = [
        {"timestamp": i, "open": 100, "high": 101, "low": 99, "close": 100}
        for i in range(12)
    ]
    candles[-1]["close"] = 110

    result = adapt_smc_snapshot(snapshot, candles)

    assert result["premium_discount"]["current_zone"] == "PREMIUM"



def test_incremental_order_block_maps_through_adapter():
    from app.services.backtesting_smc_adapter import adapt_smc_snapshot

    engine = IncrementalSMC(left_bars=2, right_bars=2)
    candles = [
        {"timestamp": str(i), "open": 7 if i == 4 else 6,
         "high": high, "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (8, 4, 6),
            (9, 5, 7),
            (12, 6, 8),
            (10, 5, 7),
            (9, 4, 6),
            (13, 6, 13),
        ])
    ]

    for candle in candles:
        engine.update(candle)

    result = adapt_smc_snapshot(engine.snapshot(), candles)
    block = result["order_blocks"][0]

    assert block["direction"] == "BULLISH"
    assert block["bos_index"] == 5
    assert block["zone_high"] == 7
    assert block["zone_low"] == 4
    assert block["invalidated"] is False
    assert block["mitigated"] is False



def test_one_candle_breaks_only_the_most_recent_eligible_swing_high():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    engine.candles = [
        {"timestamp": str(i), "open": 5, "high": 10,
         "low": 0, "close": 5}
        for i in range(5)
    ]
    engine.swings = [
        {"type": "HIGH", "index": 0, "timestamp": "0",
         "price": 8, "confirmation_index": 1},
        {"type": "HIGH", "index": 2, "timestamp": "2",
         "price": 9, "confirmation_index": 3},
    ]

    engine.update({
        "timestamp": "5", "open": 5, "high": 11,
        "low": 1, "close": 10,
    })

    events = engine.snapshot()["structure_events"]

    assert len(events) == 1
    assert events[0]["direction"] == "BULLISH"
    assert events[0]["swing_index"] == 2
    assert events[0]["broken_level"] == 9


def test_one_candle_breaks_only_the_most_recent_eligible_swing_low():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    engine.candles = [
        {"timestamp": str(i), "open": 5, "high": 10,
         "low": 0, "close": 5}
        for i in range(5)
    ]
    engine.swings = [
        {"type": "LOW", "index": 0, "timestamp": "0",
         "price": 2, "confirmation_index": 1},
        {"type": "LOW", "index": 2, "timestamp": "2",
         "price": 1, "confirmation_index": 3},
    ]

    engine.update({
        "timestamp": "5", "open": 5, "high": 9,
        "low": 0, "close": 0.5,
    })

    events = engine.snapshot()["structure_events"]

    assert len(events) == 1
    assert events[0]["direction"] == "BEARISH"
    assert events[0]["swing_index"] == 2
    assert events[0]["broken_level"] == 1


def test_smc_adapter_maps_confirmed_swings_for_stop_loss():
    from app.services.backtesting_smc_adapter import adapt_smc_snapshot

    snapshot = {
        "swings": [
            {
                "type": "HIGH",
                "index": 4,
                "timestamp": "2026-12-10 10:00:00",
                "price": 15.5,
            },
            {
                "type": "LOW",
                "index": 7,
                "timestamp": "2026-12-10 10:15:00",
                "price": 12.5,
            },
        ]
    }

    result = adapt_smc_snapshot(snapshot, [{"close": 14}])

    assert result["swings"] == [
        {
            "index": 4,
            "timestamp": "2026-12-10 10:00:00",
            "swing_high": 15.5,
            "swing_low": None,
        },
        {
            "index": 7,
            "timestamp": "2026-12-10 10:15:00",
            "swing_high": None,
            "swing_low": 12.5,
        },
    ]


def test_bearish_bos_cannot_occur_before_swing_confirmation():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        {"timestamp": str(i), "open": 10 if i == 4 else 11,
         "high": high, "low": low, "close": close}
        for i, (high, low, close) in enumerate([
            (13, 9, 11),
            (12, 8, 10),
            (11, 5, 9),
            (12, 7, 10),
            (13, 8, 11),
            (11, 4, 4),
        ])
    ]

    for candle in candles[:5]:
        engine.update(candle)

    assert engine.snapshot()["structure_events"] == []

    engine.update(candles[5])

    events = engine.snapshot()["structure_events"]
    assert len(events) == 1
    assert events[0]["type"] == "BOS"
    assert events[0]["direction"] == "BEARISH"
    assert events[0]["swing_index"] == 2
    assert events[0]["confirmation_index"] == 4
    assert events[0]["break_index"] == 5


def test_broken_swing_does_not_generate_duplicate_bos_events():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    candles = [
        (8, 4, 6),
        (9, 5, 7),
        (12, 6, 8),
        (10, 5, 7),
        (9, 4, 6),
        (13, 6, 13),
        (14, 11, 14),
    ]

    for i, (high, low, close) in enumerate(candles):
        engine.update({
            "timestamp": str(i),
            "open": 7 if i == 4 else 6,
            "high": high,
            "low": low,
            "close": close,
        })

    events = engine.snapshot()["structure_events"]
    assert len(events) == 1
    assert events[0]["break_index"] == 5


def test_order_block_partial_mitigation_and_full_mitigation():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    # Candle 4 is bearish (open=8, low=4, close=6) -> BULLISH OB [4, 8].
    candles = [
        {"timestamp": "0", "open": 6, "high": 8, "low": 4, "close": 6},
        {"timestamp": "1", "open": 6, "high": 9, "low": 5, "close": 7},
        {"timestamp": "2", "open": 6, "high": 12, "low": 6, "close": 8},
        {"timestamp": "3", "open": 6, "high": 10, "low": 5, "close": 7},
        {"timestamp": "4", "open": 8, "high": 9, "low": 4, "close": 6},
        {"timestamp": "5", "open": 6, "high": 13, "low": 6, "close": 13},
        # Partial mitigation: dips to 6.0 (50% of [4, 8]), closes at 10.
        {"timestamp": "6", "open": 10, "high": 11, "low": 6, "close": 10},
        # Full mitigation: dips to 4.0 (100% of [4, 8]), closes at 9.
        {"timestamp": "7", "open": 9, "high": 10, "low": 4, "close": 9},
    ]

    for candle in candles[:7]:
        engine.update(candle)

    block = engine.snapshot()["order_blocks"][0]
    assert block["mitigated"] is True
    assert block["mitigation_index"] == 6
    assert block["fill_percentage"] == 50.0
    assert block["fully_mitigated"] is False
    assert block["invalidated"] is False

    engine.update(candles[7])

    block = engine.snapshot()["order_blocks"][0]
    assert block["fill_percentage"] == 100.0
    assert block["fully_mitigated"] is True
    assert engine.active_order_block_indices == []


def test_fvg_mitigation_full_fill_and_active_removal():
    engine = IncrementalSMC(left_bars=2, right_bars=2)

    # Bullish FVG between candle 0 high (10) and candle 2 low (12): [10, 12]
    # Bearish FVG between candle 3 low (9) and candle 5 high (7): [7, 9]
    candles = [
        {"timestamp": "0", "open": 6, "high": 10, "low": 5, "close": 9},
        {"timestamp": "1", "open": 9, "high": 12, "low": 8, "close": 11},
        {"timestamp": "2", "open": 12, "high": 15, "low": 12, "close": 14},
        {"timestamp": "3", "open": 14, "high": 15, "low": 9, "close": 10},
        {"timestamp": "4", "open": 10, "high": 12.5, "low": 8, "close": 8.5},
        {"timestamp": "5", "open": 8, "high": 7, "low": 5, "close": 6},
        {"timestamp": "6", "open": 6, "high": 9.5, "low": 5.5, "close": 7},
    ]

    for candle in candles[:4]:
        engine.update(candle)

    bullish_gap = engine.snapshot()["fair_value_gaps"][0]
    assert bullish_gap["direction"] == "BULLISH"
    assert bullish_gap["mitigated"] is True
    assert bullish_gap["mitigation_index"] == 3
    assert bullish_gap["filled"] is True
    assert bullish_gap["fill_index"] == 3
    assert engine.active_fvg_indices == []

    for candle in candles[4:]:
        engine.update(candle)

    gaps = engine.snapshot()["fair_value_gaps"]
    bearish_gap = gaps[1]
    assert bearish_gap["direction"] == "BEARISH"
    assert bearish_gap["mitigated"] is True
    assert bearish_gap["mitigation_index"] == 6
    assert bearish_gap["filled"] is True
    assert bearish_gap["fill_index"] == 6
    assert engine.active_fvg_indices == []

    # Subsequent candle should not mutate already filled gaps.
    engine.update({"timestamp": "7", "open": 7, "high": 20, "low": 1, "close": 10})
    assert engine.snapshot()["fair_value_gaps"][0]["fill_index"] == 3
    assert engine.snapshot()["fair_value_gaps"][1]["fill_index"] == 6


def test_manual_swing_fixture_respects_confirmation_index():
    engine = IncrementalSMC(left_bars=2, right_bars=2)
    engine.candles = [
        {"timestamp": str(i), "open": 5, "high": 10, "low": 0, "close": 5}
        for i in range(5)
    ]
    engine.swings = [
        {"type": "HIGH", "index": 3, "timestamp": "3",
         "price": 8, "confirmation_index": 5},
    ]

    # At index 5, confirmation_index == 5, so it cannot break yet.
    engine.update({"timestamp": "5", "open": 5, "high": 12, "low": 1, "close": 10})
    assert engine.snapshot()["structure_events"] == []

    # At index 6, it is now eligible and should break.
    engine.update({"timestamp": "6", "open": 10, "high": 13, "low": 9, "close": 11})
    events = engine.snapshot()["structure_events"]
    assert len(events) == 1
    assert events[0]["swing_index"] == 3
    assert events[0]["break_index"] == 6


def test_equal_levels_parity_with_bruteforce_including_broken_swings():
    import math

    candles = []
    for i in range(300):
        wave = math.sin(i * 0.45) * 4.0 + (i % 7) * 0.12
        base = 100.0 + wave
        high = base + 1.2 + (i % 3) * 0.15
        low = base - 1.2 - (i % 4) * 0.15
        close = high - 0.05 if math.sin(i * 0.45) >= 0 else low + 0.05
        candles.append({
            "timestamp": str(i),
            "open": base,
            "high": high,
            "low": low,
            "close": close,
        })

    engine = IncrementalSMC(left_bars=2, right_bars=2)
    for candle in candles:
        engine.update(candle)

    # Compute exact brute-force reference from the same confirmed swings.
    swings = engine.swings
    expected_levels = []
    seen_pairs = set()
    for new_swing in swings:
        for prev_swing in swings:
            if prev_swing is new_swing:
                continue
            if prev_swing["type"] != new_swing["type"]:
                continue
            if prev_swing["confirmation_index"] >= new_swing["confirmation_index"]:
                continue
            if abs(prev_swing["price"] - new_swing["price"]) > 0.5:
                continue
            pair = tuple(sorted((prev_swing["index"], new_swing["index"])))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            expected_levels.append({
                "type": "EQUAL_HIGH" if new_swing["type"] == "HIGH" else "EQUAL_LOW",
                "price": (prev_swing["price"] + new_swing["price"]) / 2,
                "swing_indices": list(pair),
                "formation_index": new_swing["confirmation_index"],
            })

    assert len(engine.equal_levels) > 0
    assert any(lvl["type"] == "EQUAL_HIGH" for lvl in engine.equal_levels)
    assert any(lvl["type"] == "EQUAL_LOW" for lvl in engine.equal_levels)
    # Confirm broken (non-active) historical swings were still included.
    assert len(engine.broken_highs) > 0 or len(engine.broken_lows) > 0
    assert engine.equal_levels == expected_levels


def test_equal_levels_boundary_0_5_duplicate_prevention_and_timing():
    engine = IncrementalSMC(left_bars=2, right_bars=2)
    # Two swing highs: index 2 at 100.1, index 7 at 100.6 (diff == 0.5 -> match)
    # Third swing high: index 12 at 101.1001 (diff from 100.6 == 0.5001 -> no match)
    # Two swing lows: index 4 at 95.5, index 9 at 95.0 (diff == 0.5 -> match)
    series = [
        (98.0, 96.0),
        (99.0, 96.2),
        (100.1, 96.5),   # pivot HIGH @ 2 (confirmed @ 4)
        (99.2, 95.8),
        (98.5, 95.5),    # pivot LOW @ 4 (confirmed @ 6)
        (98.8, 96.0),
        (99.4, 96.4),
        (100.6, 96.8),   # pivot HIGH @ 7 (confirmed @ 9) -> EQUAL_HIGH (2, 7)
        (99.5, 96.0),
        (98.9, 95.0),    # pivot LOW @ 9 (confirmed @ 11) -> EQUAL_LOW (4, 9)
        (99.3, 95.8),
        (99.8, 96.2),
        (101.1001, 96.6),  # pivot HIGH @ 12 (confirmed @ 14) -> diff 0.5001, no match
        (100.0, 96.1),
        (99.1, 95.9),
    ]
    candles = [
        {"timestamp": str(i), "open": 97.0, "high": h, "low": l, "close": 97.0}
        for i, (h, l) in enumerate(series)
    ]

    for i, candle in enumerate(candles):
        engine.update(candle)
        if i < 9:
            assert engine.equal_levels == []
        elif i == 9:
            assert len(engine.equal_levels) == 1
            assert engine.equal_levels[0]["type"] == "EQUAL_HIGH"
            assert engine.equal_levels[0]["swing_indices"] == [2, 7]
            assert engine.equal_levels[0]["formation_index"] == 9
        elif i == 11:
            assert len(engine.equal_levels) == 2
            assert engine.equal_levels[1]["type"] == "EQUAL_LOW"
            assert engine.equal_levels[1]["swing_indices"] == [4, 9]
            assert engine.equal_levels[1]["formation_index"] == 11

    assert len(engine.equal_levels) == 2
    assert (2, 7) in engine.equal_level_pairs
    assert (4, 9) in engine.equal_level_pairs

    # Re-updating or manual duplicate pair check preserves duplicate prevention.
    assert len(engine.equal_level_pairs) == 2


def test_liquidity_sweeps_parity_with_bruteforce():
    import math

    candles = []
    for i in range(300):
        wave = math.sin(i * 0.45) * 4.0 + (i % 7) * 0.12
        base = 100.0 + wave
        high = base + 1.4 + (i % 3) * 0.15
        low = base - 1.4 - (i % 4) * 0.15
        close = base + (0.2 if i % 2 == 0 else -0.2)
        candles.append({
            "timestamp": str(i),
            "open": base,
            "high": high,
            "low": low,
            "close": close,
        })

    engine = IncrementalSMC(left_bars=2, right_bars=2)
    for candle in candles:
        engine.update(candle)

    # Brute-force reference over engine.equal_levels and engine.candles.
    expected_sweeps = []
    swept = set()
    for current_index, candle in enumerate(engine.candles):
        candle_high = float(candle["high"])
        candle_low = float(candle["low"])
        candle_close = float(candle["close"])
        for level_index, level in enumerate(engine.equal_levels):
            if level_index in swept:
                continue
            if current_index <= level["formation_index"]:
                continue
            price = level["price"]
            sweep_type = None
            if level["type"] == "EQUAL_HIGH":
                if candle_high > price and candle_close < price:
                    sweep_type = "BEARISH"
            elif level["type"] == "EQUAL_LOW":
                if candle_low < price and candle_close > price:
                    sweep_type = "BULLISH"
            if sweep_type:
                expected_sweeps.append({
                    "type": sweep_type,
                    "price": price,
                    "level_formation_index": level["formation_index"],
                    "sweep_index": current_index,
                    "timestamp": candle["timestamp"],
                })
                swept.add(level_index)

    assert len(engine.liquidity_sweeps) > 0
    assert any(s["type"] == "BEARISH" for s in engine.liquidity_sweeps)
    assert any(s["type"] == "BULLISH" for s in engine.liquidity_sweeps)
    assert engine.liquidity_sweeps == expected_sweeps


def test_liquidity_sweeps_strict_boundaries_multiple_levels_and_no_duplicates():
    engine = IncrementalSMC(left_bars=2, right_bars=2)
    # Seed 4 candles and 3 equal levels (formed on index 2 and index 4).
    engine.candles = [
        {"timestamp": str(i), "open": 97.5, "high": 98.0, "low": 97.0, "close": 97.5}
        for i in range(4)
    ]
    engine.equal_levels = [
        {"type": "EQUAL_HIGH", "price": 100.5, "swing_indices": [0, 2], "formation_index": 2},
        {"type": "EQUAL_LOW", "price": 95.0, "swing_indices": [1, 3], "formation_index": 2},
        {"type": "EQUAL_HIGH", "price": 100.2, "swing_indices": [0, 3], "formation_index": 4},
    ]

    # Index 4: touches 100.5 and 95.0 without strict crossing; level 2 formed at index 4 cannot sweep yet.
    engine.update({"timestamp": "4", "open": 97.5, "high": 100.5, "low": 95.0, "close": 97.5})
    assert engine.liquidity_sweeps == []

    # Index 5: closes equal to level price 100.5 -> strict inequality must NOT sweep.
    engine.update({"timestamp": "5", "open": 97.5, "high": 101.0, "low": 96.0, "close": 100.5})
    assert engine.liquidity_sweeps == []

    engine.update({"timestamp": "6", "open": 97.5, "high": 99.0, "low": 94.5, "close": 95.0})
    assert engine.liquidity_sweeps == []

    # Index 7: sweeps all three levels in one candle (wide range closing at 97.5).
    engine.update({"timestamp": "7", "open": 97.5, "high": 101.0, "low": 94.5, "close": 97.5})
    assert len(engine.liquidity_sweeps) == 3
    # Ordering must match equal_levels index order: 0 (100.5), 1 (95.0), 2 (100.2).
    assert [s["price"] for s in engine.liquidity_sweeps] == [100.5, 95.0, 100.2]
    assert [s["type"] for s in engine.liquidity_sweeps] == ["BEARISH", "BULLISH", "BEARISH"]
    assert all(s["sweep_index"] == 7 for s in engine.liquidity_sweeps)

    # Index 8: another wide candle must NOT generate duplicate sweeps.
    engine.update({"timestamp": "8", "open": 97.5, "high": 102.0, "low": 93.0, "close": 97.5})
    assert len(engine.liquidity_sweeps) == 3
