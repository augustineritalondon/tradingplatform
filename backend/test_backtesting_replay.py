from datetime import datetime, timedelta

import pytest

from app.services.backtesting_replay import BacktestingReplay
from app.services.backtesting_strategy import BacktestingStrategy


def candle(timestamp, price):
    return {
        "timestamp": timestamp,
        "open": price,
        "high": price + 2,
        "low": price - 2,
        "close": price + 1,
    }


def test_replay_coordinates_clock_smc_and_indicators():
    start = datetime(2026, 12, 1, 10, 0)

    data = {
        "M1": [
            candle(start + timedelta(minutes=i), 100 + i)
            for i in range(60)
        ],
        "M5": [
            candle(start + timedelta(minutes=i * 5), 100 + i)
            for i in range(12)
        ],
        "M15": [],
        "H1": [],
        "H4": [],
    }

    replay = BacktestingReplay(data)

    first = replay.advance(start + timedelta(minutes=1))

    assert len(first["newly_closed"]["M1"]) == 1
    assert "M1" not in replay.smc.candles
    assert "M1" not in replay.indicators.candles
    assert len(replay.smc.candles["M5"]) == 0

    second = replay.advance(start + timedelta(minutes=5))

    assert len(replay.smc.candles["M5"]) == 1
    assert len(replay.indicators.candles["M5"]) == 1
    assert second["decision_count"] == 2


def test_replay_exposes_strategy_ready_snapshots():
    start = datetime(2026, 12, 1, 10, 0)

    data = {
        "M1": [
            candle(start + timedelta(minutes=i), 100 + i)
            for i in range(60)
        ],
        "M5": [
            candle(start + timedelta(minutes=i * 5), 100 + i)
            for i in range(12)
        ],
        "M15": [],
        "H1": [],
        "H4": [],
    }

    replay = BacktestingReplay(data)
    result = replay.advance(start + timedelta(minutes=60))

    assert result["decision_count"] == 1
    assert result["smc"]["M5"] is not None
    assert result["indicators"]["M5"] is not None
    assert set(result["indicators"]["M5"]) == {
        "ema20", "ema50", "rsi", "atr"
    }


def test_replay_rejects_invalid_direct_strategy_instance():
    class InvalidDirectStrategy(BacktestingStrategy):
        strategy_id = "bad_direct"
        required_timeframes = ("M5", "M5")
        required_indicators = {"M5": ("ema20",)}
        decision_timeframe = "M5"

        def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
            return {"signal": "NO_TRADE"}

    start = datetime(2026, 12, 1, 10, 0)
    with pytest.raises(ValueError, match="duplicate timeframe"):
        BacktestingReplay({"M5": [candle(start, 100)]}, strategy=InvalidDirectStrategy())


def test_replay_rejects_missing_required_timeframe():
    start = datetime(2026, 12, 1, 10, 0)
    data = {
        "M1": [candle(start, 100)],
        "M5": [candle(start, 100)],
        "M15": [candle(start, 100)],
        "H1": [candle(start, 100)],
    }

    with pytest.raises(ValueError, match="Missing required market-data timeframes.*H4"):
        BacktestingReplay(data, strategy="smc")


def test_replay_accepts_valid_custom_strategy_instance_and_extra_timeframes():
    class CustomM1Strategy(BacktestingStrategy):
        strategy_id = "custom_m1"
        required_timeframes = ("M1",)
        required_indicators = {"M1": ("rsi",)}
        decision_timeframe = "M1"

        def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
            return {"success": True, "rsi": indicator_snapshots["M1"]["rsi"]}

    start = datetime(2026, 12, 1, 10, 0)
    data = {
        "M1": [candle(start + timedelta(minutes=i), 100 + i) for i in range(15)],
        "M5": [candle(start, 100)],
        "H4": [candle(start, 100)],
    }

    replay = BacktestingReplay(data, strategy=CustomM1Strategy())
    result = replay.advance(start + timedelta(minutes=15))

    assert result["strategy_id"] == "custom_m1"
    assert result["strategy"] == {"success": True, "rsi": 100.0}


def test_replay_wraps_strategy_create_state_failure_with_strategy_id():
    class BrokenStateStrategy(BacktestingStrategy):
        strategy_id = "broken_state_strategy"
        required_timeframes = ("M1",)
        required_indicators = {"M1": ("rsi",)}
        decision_timeframe = "M1"

        def create_state(self):
            raise RuntimeError("boom during init")

        def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
            return {"success": True}

    start = datetime(2026, 12, 1, 10, 0)
    with pytest.raises(
        RuntimeError,
        match="Failed to initialize state for strategy 'broken_state_strategy': boom during init",
    ):
        BacktestingReplay({"M1": [candle(start, 100)]}, strategy=BrokenStateStrategy())
