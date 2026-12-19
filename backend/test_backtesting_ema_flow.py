from datetime import datetime, timedelta

import pytest

from app.services.backtesting_ema_flow import EMAFlowBacktestingReplay
from app.services.ema_flow_engine import analyze_h4_flow, analyze_entry_context


def make_candle(timestamp, close):
    return {
        "timestamp": timestamp,
        "open": close - 0.2,
        "high": close + 2.0,
        "low": close - 2.0,
        "close": close,
        "tick_volume": 100,
        "spread": 10,
        "real_volume": 0,
    }


@pytest.fixture
def replay_data():
    start = datetime(2025, 1, 1)
    h4 = [
        make_candle(start + timedelta(hours=4 * i), 100 + i * 1.5)
        for i in range(70)
    ]

    entry_start = start
    entry = [
        make_candle(entry_start + timedelta(minutes=5 * i), 100 + i * 0.05)
        for i in range(3361)
    ]

    return h4, entry


def test_replay_h4_flow_matches_live_engine(replay_data):
    h4, entry = replay_data
    replay = EMAFlowBacktestingReplay(
        {"H4": h4, "M5": entry},
        entry_timeframe="M5",
    )

    start_decision = h4[-1]["timestamp"] + timedelta(hours=4)
    replay.advance(start_decision)

    expected = analyze_h4_flow(h4)

    for key, value in expected.items():
        assert replay.flow[key] == pytest.approx(value) if isinstance(
            value, float
        ) else replay.flow[key] == value


def test_replay_entry_context_matches_live_engine(replay_data):
    h4, entry = replay_data
    replay = EMAFlowBacktestingReplay(
        {"H4": h4, "M5": entry},
        entry_timeframe="M5",
    )

    start_decision = h4[-1]["timestamp"] + timedelta(hours=4)
    replay.advance(start_decision)

    decision_time = start_decision + timedelta(minutes=5)
    snapshot = replay.advance(decision_time)

    expected = analyze_entry_context(entry, "M5")

    assert snapshot is not None
    assert snapshot["entry_context"]["status"] == expected["status"]
    for key, value in expected["indicators"].items():
        assert snapshot["entry_context"]["indicators"][key] == pytest.approx(value)


def test_replay_does_not_use_h4_candle_before_it_closes(replay_data):
    h4, entry = replay_data
    replay = EMAFlowBacktestingReplay(
        {"H4": h4, "M5": entry},
        entry_timeframe="M5",
    )

    first_h4_close = h4[0]["timestamp"] + timedelta(hours=4)
    replay.advance(first_h4_close - timedelta(seconds=1))

    assert replay.h4_count == 0
    assert replay.flow["market_direction"] == "UNKNOWN"

    replay.advance(first_h4_close)
    assert replay.h4_count == 1


def test_replay_rejects_m1_and_other_entry_timeframes(replay_data):
    h4, entry = replay_data

    for timeframe in ("M1", "H1", "H4", "M30"):
        with pytest.raises(ValueError):
            EMAFlowBacktestingReplay(
                {"H4": h4, timeframe: entry},
                entry_timeframe=timeframe,
            )


def test_replay_is_analysis_only_and_never_generates_trade_signal(replay_data):
    h4, entry = replay_data
    replay = EMAFlowBacktestingReplay(
        {"H4": h4, "M5": entry},
        entry_timeframe="M5",
    )

    start_decision = h4[-1]["timestamp"] + timedelta(hours=4)
    replay.advance(start_decision)
    snapshot = replay.advance(start_decision + timedelta(minutes=5))

    assert snapshot["mode"] == "ANALYSIS_ONLY"
    assert snapshot["trade_signal"] is None
    assert "trade" not in snapshot
    assert "profit" not in snapshot


def test_m15_entry_context_matches_live_engine(replay_data):
    h4, _ = replay_data
    start = h4[0]["timestamp"]
    m15 = [
        make_candle(start + timedelta(minutes=15 * i), 100 + i * 0.08)
        for i in range(100)
    ]

    replay = EMAFlowBacktestingReplay(
        {"H4": h4, "M15": m15},
        entry_timeframe="M15",
    )

    decision_time = m15[-1]["timestamp"] + timedelta(minutes=15)
    snapshot = replay.advance(decision_time)
    expected = analyze_entry_context(m15, "M15")

    assert snapshot is not None
    assert snapshot["entry_context"]["status"] == expected["status"]
    for key, value in expected["indicators"].items():
        assert snapshot["entry_context"]["indicators"][key] == pytest.approx(value)


def test_h4_flow_does_not_update_before_next_h4_close(replay_data):
    h4, entry = replay_data
    replay = EMAFlowBacktestingReplay(
        {"H4": h4, "M5": entry},
        entry_timeframe="M5",
    )

    first_decision = h4[60]["timestamp"] + timedelta(hours=4)
    replay.advance(first_decision)

    previous_count = replay.h4_count
    previous_flow = dict(replay.flow)

    before_next_close = h4[61]["timestamp"] + timedelta(hours=4) - timedelta(seconds=1)
    replay.advance(before_next_close)

    assert replay.h4_count == previous_count
    assert replay.flow == previous_flow

    next_close = h4[61]["timestamp"] + timedelta(hours=4)
    replay.advance(next_close)

    assert replay.h4_count == previous_count + 1


@pytest.mark.parametrize("max_points", [1, 7])
def test_historical_replay_downsampling_preserves_endpoints(
    replay_data, monkeypatch, max_points
):
    from app.services import backtesting_ema_flow as replay_module

    h4, m5 = replay_data
    start_date = m5[0]["timestamp"].date()
    end_date = m5[-1]["timestamp"].date()

    def fake_loader(data_directory, symbol, timeframe):
        candles = h4 if timeframe == "H4" else m5
        return {"candles": candles}

    monkeypatch.setattr(
        replay_module,
        "load_historical_candles",
        fake_loader,
    )

    result = replay_module.run_ema_flow_historical_replay(
        data_directory="unused",
        symbol="Test Index",
        start_date=start_date,
        end_date=end_date,
        entry_timeframe="M5",
        max_points=max_points,
    )

    assert result["decision_count"] > max_points
    assert result["returned_points"] == max_points
    assert len(result["points"]) <= max_points

    expected_last_timestamp = (
        m5[-1]["timestamp"] + timedelta(minutes=5)
    ).isoformat()

    assert result["points"][-1]["timestamp"] == expected_last_timestamp

    if max_points > 1:
        assert result["points"][0]["timestamp"] == (
            m5[0]["timestamp"] + timedelta(minutes=5)
        ).isoformat()


def test_entry_candle_cannot_see_h4_flow_that_closes_later():
    start = datetime(2025, 1, 1)

    h4 = [make_candle(start, 100)]
    entry = [
        make_candle(start + timedelta(minutes=230), 100),
        make_candle(start + timedelta(minutes=235), 101),
    ]

    replay = EMAFlowBacktestingReplay(
        {"H4": h4, "M5": entry},
        entry_timeframe="M5",
    )

    observed_flow_states = []

    def fake_update_h4(candle):
        replay.flow = {
            "market_direction": "BULLISH",
            "is_consolidating": False,
            "reason": "TEST_H4_CLOSE",
            "last_closed_candle_timestamp": candle["timestamp"],
        }

    def fake_update_entry(candle):
        observed_flow_states.append(replay.flow["market_direction"])
        replay.entry_context = {
            "success": True,
            "status": "READY",
            "timeframe": "M5",
            "last_closed_candle_timestamp": candle["timestamp"],
        }

    replay._update_h4 = fake_update_h4
    replay._update_entry = fake_update_entry

    snapshot = replay.advance(start + timedelta(hours=4))

    assert observed_flow_states == ["UNKNOWN", "BULLISH"]
    assert snapshot is not None
    assert snapshot["flow"]["market_direction"] == "BULLISH"
    assert snapshot["timestamp"] == start + timedelta(hours=4)
    assert replay.decision_count == 2
