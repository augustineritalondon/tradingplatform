from datetime import datetime, timedelta
import math

from app.services.backtesting_smc_adapter import adapt_smc_snapshot
from app.services.backtesting_smc_engine import IncrementalSMC
from app.services.backtesting_smc_replay import BacktestingSMCReplay


def candle(index):
    price = 100 + index
    return {
        "timestamp": datetime(2026, 12, 1, 10, index),
        "open": price,
        "high": price + 2,
        "low": price - 2,
        "close": price + 1,
    }


def test_replay_processes_new_candles_once():
    replay = BacktestingSMCReplay()

    replay.update({"M1": [candle(0), candle(1)]})
    replay.update({"M1": [candle(2)]})

    assert len(replay.candles["M1"]) == 3
    assert len(replay.engines["M1"].candles) == 3


def test_replay_returns_strategy_compatible_snapshot():
    replay = BacktestingSMCReplay()

    result = replay.update({"M1": [candle(0)]})

    snapshot = result["M1"]

    assert snapshot["success"] is True
    assert snapshot["candles_analyzed"] == 1
    assert snapshot["latest_candle"]["close"] == 101
    assert "market_structure" in snapshot
    assert "liquidity" in snapshot
    assert "order_blocks" in snapshot
    assert "fair_value_gaps" in snapshot
    assert "premium_discount" in snapshot


def test_replay_keeps_timeframes_independent():
    replay = BacktestingSMCReplay()

    replay.update({
        "M1": [candle(0), candle(1)],
        "M5": [candle(0)],
    })

    assert len(replay.engines["M1"].candles) == 2
    assert len(replay.engines["M5"].candles) == 1


def test_snapshot_returns_latest_state_for_all_timeframes():
    replay = BacktestingSMCReplay()
    replay.update({"M1": [candle(0)]})

    snapshots = replay.snapshot()

    assert snapshots["M1"]["candles_analyzed"] == 1
    assert snapshots["M5"] is None


def test_smc_replay_does_not_recalculate_unchanged_timeframes(monkeypatch):
    replay = BacktestingSMCReplay()
    replay.update({"M1": [candle(0)], "M5": [candle(0)]})

    calls = []
    original_snapshot = replay.engines["M5"].snapshot

    def tracked_snapshot():
        calls.append("M5")
        return original_snapshot()

    monkeypatch.setattr(replay.engines["M5"], "snapshot", tracked_snapshot)

    replay.update({"M1": [candle(1)], "M5": []})
    assert calls == []
    assert replay.snapshot()["M5"]["candles_analyzed"] == 1


def _make_fluctuating_candles(count: int, step_minutes: int = 1):
    candles = []
    t0 = datetime(2026, 12, 1, 0, 0)
    for i in range(count):
        wave = math.sin(i * 0.42) * 5.0 + math.cos(i * 0.17) * 2.5
        base = 100.0 + wave
        high = base + 1.6 + (i % 3) * 0.2
        low = base - 1.6 - (i % 4) * 0.2
        close = high - 0.1 if math.sin(i * 0.42) >= 0 else low + 0.1
        candles.append({
            "timestamp": t0 + timedelta(minutes=i * step_minutes),
            "open": base,
            "high": high,
            "low": low,
            "close": close,
        })
    return candles


def test_incremental_adapter_exact_parity_per_timeframe_and_all_five():
    timeframes = ("M1", "M5", "M15", "H1", "H4")
    step_map = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240}

    # 1. Each timeframe independently, step-by-step full snapshot parity.
    for tf in timeframes:
        replay = BacktestingSMCReplay(timeframes=(tf,))
        ref_engine = IncrementalSMC()
        ref_candles = []

        # Start with empty update
        assert replay.update({})[tf] is None
        assert replay.update({tf: []})[tf] is None

        series = _make_fluctuating_candles(120, step_minutes=step_map[tf])
        for c in series:
            inc_snap = replay.update({tf: [c]})[tf]
            ref_engine.update(c)
            ref_candles.append(c)
            expected_snap = adapt_smc_snapshot(ref_engine.snapshot(), ref_candles)
            assert inc_snap == expected_snap

        # Verify mutable OBs, FVGs, sweeps, swings, structure events, and P/D were exercised.
        assert len(inc_snap["swings"]) > 0
        assert len(inc_snap["market_structure"]["events"]) > 0
        assert len(inc_snap["liquidity"]["sweeps"]) > 0
        assert len(inc_snap["order_blocks"]) > 0
        assert len(inc_snap["fair_value_gaps"]) > 0
        assert any(ob["mitigated"] for ob in inc_snap["order_blocks"])
        assert any(ob["invalidated"] for ob in inc_snap["order_blocks"])
        assert any(fvg["mitigated"] for fvg in inc_snap["fair_value_gaps"])
        assert any(fvg["filled"] for fvg in inc_snap["fair_value_gaps"])

        # Repeated update without new records preserves exact state.
        assert replay.update({tf: []})[tf] == expected_snap

    # 2. All 5 timeframes together with partial initialization and staggered updates.
    replay_all = BacktestingSMCReplay(timeframes=timeframes)
    ref_engines = {tf: IncrementalSMC() for tf in timeframes}
    ref_candles_all = {tf: [] for tf in timeframes}
    tf_series = {
        tf: _make_fluctuating_candles(40, step_minutes=step_map[tf])
        for tf in timeframes
    }

    for i in range(40):
        batch = {"M1": [tf_series["M1"][i]]}
        if i % 2 == 0:
            batch["M5"] = [tf_series["M5"][i]]
        if i % 3 == 0:
            batch["M15"] = [tf_series["M15"][i]]
        if i >= 5 and i % 4 == 0:
            batch["H1"] = [tf_series["H1"][i]]
        if i >= 10 and i % 5 == 0:
            batch["H4"] = [tf_series["H4"][i]]

        actual_all = replay_all.update(batch)
        for tf, items in batch.items():
            for c in items:
                ref_engines[tf].update(c)
                ref_candles_all[tf].append(c)

        for tf in timeframes:
            if not ref_candles_all[tf]:
                assert actual_all[tf] is None
            else:
                expected = adapt_smc_snapshot(
                    ref_engines[tf].snapshot(),
                    ref_candles_all[tf],
                )
                assert actual_all[tf] == expected


def test_incremental_premium_discount_and_lightweight_snapshot():
    engine = IncrementalSMC()
    # Empty state -> None
    assert engine.get_premium_discount() is None
    full_empty = engine.snapshot()
    assert full_empty["premium_discount"] is None
    assert "equal_levels" in full_empty

    light_empty = engine.snapshot(include_equal_levels=False)
    assert "equal_levels" not in light_empty
    assert light_empty["premium_discount"] is None

    # Equal confirmation_index tie-breaking must match max() (first element wins).
    engine.swings = [
        {"type": "HIGH", "index": 1, "timestamp": "1", "price": 110.0, "confirmation_index": 5},
        {"type": "HIGH", "index": 2, "timestamp": "2", "price": 120.0, "confirmation_index": 5},
        {"type": "LOW", "index": 3, "timestamp": "3", "price": 100.0, "confirmation_index": 6},
    ]
    pd = engine.get_premium_discount()
    assert pd == {"swing_high": 110.0, "swing_low": 100.0, "equilibrium": 105.0}


def _bruteforce_inducements(candles, swings, structure_events):
    result = []
    detected = set()
    for event in structure_events:
        direction = event["direction"]
        break_index = event["break_index"]
        required_type = "LOW" if direction == "BULLISH" else "HIGH"
        candidates = sorted(
            [
                s for s in swings
                if s["type"] == required_type
                and s["index"] < break_index
                and s["confirmation_index"] < break_index
                and s["index"] >= break_index - 20
            ],
            key=lambda item: item["index"],
            reverse=True,
        )
        for s in candidates:
            key = (direction, s["index"])
            if key in detected:
                continue
            level = float(s["price"])
            for i in range(s["confirmation_index"] + 1, break_index):
                c = candles[i]
                swept = (
                    float(c["low"]) < level and float(c["close"]) > level
                    if direction == "BULLISH"
                    else float(c["high"]) > level and float(c["close"]) < level
                )
                if swept:
                    result.append({
                        "type": "INDUCEMENT",
                        "direction": direction,
                        "liquidity_level": level,
                        "swing_index": s["index"],
                        "sweep_index": i,
                        "break_index": break_index,
                        "timestamp": c["timestamp"],
                    })
                    detected.add(key)
                    break
    return result


def test_inducements_parity_across_warmup_and_all_five_timeframes():
    timeframes = ("M1", "M5", "M15", "H1", "H4")
    step_map = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240}
    replay = BacktestingSMCReplay(timeframes=timeframes)

    # Batch historical warm-up on higher timeframes + incremental M1 updates.
    warmup_batch = {
        tf: _make_fluctuating_candles(120, step_minutes=step_map[tf])
        for tf in ("M5", "M15", "H1", "H4")
    }
    warmup_batch["M1"] = _make_fluctuating_candles(60, step_minutes=1)
    snaps = replay.update(warmup_batch)

    for tf in timeframes:
        eng = replay.engines[tf]
        expected = _bruteforce_inducements(
            eng.candles, eng.swings, eng.structure_events
        )
        assert snaps[tf]["liquidity"]["inducements"] == expected

    # Continue with incremental M1/M5 updates.
    m1_more = _make_fluctuating_candles(120, step_minutes=1)[60:]
    for c in m1_more:
        snaps = replay.update({"M1": [c]})

    eng_m1 = replay.engines["M1"]
    assert snaps["M1"]["liquidity"]["inducements"] == _bruteforce_inducements(
        eng_m1.candles, eng_m1.swings, eng_m1.structure_events
    )


def test_inducements_edge_cases_multiple_swings_boundary_and_later_event():
    engine = IncrementalSMC()
    engine.candles = [
        {"timestamp": str(i), "open": 100.0, "high": 102.0, "low": 98.0, "close": 100.0}
        for i in range(30)
    ]
    # Sweep candles for swing indices 5 (level 99.0), 10 (level 98.5), 15 (level 97.5).
    engine.candles[8] = {"timestamp": "8", "open": 100.0, "high": 101.0, "low": 98.8, "close": 99.5}
    engine.candles[13] = {"timestamp": "13", "open": 100.0, "high": 101.0, "low": 98.0, "close": 99.0}
    engine.candles[18] = {"timestamp": "18", "open": 100.0, "high": 101.0, "low": 97.0, "close": 98.0}

    # 1. Event with no qualifying swings -> []
    engine.structure_events = [
        {"type": "BOS", "direction": "BULLISH", "break_index": 3, "swing_index": 0, "timestamp": "3"}
    ]
    assert engine.snapshot()["inducements"] == []

    # 2. Add swings:
    # - index 4 (== 25 - 21 -> outside 20-bar window for break_index=25)
    # - index 5 (== 25 - 20 -> exact boundary, included)
    # - index 10 (included)
    # - index 15 (confirmation_index=25 == break_index=25 -> excluded at 25, eligible at 28)
    engine.swings = [
        {"type": "LOW", "index": 4, "timestamp": "4", "price": 99.0, "confirmation_index": 6},
        {"type": "LOW", "index": 5, "timestamp": "5", "price": 99.0, "confirmation_index": 7},
        {"type": "LOW", "index": 10, "timestamp": "10", "price": 98.5, "confirmation_index": 12},
        {"type": "LOW", "index": 15, "timestamp": "15", "price": 97.5, "confirmation_index": 25},
    ]
    engine.structure_events.append(
        {"type": "BOS", "direction": "BULLISH", "break_index": 25, "swing_index": 20, "timestamp": "25"}
    )
    snap_25 = engine.snapshot()["inducements"]
    # Multiple qualifying swings (10 and 5) in descending swing_index order; 4 and 15 excluded.
    assert [ind["swing_index"] for ind in snap_25] == [10, 5]
    assert snap_25[0]["sweep_index"] == 13
    assert snap_25[1]["sweep_index"] == 8

    # Repeated snapshot without new events must not duplicate inducements.
    assert engine.snapshot()["inducements"] == snap_25

    # 3. Later event at break_index=28 picks up swing 15 (confirmation_index=25 < 28),
    # while 10 and 5 are not duplicated.
    engine.candles[26] = {"timestamp": "26", "open": 100.0, "high": 101.0, "low": 97.0, "close": 98.0}
    engine.structure_events.append(
        {"type": "BOS", "direction": "BULLISH", "break_index": 28, "swing_index": 24, "timestamp": "28"}
    )
    snap_28 = engine.snapshot()["inducements"]
    assert [ind["swing_index"] for ind in snap_28] == [10, 5, 15]
    assert snap_28[2]["sweep_index"] == 26
    assert snap_28[2]["break_index"] == 28
