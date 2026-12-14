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
