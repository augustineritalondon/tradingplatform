"""Trade-based historical replay for the EMA Flow strategy."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.services.backtesting_clock import MultiTimeframeReplayClock
from app.services.backtesting_data import TIMEFRAME_MINUTES
from app.services.backtesting_ema_flow import EMAFlowBacktestingReplay
from app.services.backtesting_ema_flow_execution import EMAFlowExecutionSimulator
from app.services.backtesting_ema_flow_rules import EMAFlowEntryRules
from app.services.backtesting_account import BacktestAccountConfig
from app.services.backtesting_strategy import BacktestExecutionConfig


class EMAFlowTradeBacktestingReplay:
    """Compose EMA Flow analysis, entry rules and M1 trade execution."""

    def __init__(
        self,
        *,
        timeframe_data: dict[str, list[dict[str, Any]]],
        entry_timeframe: str = "M5",
        symbol: str = "Volatility 25 Index",
        execution_config: BacktestExecutionConfig,
        account_config: BacktestAccountConfig,
        no_swing_fixed_volume: float | None = None,
        minimum_separation_atr: float = 0.10,
    ) -> None:
        if entry_timeframe not in ("M5", "M15"):
            raise ValueError("entry_timeframe must be M5 or M15")
        if "M1" not in timeframe_data:
            raise ValueError("EMA Flow trade replay requires M1 data")
        if "H4" not in timeframe_data or entry_timeframe not in timeframe_data:
            raise ValueError("EMA Flow trade replay requires H4 and entry data")

        self.symbol = symbol
        self.entry_timeframe = entry_timeframe
        self.timeframe_data = timeframe_data

        self.analysis = EMAFlowBacktestingReplay(
            timeframe_data=timeframe_data,
            entry_timeframe=entry_timeframe,
            symbol=symbol,
            minimum_separation_atr=minimum_separation_atr,
        )
        self.rules = EMAFlowEntryRules(entry_timeframe=entry_timeframe)
        self.execution = EMAFlowExecutionSimulator(
            execution_config,
            account_config,
            no_swing_fixed_volume=no_swing_fixed_volume,
        )
        self.m1_clock = MultiTimeframeReplayClock(
            {"M1": timeframe_data["M1"]}
        )
        self._warmed_up = False

    @property
    def decision_count(self) -> int:
        return self.analysis.decision_count

    def _consume_entry_decision(
        self,
        snapshot: dict[str, Any],
        *,
        allow_trading: bool,
    ) -> dict[str, Any]:
        candle = snapshot.get("entry_candle")
        if candle is None:
            raise RuntimeError(
                "EMA Flow decision snapshot is missing its closed entry candle"
            )

        entry_context = snapshot.get("entry_context") or {}
        indicators = entry_context.get("indicators") or {}

        ema9 = indicators.get("ema9")
        ema20 = indicators.get("ema20")
        market_filter = snapshot.get("flow") or {}
        market_direction = market_filter.get(
            "market_direction", "UNKNOWN"
        )
        is_consolidating = market_filter.get(
            "is_consolidating", True
        )

        open_trade = (
            self.execution.open_trades[0]
            if self.execution.open_trades
            else None
        )

        signals = self.rules.on_closed_candle(
            candle=candle,
            ema9=ema9,
            ema20=ema20,
            market_direction=market_direction,
            is_consolidating=is_consolidating,
            open_trade=open_trade,
        )

        if allow_trading:
            exit_signal = signals.get("exit_signal")
            if exit_signal and open_trade is not None:
                self.execution.queue_exit(
                    signal_timestamp=candle["timestamp"]
                    + timedelta(
                        minutes=TIMEFRAME_MINUTES[self.entry_timeframe]
                    ),
                    trade_id=open_trade["trade_id"],
                )

            entry_signal = signals.get("entry_signal")
            if entry_signal is not None:
                self.execution.queue_entry(
                    symbol=self.symbol,
                    signal=entry_signal,
                    signal_timestamp=entry_signal["signal_timestamp"],
                )

        return signals

    def warm_up(self, start_time: datetime) -> None:
        """Build indicator and swing history without creating trades."""
        if self._warmed_up:
            raise RuntimeError("EMA Flow replay has already been warmed up")
        if not isinstance(start_time, datetime):
            raise ValueError("start_time must be a datetime")

        duration = timedelta(
            minutes=TIMEFRAME_MINUTES[self.entry_timeframe]
        )
        entry_candles = sorted(
            self.timeframe_data[self.entry_timeframe],
            key=lambda candle: candle["timestamp"],
        )

        for candle in entry_candles:
            close_time = candle["timestamp"] + duration
            if close_time >= start_time:
                break

            snapshots = self.analysis.advance_all(close_time)
            for snapshot in snapshots:
                self._consume_entry_decision(
                    snapshot,
                    allow_trading=False,
                )

        # Advance the M1 clock to the start boundary without executing
        # any pre-start candles or changing account equity.
        self.m1_clock.advance(start_time)
        self._warmed_up = True

    def advance(
        self,
        decision_time: datetime,
        allow_trading: bool = True,
    ) -> dict[str, Any]:
        if not self._warmed_up:
            raise RuntimeError(
                "Call warm_up(start_time) before advancing the EMA Flow replay"
            )

        analysis_snapshots = self.analysis.advance_all(decision_time)
        signals = None
        events = {
            "opened": [],
            "closed": [],
            "rejected": [],
        }
        processed_m1 = []

        def process_m1_until(timestamp: datetime) -> dict[str, Any]:
            result = self.m1_clock.advance(timestamp)
            candles = result["newly_closed"].get("M1", [])
            processed_m1.extend(candles)

            if allow_trading:
                for candle in candles:
                    candle_events = self.execution.process_m1_candle(candle)
                    for event_name in events:
                        events[event_name].extend(
                            candle_events.get(event_name, [])
                        )

            return result

        if allow_trading:
            # Interleave M1 execution with each entry-timeframe decision.
            # This prevents later signals from being queued before earlier
            # M1 candles have had a chance to execute prior signals.
            for analysis_snapshot in analysis_snapshots:
                process_m1_until(analysis_snapshot["timestamp"])
                signals = self._consume_entry_decision(
                    analysis_snapshot,
                    allow_trading=True,
                )

            final_m1_result = process_m1_until(decision_time)
        else:
            for analysis_snapshot in analysis_snapshots:
                signals = self._consume_entry_decision(
                    analysis_snapshot,
                    allow_trading=False,
                )

            final_m1_result = self.m1_clock.advance(decision_time)
            processed_m1.extend(
                final_m1_result["newly_closed"].get("M1", [])
            )

        execution_snapshot = self.execution.snapshot()
        execution_payload = {
            **execution_snapshot,
            **events,
        }

        return {
            "decision_time": decision_time,
            "decision_count": self.decision_count,
            "newly_closed": {
                **final_m1_result["newly_closed"],
                "M1": processed_m1,
            },
            "latest_closed": final_m1_result["latest_closed"],
            "analysis": analysis_snapshots[-1] if analysis_snapshots else None,
            "strategy": signals,
            "execution": execution_payload,
            "account": execution_snapshot.get("account"),
        }

    def get_performance_summary(self) -> dict[str, Any]:
        return self.execution.get_performance_summary()
