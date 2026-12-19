"""Causal, analysis-only historical replay for EMA Flow."""

from datetime import date, datetime, timedelta
import math
from pathlib import Path
from typing import Any

from app.services.backtesting_clock import MultiTimeframeReplayClock, TIMEFRAME_MINUTES
from app.services.backtesting_data import load_historical_candles



class _EMA:
    def __init__(self, period: int):
        self.period = period
        self.seed: list[float] = []
        self.value: float | None = None
        self.multiplier = 2 / (period + 1)

    def update(self, candle: dict[str, Any]) -> float | None:
        close = float(candle["close"])
        if self.value is None:
            self.seed.append(close)
            if len(self.seed) == self.period:
                self.value = sum(self.seed) / self.period
                self.seed.clear()
        else:
            self.value += (close - self.value) * self.multiplier
        return self.value


class _ATR:
    def __init__(self, period: int = 14):
        self.period = period
        self.previous_close: float | None = None
        self.seed: list[float] = []
        self.value: float | None = None

    def update(self, candle: dict[str, Any]) -> float | None:
        high = float(candle["high"])
        low = float(candle["low"])
        close = float(candle["close"])

        if self.previous_close is None:
            self.previous_close = close
            return None

        true_range = max(
            high - low,
            abs(high - self.previous_close),
            abs(low - self.previous_close),
        )
        self.previous_close = close

        if self.value is None:
            self.seed.append(true_range)
            if len(self.seed) == self.period:
                self.value = sum(self.seed) / self.period
                self.seed.clear()
        else:
            self.value = (
                self.value * (self.period - 1) + true_range
            ) / self.period

        return self.value


class EMAFlowBacktestingReplay:
    """Replay closed H4 flow and closed M5/M15 indicator context only."""

    def __init__(
        self,
        timeframe_data: dict[str, list[dict[str, Any]]],
        entry_timeframe: str = "M5",
        symbol: str = "Volatility 25 Index",
        minimum_separation_atr: float = 0.10,
    ):
        if entry_timeframe not in ("M5", "M15"):
            raise ValueError("entry_timeframe must be M5 or M15")
        if not math.isfinite(minimum_separation_atr) or minimum_separation_atr <= 0:
            raise ValueError("minimum_separation_atr must be positive and finite")
        missing = [tf for tf in ("H4", entry_timeframe) if tf not in timeframe_data]
        if missing:
            raise ValueError(f"Missing required timeframes: {', '.join(missing)}")

        self.symbol = symbol
        self.entry_timeframe = entry_timeframe
        self.minimum_separation_atr = minimum_separation_atr
        self.clock = MultiTimeframeReplayClock({
            "H4": timeframe_data["H4"],
            entry_timeframe: timeframe_data[entry_timeframe],
        })

        self.h4_ema20 = _EMA(20)
        self.h4_ema50 = _EMA(50)
        self.h4_atr14 = _ATR(14)
        self.entry_ema9 = _EMA(9)
        self.entry_ema20 = _EMA(20)
        self.entry_ema50 = _EMA(50)

        self.h4_count = 0
        self.entry_count = 0
        self.flow: dict[str, Any] = {
            "market_direction": "UNKNOWN",
            "is_consolidating": True,
            "reason": "INSUFFICIENT_DATA",
            "candles_used": 0,
        }
        self.entry_context: dict[str, Any] = {
            "success": False,
            "status": "INSUFFICIENT_DATA",
            "timeframe": entry_timeframe,
            "candles_used": 0,
        }
        self.decision_count = 0

    def _update_h4(self, candle: dict[str, Any]) -> None:
        """Classify H4 using EMA20/EMA50 position and ATR separation only."""
        self.h4_count += 1

        ema20 = self.h4_ema20.update(candle)
        ema50 = self.h4_ema50.update(candle)
        atr = self.h4_atr14.update(candle)

        if (
            self.h4_count < 52
            or ema20 is None
            or ema50 is None
            or atr is None
            or not all(math.isfinite(v) for v in (ema20, ema50, atr))
            or atr <= 0
        ):
            self.flow = {
                "market_direction": "UNKNOWN",
                "is_consolidating": True,
                "reason": "INSUFFICIENT_OR_INVALID_DATA",
                "candles_used": self.h4_count,
                "minimum_candles_required": 52,
                "last_closed_candle_timestamp": candle.get("timestamp"),
            }
            return

        separation = abs(ema20 - ema50) / atr

        if ema20 > ema50:
            direction = "BULLISH"
        elif ema20 < ema50:
            direction = "BEARISH"
        else:
            direction = "NEUTRAL"

        is_consolidating = separation < self.minimum_separation_atr

        if is_consolidating:
            reason = "EMA_SEPARATION_COMPRESSED"
        elif direction == "NEUTRAL":
            reason = "EMA_VALUES_EQUAL"
        else:
            reason = "EMA_DIRECTION_CONFIRMED"

        self.flow = {
            "market_direction": direction,
            "is_consolidating": is_consolidating,
            "reason": reason,
            "ema20": ema20,
            "ema50": ema50,
            "atr14": atr,
            "separation_atr": separation,
            "minimum_separation_atr": self.minimum_separation_atr,
            "last_closed_candle_timestamp": candle.get("timestamp"),
            "candles_used": self.h4_count,
        }

    def _update_entry(self, candle: dict[str, Any]) -> None:
        self.entry_count += 1
        ema9 = self.entry_ema9.update(candle)
        ema20 = self.entry_ema20.update(candle)
        ema50 = self.entry_ema50.update(candle)

        if any(value is None for value in (ema9, ema20, ema50)):
            self.entry_context = {
                "success": False,
                "status": "INSUFFICIENT_DATA",
                "timeframe": self.entry_timeframe,
                "candles_used": self.entry_count,
                "minimum_candles_required": 50,
            }
            return

        if not all(math.isfinite(value) for value in (ema9, ema20, ema50)):
            self.entry_context = {
                "success": False,
                "status": "INVALID_INDICATOR_VALUES",
                "timeframe": self.entry_timeframe,
                "candles_used": self.entry_count,
            }
            return

        self.entry_context = {
            "success": True,
            "status": "READY",
            "timeframe": self.entry_timeframe,
            "candles_used": self.entry_count,
            "last_closed_candle_timestamp": candle.get("timestamp"),
            "indicators": {
                "ema9": ema9,
                "ema20": ema20,
                "ema50": ema50,
            },
        }

    def advance_all(self, decision_time: datetime) -> list[dict[str, Any]]:
        """Return one snapshot for every newly closed entry candle.

        H4 and entry-timeframe candles are processed in chronological order.
        When they close at the same instant, H4 is processed first so the
        entry decision uses the H4 candle that has just become available.
        """
        clock_result = self.clock.advance(decision_time)
        newly_closed = clock_result["newly_closed"]

        events = []
        for timeframe in ("H4", self.entry_timeframe):
            duration = timedelta(minutes=TIMEFRAME_MINUTES[timeframe])
            priority = 0 if timeframe == "H4" else 1

            for candle in newly_closed.get(timeframe, []):
                close_time = candle["timestamp"] + duration
                events.append((close_time, priority, timeframe, candle))

        events.sort(key=lambda event: (event[0], event[1]))
        snapshots = []

        for close_time, _, timeframe, candle in events:
            if timeframe == "H4":
                self._update_h4(candle)
                continue

            self._update_entry(candle)
            self.decision_count += 1

            direction = self.flow.get("market_direction")
            consolidating = self.flow.get("is_consolidating", True)

            if consolidating or direction not in ("BULLISH", "BEARISH"):
                allowed = "NO_NEW_ENTRIES"
            elif direction == "BULLISH":
                allowed = "BUY_ONLY"
            else:
                allowed = "SELL_ONLY"

            snapshots.append({
                "timestamp": close_time,
                "symbol": self.symbol,
                "strategy": "EMA_FLOW",
                "mode": "ANALYSIS_ONLY",
                "entry_timeframe": self.entry_timeframe,
                "flow": dict(self.flow),
                "allowed_direction": allowed,
                "entry_context": dict(self.entry_context),
                "decision_count": self.decision_count,
                "trade_signal": None,
                # Preserve the exact candle for consumers processing
                # several decisions in one replay advance.
                "entry_candle": dict(candle),
            })

        return snapshots

    def advance(self, decision_time: datetime) -> dict[str, Any] | None:
        """Backward-compatible API returning the latest decision snapshot."""
        snapshots = self.advance_all(decision_time)
        return snapshots[-1] if snapshots else None


def run_ema_flow_historical_replay(
    *,
    data_directory: str | Path,
    symbol: str,
    start_date: date,
    end_date: date,
    entry_timeframe: str = "M5",
    max_points: int = 2000,
) -> dict[str, Any]:
    """Run an analysis-only replay over historical H4 and M5/M15 data."""
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date")
    if entry_timeframe not in ("M5", "M15"):
        raise ValueError("entry_timeframe must be M5 or M15")
    if isinstance(max_points, bool) or not isinstance(max_points, int) or max_points < 1:
        raise ValueError("max_points must be a positive integer")

    directory = Path(data_directory)
    h4 = load_historical_candles(directory, symbol, "H4")["candles"]
    entry = load_historical_candles(directory, symbol, entry_timeframe)["candles"]

    end_exclusive = datetime.combine(end_date + timedelta(days=1), datetime.min.time())
    start_dt = datetime.combine(start_date, datetime.min.time())
    h4 = [c for c in h4 if c["timestamp"] < end_exclusive]
    entry = [c for c in entry if c["timestamp"] < end_exclusive]
    if not h4 or not entry:
        raise ValueError("No historical candles are available for the requested period")

    replay = EMAFlowBacktestingReplay(
        {"H4": h4, entry_timeframe: entry},
        entry_timeframe=entry_timeframe,
        symbol=symbol,
    )

    # Warm up all candles that were already closed at the requested start.
    replay.advance(start_dt)

    duration = timedelta(minutes=TIMEFRAME_MINUTES[entry_timeframe])
    points = []
    total_decisions = 0
    for candle in entry:
        decision_time = candle["timestamp"] + duration
        if decision_time <= start_dt or decision_time > end_exclusive:
            continue
        point = replay.advance(decision_time)
        if point is not None:
            total_decisions += 1
            points.append(point)

    if len(points) > max_points:
        if max_points == 1:
            points = [points[-1]]
        else:
            indices = [
                round(i * (len(points) - 1) / (max_points - 1))
                for i in range(max_points)
            ]
            points = [points[index] for index in indices]

    return {
        "success": True,
        "strategy": "EMA_FLOW",
        "mode": "ANALYSIS_ONLY",
        "trade_simulation": False,
        "performance_metrics_available": False,
        "symbol": symbol,
        "entry_timeframe": entry_timeframe,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "decision_count": total_decisions,
        "returned_points": len(points),
        "flow_summary": {
            "market_direction": replay.flow.get("market_direction"),
            "is_consolidating": replay.flow.get("is_consolidating", True),
            "separation_atr": replay.flow.get("separation_atr"),
            "minimum_separation_atr": replay.flow.get(
                "minimum_separation_atr"
            ),
            "allowed_direction": (
                "NO_NEW_ENTRIES"
                if replay.flow.get("is_consolidating", True)
                or replay.flow.get("market_direction")
                not in ("BULLISH", "BEARISH")
                else (
                    "BUY_ONLY"
                    if replay.flow.get("market_direction") == "BULLISH"
                    else "SELL_ONLY"
                )
            ),
            "last_closed_h4_timestamp": replay.flow.get(
                "last_closed_candle_timestamp"
            ),
        },
        "points": [
            {
                **point,
                "timestamp": point["timestamp"].isoformat(),
                "flow": {
                    **point["flow"],
                    "last_closed_candle_timestamp": (
                        point["flow"].get("last_closed_candle_timestamp").isoformat()
                        if isinstance(point["flow"].get("last_closed_candle_timestamp"), datetime)
                        else point["flow"].get("last_closed_candle_timestamp")
                    ),
                },
                "entry_context": {
                    **point["entry_context"],
                    "last_closed_candle_timestamp": (
                        point["entry_context"].get("last_closed_candle_timestamp").isoformat()
                        if isinstance(point["entry_context"].get("last_closed_candle_timestamp"), datetime)
                        else point["entry_context"].get("last_closed_candle_timestamp")
                    ),
                },
            }
            for point in points
        ],
    }
