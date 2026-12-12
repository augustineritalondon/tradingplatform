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
