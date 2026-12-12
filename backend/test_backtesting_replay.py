from datetime import datetime, timedelta

from app.services.backtesting_replay import BacktestingReplay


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
    }

    replay = BacktestingReplay(data)

    first = replay.advance(start + timedelta(minutes=1))

    assert len(first["newly_closed"]["M1"]) == 1
    assert len(replay.smc.candles["M1"]) == 1
    assert len(replay.indicators.candles["M1"]) == 1
    assert len(replay.smc.candles["M5"]) == 0

    second = replay.advance(start + timedelta(minutes=5))

    assert len(replay.smc.candles["M1"]) == 5
    assert len(replay.smc.candles["M5"]) == 1
    assert second["decision_count"] == 2


def test_replay_exposes_strategy_ready_snapshots():
    start = datetime(2026, 12, 1, 10, 0)

    data = {
        "M1": [
            candle(start + timedelta(minutes=i), 100 + i)
            for i in range(60)
        ],
    }

    replay = BacktestingReplay(data)
    result = replay.advance(start + timedelta(minutes=60))

    assert result["decision_count"] == 1
    assert result["smc"]["M1"] is not None
    assert result["indicators"]["M1"] is not None
    assert set(result["indicators"]["M1"]) == {
        "ema20", "ema50", "rsi", "atr"
    }
