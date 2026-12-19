"""EMA Flow crossover, confirmed swing, and exit rules."""

from collections import deque
from datetime import datetime, timedelta
import math
from typing import Any

from app.services.backtesting_clock import TIMEFRAME_MINUTES

MARKET_DIRECTIONS = {"BULLISH", "BEARISH", "NEUTRAL", "UNKNOWN"}
EXIT_MODES = {"SWING", "OPPOSITE_CROSSOVER"}


def _finite(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )


class EMAFlowEntryRules:
    """Consumes one fully closed M5/M15 candle at a time."""

    def __init__(self, entry_timeframe: str = "M5") -> None:
        if entry_timeframe not in ("M5", "M15"):
            raise ValueError("entry_timeframe must be M5 or M15")

        self.entry_timeframe = entry_timeframe
        self.window: deque[dict[str, Any]] = deque(maxlen=5)
        self.previous_ema9 = None
        self.previous_ema20 = None
        self.latest_swing_low = None
        self.latest_swing_high = None
        self.last_timestamp = None

    def _update_swings(self, candle: dict[str, Any]) -> None:
        timestamp = candle.get("timestamp")
        high, low = candle.get("high"), candle.get("low")

        if not isinstance(timestamp, datetime):
            raise ValueError("Candle timestamp must be a datetime")
        if not _finite(high) or not _finite(low) or high < low:
            raise ValueError("Candle high/low values are invalid")
        if self.last_timestamp is not None and timestamp <= self.last_timestamp:
            raise ValueError("Entry candles must be chronological")

        self.window.append({
            "timestamp": timestamp,
            "high": float(high),
            "low": float(low),
        })
        self.last_timestamp = timestamp

        if len(self.window) != 5:
            return

        bars = list(self.window)
        center = bars[2]
        surrounding = bars[:2] + bars[3:]
        confirmation_time = timestamp + timedelta(
            minutes=TIMEFRAME_MINUTES[self.entry_timeframe]
        )

        if all(center["low"] < bar["low"] for bar in surrounding):
            self.latest_swing_low = {
                "price": center["low"],
                "swing_timestamp": center["timestamp"],
                "confirmation_timestamp": confirmation_time,
            }

        if all(center["high"] > bar["high"] for bar in surrounding):
            self.latest_swing_high = {
                "price": center["high"],
                "swing_timestamp": center["timestamp"],
                "confirmation_timestamp": confirmation_time,
            }

    def on_closed_candle(
        self,
        *,
        candle: dict[str, Any],
        ema9: float | None,
        ema20: float | None,
        market_direction: str,
        is_consolidating: bool,
        open_trade: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if market_direction not in MARKET_DIRECTIONS:
            raise ValueError(
                f"Invalid H4 market direction: {market_direction}"
            )
        if not isinstance(is_consolidating, bool):
            raise ValueError("is_consolidating must be a boolean")

        self._update_swings(candle)

        for name, value in (("ema9", ema9), ("ema20", ema20)):
            if value is not None and not _finite(value):
                raise ValueError(f"{name} must be finite or None")

        bullish_cross = bearish_cross = False
        if (
            ema9 is not None and ema20 is not None
            and self.previous_ema9 is not None
            and self.previous_ema20 is not None
        ):
            bullish_cross = (
                self.previous_ema9 <= self.previous_ema20
                and ema9 > ema20
            )
            bearish_cross = (
                self.previous_ema9 >= self.previous_ema20
                and ema9 < ema20
            )

        entry_signal = None
        exit_signal = None
        duration = timedelta(minutes=TIMEFRAME_MINUTES[self.entry_timeframe])
        signal_time = candle["timestamp"] + duration

        if open_trade is not None:
            direction = open_trade.get("direction")
            exit_mode = open_trade.get("exit_mode")
            if direction not in ("BUY", "SELL"):
                raise ValueError("open_trade direction must be BUY or SELL")
            if exit_mode not in EXIT_MODES:
                raise ValueError("open_trade exit_mode must be SWING or OPPOSITE_CROSSOVER")

            # Opposite EMA crossover closes every trade, including
            # trades protected by swing-based SL/TP levels.
            if direction == "BUY" and bearish_cross:
                exit_signal = "OPPOSITE_EMA_CROSSOVER"
            elif direction == "SELL" and bullish_cross:
                exit_signal = "OPPOSITE_EMA_CROSSOVER"

        elif (
            not is_consolidating
            and market_direction == "BULLISH"
            and bullish_cross
        ):
            swing = self.latest_swing_low
            entry_signal = {
                "direction": "BUY",
                "signal_timestamp": signal_time,
                "exit_mode": "SWING" if swing else "OPPOSITE_CROSSOVER",
                "swing_reference": dict(swing) if swing else None,
            }

        elif (
            not is_consolidating
            and market_direction == "BEARISH"
            and bearish_cross
        ):
            swing = self.latest_swing_high
            entry_signal = {
                "direction": "SELL",
                "signal_timestamp": signal_time,
                "exit_mode": "SWING" if swing else "OPPOSITE_CROSSOVER",
                "swing_reference": dict(swing) if swing else None,
            }

        # Update baseline even when H4 flow is misaligned. A stale crossover
        # must never become an entry when H4 flow aligns later.
        if ema9 is not None and ema20 is not None:
            self.previous_ema9 = float(ema9)
            self.previous_ema20 = float(ema20)

        return {
            "entry_signal": entry_signal,
            "exit_signal": exit_signal,
            "bullish_cross": bullish_cross,
            "bearish_cross": bearish_cross,
            "confirmed_swing_low": (
                dict(self.latest_swing_low) if self.latest_swing_low else None
            ),
            "confirmed_swing_high": (
                dict(self.latest_swing_high) if self.latest_swing_high else None
            ),
        }
