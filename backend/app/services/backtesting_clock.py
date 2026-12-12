from datetime import datetime, timedelta
from typing import Any


TIMEFRAME_MINUTES = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "H1": 60,
    "H4": 240,
}


class MultiTimeframeReplayClock:
    def __init__(self, timeframe_data: dict[str, list[dict[str, Any]]]):
        self.timeframe_data = {}
        self.cursors = {}
        self.latest_closed = {}

        for timeframe, candles in timeframe_data.items():
            if timeframe not in TIMEFRAME_MINUTES:
                raise ValueError(f"Unsupported timeframe: {timeframe}")

            ordered = sorted(candles, key=lambda candle: candle["timestamp"])
            self.timeframe_data[timeframe] = ordered
            self.cursors[timeframe] = 0
            self.latest_closed[timeframe] = None

    def advance(self, decision_time: datetime) -> dict[str, Any]:
        newly_closed = {}

        for timeframe, candles in self.timeframe_data.items():
            duration = timedelta(minutes=TIMEFRAME_MINUTES[timeframe])
            cursor = self.cursors[timeframe]
            closed_now = []

            while cursor < len(candles):
                candle = candles[cursor]
                candle_close = candle["timestamp"] + duration

                if candle_close > decision_time:
                    break

                closed_now.append(candle)
                self.latest_closed[timeframe] = candle
                cursor += 1

            self.cursors[timeframe] = cursor
            newly_closed[timeframe] = closed_now

        return {
            "decision_time": decision_time,
            "newly_closed": newly_closed,
            "latest_closed": dict(self.latest_closed),
        }
