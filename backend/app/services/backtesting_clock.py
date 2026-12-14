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
    """Chronological multi-timeframe replay clock without lookahead.

    Assumes each candle's ``timestamp`` represents the candle open time and is
    comparable with ``decision_time`` (same timezone or both naive UTC/server
    time). A candle becomes available only once ``timestamp + duration <=
    decision_time``.
    """

    def __init__(self, timeframe_data: dict[str, list[dict[str, Any]]]):
        self.timeframe_data = {}
        self.cursors = {}
        self.latest_closed = {}
        self.last_decision_time: datetime | None = None
        self._expected_aware: bool | None = None

        for timeframe, candles in timeframe_data.items():
            if timeframe not in TIMEFRAME_MINUTES:
                raise ValueError(f"Unsupported timeframe: {timeframe}")

            seen_timestamps: set[datetime] = set()
            for candle in candles:
                ts = candle.get("timestamp")
                if not isinstance(ts, datetime):
                    raise ValueError(
                        f"Candle timestamp for {timeframe} must be a datetime"
                    )

                is_aware = ts.tzinfo is not None and ts.utcoffset() is not None
                if self._expected_aware is None:
                    self._expected_aware = is_aware
                elif is_aware != self._expected_aware:
                    raise ValueError(
                        "All candle timestamps must use consistent timezone awareness"
                    )

                if ts in seen_timestamps:
                    raise ValueError(
                        f"Duplicate candle timestamp for {timeframe}: {ts.isoformat()}"
                    )
                seen_timestamps.add(ts)

            ordered = sorted(candles, key=lambda candle: candle["timestamp"])
            self.timeframe_data[timeframe] = ordered
            self.cursors[timeframe] = 0
            self.latest_closed[timeframe] = None

    def advance(self, decision_time: datetime) -> dict[str, Any]:
        if not isinstance(decision_time, datetime):
            raise ValueError("decision_time must be a datetime")

        is_aware = (
            decision_time.tzinfo is not None
            and decision_time.utcoffset() is not None
        )
        if self._expected_aware is not None and is_aware != self._expected_aware:
            raise ValueError(
                "decision_time timezone awareness must match candle timestamps"
            )

        if (
            self.last_decision_time is not None
            and decision_time < self.last_decision_time
        ):
            raise ValueError("decision_time must be chronological")

        self.last_decision_time = decision_time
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
