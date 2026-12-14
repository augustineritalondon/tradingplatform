from datetime import datetime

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
