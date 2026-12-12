from datetime import datetime, timedelta

from app.services.backtesting_clock import MultiTimeframeReplayClock
from app.services.backtesting_smc_replay import BacktestingSMCReplay


def candle(timestamp, price):
    return {
        "timestamp": timestamp,
        "open": price,
        "high": price + 2,
        "low": price - 2,
        "close": price + 1,
    }


def test_clock_and_smc_replay_process_only_closed_candles():
    start = datetime(2026, 12, 1, 10, 0)
    data = {
        "M1": [
            candle(start, 100),
            candle(start + timedelta(minutes=1), 101),
        ],
        "M5": [candle(start, 100)],
    }

    clock = MultiTimeframeReplayClock(data)
    smc = BacktestingSMCReplay()

    for minute, expected_m1, expected_m5 in [
        (1, 1, 0),
        (2, 2, 0),
        (5, 2, 1),
    ]:
        result = clock.advance(start + timedelta(minutes=minute))
        smc.update(result["newly_closed"])

        assert len(smc.candles["M1"]) == expected_m1
        assert len(smc.candles["M5"]) == expected_m5
