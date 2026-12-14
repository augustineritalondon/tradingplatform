from datetime import datetime, timedelta

import pytest

from app.services.backtesting_indicator_replay import BacktestingIndicatorReplay


def candle(index):
    price = 100 + index
    return {
        "timestamp": datetime(2026, 12, 1) + timedelta(minutes=index),
        "open": price,
        "high": price + 2,
        "low": price - 2,
        "close": price + 1,
    }


def test_indicator_replay_accumulates_only_new_candles():
    replay = BacktestingIndicatorReplay()

    replay.update({"M1": [candle(0), candle(1)]})
    replay.update({"M1": [candle(2)]})

    assert len(replay.candles["M1"]) == 3


def test_indicator_replay_keeps_timeframes_independent():
    replay = BacktestingIndicatorReplay()

    replay.update({
        "M1": [candle(0), candle(1)],
        "M5": [candle(0)],
    })

    assert len(replay.candles["M1"]) == 2
    assert len(replay.candles["M5"]) == 1


def test_indicator_replay_rejects_unknown_timeframe():
    replay = BacktestingIndicatorReplay()

    with pytest.raises(ValueError):
        replay.update({"M30": [candle(0)]})


def test_indicator_snapshot_has_strategy_compatible_fields():
    replay = BacktestingIndicatorReplay()
    snapshots = replay.update({"M1": [candle(i) for i in range(60)]})

    snapshot = snapshots["M1"]

    assert set(snapshot) == {"ema20", "ema50", "rsi", "atr"}
    assert snapshot["ema20"] is not None
    assert snapshot["ema50"] is not None


def test_incremental_indicators_match_existing_engine():
    from app.services.indicator_engine import calculate_indicator_snapshot

    replay = BacktestingIndicatorReplay()
    candles = []

    for i in range(200):
        price = 100 + i * 0.15 + (i % 7) * 0.3
        candles.append({
            "timestamp": datetime(2026, 1, 1) + timedelta(minutes=i),
            "open": price - 0.1,
            "high": price + 1.0,
            "low": price - 1.0,
            "close": price,
        })

    replay.update({"M1": candles})

    expected = calculate_indicator_snapshot(candles)
    actual = replay.snapshot()["M1"]

    assert actual["ema20"] == pytest.approx(expected["ema"]["ema_20"])
    assert actual["ema50"] == pytest.approx(expected["ema"]["ema_50"])
    assert actual["rsi"] == pytest.approx(expected["rsi"])
    assert actual["atr"] == pytest.approx(expected["atr"])


def test_indicator_replay_insufficient_history_and_warmup():
    replay = BacktestingIndicatorReplay()
    candles = [candle(i) for i in range(50)]

    # 14 candles: nothing ready
    snap_14 = replay.update({"M1": candles[:14]})["M1"]
    assert snap_14 == {"ema20": None, "ema50": None, "rsi": None, "atr": None}

    # 15 candles: RSI and ATR ready, EMAs still None
    snap_15 = replay.update({"M1": [candles[14]]})["M1"]
    assert snap_15["rsi"] is not None
    assert snap_15["atr"] is not None
    assert snap_15["ema20"] is None
    assert snap_15["ema50"] is None

    # 20 candles: EMA20 ready, EMA50 still None
    snap_20 = replay.update({"M1": candles[15:20]})["M1"]
    assert snap_20["ema20"] is not None
    assert snap_20["ema50"] is None

    # 50 candles: all ready
    snap_50 = replay.update({"M1": candles[20:50]})["M1"]
    assert all(value is not None for value in snap_50.values())


def test_indicator_replay_zero_loss_and_zero_gain_rsi_edge_cases():
    from app.services.indicator_engine import calculate_indicator_snapshot

    flat_candles = [
        {
            "timestamp": datetime(2026, 12, 1) + timedelta(minutes=i),
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
        }
        for i in range(20)
    ]
    up_candles = [candle(i) for i in range(20)]

    flat_replay = BacktestingIndicatorReplay()
    flat_snap = flat_replay.update({"M1": flat_candles})["M1"]
    assert flat_snap["rsi"] == calculate_indicator_snapshot(flat_candles)["rsi"] == 50.0

    up_replay = BacktestingIndicatorReplay()
    up_snap = up_replay.update({"M1": up_candles})["M1"]
    assert up_snap["rsi"] == calculate_indicator_snapshot(up_candles)["rsi"] == 100.0


def test_extensible_bollinger_bands_matches_existing_engine():
    from app.services.indicator_engine import calculate_indicator_snapshot

    replay = BacktestingIndicatorReplay(
        timeframes=("M1",),
        indicators_by_timeframe={"M1": ("bollinger_bands",)},
    )
    candles = [candle(i) for i in range(30)]

    # Not ready before 20 candles.
    assert replay.update({"M1": candles[:19]})["M1"]["bollinger_bands"] is None

    actual = replay.update({"M1": candles[19:]})["M1"]["bollinger_bands"]
    expected = calculate_indicator_snapshot(candles)["bollinger_bands"]

    assert actual["upper"] == pytest.approx(expected["upper"])
    assert actual["middle"] == pytest.approx(expected["middle"])
    assert actual["lower"] == pytest.approx(expected["lower"])


def test_custom_indicator_factory_can_be_plugged_in():
    class IncrementalHighLowMid:
        def __init__(self):
            self.value = None

        def update(self, c):
            self.value = (float(c["high"]) + float(c["low"])) / 2
            return self.value

    replay = BacktestingIndicatorReplay(
        timeframes=("M1",),
        indicators_by_timeframe={"M1": ("hl_mid", "rsi")},
        indicator_factories={"hl_mid": IncrementalHighLowMid},
    )
    for i in range(15):
        snap = replay.update({"M1": [candle(i)]})["M1"]

    assert snap["hl_mid"] == 114.0
    assert snap["rsi"] == 100.0


def test_custom_factory_override_does_not_mutate_defaults():
    class ConstantRSI:
        def __init__(self):
            self.value = None

        def update(self, c):
            self.value = 42.0
            return self.value

    custom_replay = BacktestingIndicatorReplay(
        timeframes=("M1",),
        indicators_by_timeframe={"M1": ("rsi", "atr")},
        indicator_factories={"rsi": ConstantRSI},
    )
    default_replay = BacktestingIndicatorReplay(
        timeframes=("M1",),
        indicators_by_timeframe={"M1": ("rsi",)},
    )

    candles = [candle(i) for i in range(15)]
    custom_snap = custom_replay.update({"M1": candles})["M1"]
    default_snap = default_replay.update({"M1": candles})["M1"]

    assert custom_snap["rsi"] == 42.0
    assert custom_snap["atr"] is not None
    assert default_snap["rsi"] == 100.0


@pytest.mark.parametrize("regime", ["flat", "rising", "falling", "fluctuating"])
def test_all_indicators_match_production_engine_across_market_regimes(regime):
    import math
    from app.services.indicator_engine import calculate_indicator_snapshot

    candles = []
    for i in range(80):
        if regime == "flat":
            close = 100.0
            high, low = 100.0, 100.0
        elif regime == "rising":
            close = 100.0 + i * 0.4
            high, low = close + 0.8, close - 0.5
        elif regime == "falling":
            close = 200.0 - i * 0.4
            high, low = close + 0.5, close - 0.8
        else:
            close = 120.0 + math.sin(i * 0.45) * 6.0 + (i % 5) * 0.35
            high = close + 1.2 + (i % 3) * 0.3
            low = close - 1.1 - (i % 4) * 0.25

        candles.append({
            "timestamp": datetime(2026, 12, 1) + timedelta(minutes=i),
            "open": close - 0.1,
            "high": high,
            "low": low,
            "close": close,
        })

    all_names = (
        "ema20", "ema50", "rsi", "atr",
        "bollinger_bands", "macd", "stochastic", "adx",
    )
    replay = BacktestingIndicatorReplay(
        timeframes=("M1",),
        indicators_by_timeframe={"M1": all_names},
    )

    # Update one candle at a time to verify causal incremental execution.
    for item in candles:
        replay.update({"M1": [item]})

    actual = replay.snapshot()["M1"]
    expected = calculate_indicator_snapshot(candles)

    assert actual["ema20"] == pytest.approx(expected["ema"]["ema_20"])
    assert actual["ema50"] == pytest.approx(expected["ema"]["ema_50"])
    assert actual["rsi"] == pytest.approx(expected["rsi"])
    assert actual["atr"] == pytest.approx(expected["atr"])

    for composite_key in ("bollinger_bands", "macd", "stochastic", "adx"):
        for sub_key, expected_val in expected[composite_key].items():
            assert actual[composite_key][sub_key] == pytest.approx(expected_val)


def test_composite_indicators_respect_exact_warmup_boundaries():
    candles = [candle(i) for i in range(40)]
    replay = BacktestingIndicatorReplay(
        timeframes=("M1",),
        indicators_by_timeframe={
            "M1": ("bollinger_bands", "macd", "stochastic", "adx"),
        },
    )

    snapshots = []
    for item in candles:
        snapshots.append(replay.update({"M1": [item]})["M1"])

    # Stochastic: k at 16, d at 18 -> None through index 16 (17 bars), ready at 17 (18 bars).
    assert snapshots[16]["stochastic"] is None
    assert snapshots[17]["stochastic"] is not None

    # Bollinger Bands: period 20 -> None through index 18 (19 bars), ready at 19 (20 bars).
    assert snapshots[18]["bollinger_bands"] is None
    assert snapshots[19]["bollinger_bands"] is not None

    # ADX: 2*14 = 28 bars -> None through index 26 (27 bars), ready at 27 (28 bars).
    assert snapshots[26]["adx"] is None
    assert snapshots[27]["adx"] is not None

    # MACD: slow(26) + signal(9) - 1 = 34 bars -> None through index 32 (33 bars), ready at 33 (34 bars).
    assert snapshots[32]["macd"] is None
    assert snapshots[33]["macd"] is not None


def test_register_indicator_factory_rejects_non_callable():
    from app.services.backtesting_indicator_replay import register_indicator_factory

    with pytest.raises(TypeError, match="must be callable"):
        register_indicator_factory("bad_factory", "not_callable")  # type: ignore[arg-type]


def test_replay_rejects_non_callable_or_invalid_calculator_factory():
    with pytest.raises(TypeError, match="custom_bad.*must be callable"):
        BacktestingIndicatorReplay(
            timeframes=("M1",),
            indicators_by_timeframe={"M1": ("ema20",)},
            indicator_factories={"custom_bad": 123},  # type: ignore[dict-item]
        )

    class MissingUpdate:
        value = None

    with pytest.raises(TypeError, match="bad_calc.*invalid calculator"):
        BacktestingIndicatorReplay(
            timeframes=("M1",),
            indicators_by_timeframe={"M1": ("bad_calc",)},
            indicator_factories={"bad_calc": MissingUpdate},
        )

    class MissingValue:
        def update(self, c):
            return 1.0

    with pytest.raises(TypeError, match="no_value.*invalid calculator"):
        BacktestingIndicatorReplay(
            timeframes=("M1",),
            indicators_by_timeframe={"M1": ("no_value",)},
            indicator_factories={"no_value": MissingValue},
        )


@pytest.mark.parametrize("regime", ["flat", "rising", "falling", "fluctuating"])
def test_intermediate_indicator_parity_across_all_market_regimes(regime):
    import math
    from app.services.indicator_engine import calculate_indicator_snapshot

    candles = []
    for i in range(60):
        if regime == "flat":
            close = 100.0
            high, low = 100.0, 100.0
        elif regime == "rising":
            close = 100.0 + i * 0.4
            high, low = close + 0.8, close - 0.5
        elif regime == "falling":
            close = 200.0 - i * 0.4
            high, low = close + 0.5, close - 0.8
        else:
            close = 120.0 + math.sin(i * 0.45) * 6.0 + (i % 5) * 0.35
            high = close + 1.2 + (i % 3) * 0.3
            low = close - 1.1 - (i % 4) * 0.25

        candles.append({
            "timestamp": datetime(2026, 12, 1) + timedelta(minutes=i),
            "open": close - 0.1,
            "high": high,
            "low": low,
            "close": close,
        })

    all_names = (
        "ema20", "ema50", "rsi", "atr",
        "bollinger_bands", "macd", "stochastic", "adx",
    )
    replay = BacktestingIndicatorReplay(
        timeframes=("M1",),
        indicators_by_timeframe={"M1": all_names},
    )

    for idx in range(len(candles)):
        actual = replay.update({"M1": [candles[idx]]})["M1"]
        expected = calculate_indicator_snapshot(candles[:idx + 1])

        for key, exp_val in (
            ("ema20", expected["ema"]["ema_20"]),
            ("ema50", expected["ema"]["ema_50"]),
            ("rsi", expected["rsi"]),
            ("atr", expected["atr"]),
        ):
            if exp_val is None:
                assert actual[key] is None
            else:
                assert actual[key] == pytest.approx(exp_val)

        for composite_key in ("bollinger_bands", "macd", "stochastic", "adx"):
            exp_dict = expected[composite_key]
            if any(v is None for v in exp_dict.values()):
                assert actual[composite_key] is None
            else:
                assert actual[composite_key] is not None
                for sub_key, exp_sub_val in exp_dict.items():
                    assert actual[composite_key][sub_key] == pytest.approx(exp_sub_val)


def test_unsupported_indicator_raises_clear_error():
    with pytest.raises(ValueError, match="Unsupported indicator"):
        BacktestingIndicatorReplay(
            timeframes=("M1",),
            indicators_by_timeframe={"M1": ("unknown_indicator",)},
        )
