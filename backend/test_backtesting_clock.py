from datetime import datetime

from app.services.backtesting_clock import MultiTimeframeReplayClock


def candle(timestamp):
    return {
        "timestamp": datetime.fromisoformat(timestamp),
        "open": 100,
        "high": 105,
        "low": 95,
        "close": 102,
    }


def test_higher_timeframe_candle_is_unavailable_until_close():
    clock = MultiTimeframeReplayClock({
        "M1": [candle("2026-12-01T10:04:00")],
        "M5": [candle("2026-12-01T10:00:00")],
    })

    before_close = clock.advance(datetime(2026, 12, 1, 10, 4))
    assert before_close["latest_closed"]["M5"] is None

    at_close = clock.advance(datetime(2026, 12, 1, 10, 5))
    assert at_close["latest_closed"]["M5"]["timestamp"] == datetime(2026, 12, 1, 10, 0)


def test_candle_is_processed_only_once():
    clock = MultiTimeframeReplayClock({
        "M5": [candle("2026-12-01T10:00:00")],
    })

    first = clock.advance(datetime(2026, 12, 1, 10, 5))
    second = clock.advance(datetime(2026, 12, 1, 10, 6))

    assert len(first["newly_closed"]["M5"]) == 1
    assert len(second["newly_closed"]["M5"]) == 0


def test_multiple_closed_candles_are_released_in_order():
    clock = MultiTimeframeReplayClock({
        "M5": [
            candle("2026-12-01T10:00:00"),
            candle("2026-12-01T10:05:00"),
        ],
    })

    result = clock.advance(datetime(2026, 12, 1, 10, 10))

    assert len(result["newly_closed"]["M5"]) == 2
    assert result["newly_closed"]["M5"][0]["timestamp"] == datetime(2026, 12, 1, 10, 0)
    assert result["newly_closed"]["M5"][1]["timestamp"] == datetime(2026, 12, 1, 10, 5)


def test_clock_rejects_non_chronological_decision_time():
    import pytest

    clock = MultiTimeframeReplayClock({
        "M1": [candle("2026-12-01T10:00:00")],
    })
    clock.advance(datetime(2026, 12, 1, 10, 5))

    with pytest.raises(ValueError, match="chronological"):
        clock.advance(datetime(2026, 12, 1, 10, 4))


def test_clock_duplicate_decision_time_is_idempotent():
    clock = MultiTimeframeReplayClock({
        "M1": [candle("2026-12-01T10:00:00")],
    })
    first = clock.advance(datetime(2026, 12, 1, 10, 1))
    second = clock.advance(datetime(2026, 12, 1, 10, 1))

    assert len(first["newly_closed"]["M1"]) == 1
    assert second["newly_closed"]["M1"] == []


def test_clock_rejects_duplicate_candle_timestamps():
    import pytest

    with pytest.raises(ValueError, match="Duplicate candle timestamp"):
        MultiTimeframeReplayClock({
            "M1": [
                candle("2026-12-01T10:00:00"),
                candle("2026-12-01T10:00:00"),
            ],
        })


def test_clock_rejects_invalid_timestamp_types_and_mismatched_timezones():
    from datetime import timezone
    import pytest

    with pytest.raises(ValueError, match="must be a datetime"):
        MultiTimeframeReplayClock({
            "M1": [{"timestamp": "2026-12-01T10:00:00"}],
        })

    with pytest.raises(ValueError, match="consistent timezone awareness"):
        MultiTimeframeReplayClock({
            "M1": [candle("2026-12-01T10:00:00")],
            "M5": [{
                **candle("2026-12-01T10:00:00"),
                "timestamp": datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
            }],
        })

    clock = MultiTimeframeReplayClock({
        "M1": [candle("2026-12-01T10:00:00")],
    })

    with pytest.raises(ValueError, match="must be a datetime"):
        clock.advance("2026-12-01T10:01:00")

    with pytest.raises(ValueError, match="timezone awareness must match"):
        clock.advance(datetime(2026, 12, 1, 10, 1, tzinfo=timezone.utc))
