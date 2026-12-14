from datetime import datetime
from typing import Any

from app.services.backtesting_clock import MultiTimeframeReplayClock
from app.services.backtesting_indicator_replay import BacktestingIndicatorReplay
from app.services.backtesting_strategy import (
    BacktestingStrategy,
    DEFAULT_STRATEGY_REGISTRY,
    StrategyRegistry,
)


class BacktestingReplay:
    def __init__(
        self,
        timeframe_data: dict[str, list[dict[str, Any]]],
        symbol: str = "Volatility 25 Index",
        strategy: str | BacktestingStrategy = "smc",
        registry: StrategyRegistry | None = None,
    ):
        self.symbol = symbol
        active_registry = registry or DEFAULT_STRATEGY_REGISTRY

        if isinstance(strategy, str):
            self.strategy = active_registry.get(strategy)
        elif isinstance(strategy, BacktestingStrategy):
            active_registry.validate_strategy(strategy)
            self.strategy = strategy
        else:
            raise TypeError(
                "strategy must be a strategy_id string or BacktestingStrategy instance"
            )

        missing_timeframes = [
            tf for tf in self.strategy.required_timeframes
            if tf not in timeframe_data
        ]
        if missing_timeframes:
            raise ValueError(
                f"Missing required market-data timeframes for strategy "
                f"'{self.strategy.strategy_id}': {', '.join(missing_timeframes)}"
            )

        self.clock = MultiTimeframeReplayClock(timeframe_data)
        self.indicators = BacktestingIndicatorReplay(
            timeframes=self.strategy.required_timeframes,
            indicators_by_timeframe=self.strategy.required_indicators,
        )
        try:
            self.strategy_state = self.strategy.create_state()
        except Exception as error:
            raise RuntimeError(
                f"Failed to initialize state for strategy "
                f"'{self.strategy.strategy_id}': {error}"
            ) from error
        self.smc = (
            self.strategy_state
            if self.strategy.exposes_smc_snapshot
            else None
        )
        self.decision_count = 0

    def advance(self, decision_time: datetime):
        clock_result = self.clock.advance(decision_time)
        newly_closed = clock_result["newly_closed"]

        strategy_newly_closed = {
            tf: newly_closed[tf]
            for tf in self.strategy.required_timeframes
            if tf in newly_closed
        }

        strategy_snapshots = self.strategy.update_state(
            self.strategy_state,
            strategy_newly_closed,
        )
        indicator_snapshots = self.indicators.update(strategy_newly_closed)

        self.decision_count += 1

        strategy_result = None
        has_new_decision_candle = bool(
            newly_closed.get(self.strategy.decision_timeframe)
        )

        if has_new_decision_candle and self.strategy.is_ready(
            indicator_snapshots,
            strategy_snapshots,
        ):
            strategy_result = self.strategy.evaluate(
                self.symbol,
                indicator_snapshots,
                strategy_snapshots,
                clock_result["latest_closed"],
            )

        return {
            "decision_time": decision_time,
            "strategy_id": self.strategy.strategy_id,
            "newly_closed": newly_closed,
            "latest_closed": clock_result["latest_closed"],
            "smc": (
                strategy_snapshots
                if self.strategy.exposes_smc_snapshot
                else None
            ),
            "strategy_state": strategy_snapshots,
            "indicators": indicator_snapshots,
            "decision_count": self.decision_count,
            "strategy": strategy_result,
        }
