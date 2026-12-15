from datetime import datetime
from typing import Any

from app.services.backtesting_account import BacktestAccountConfig
from app.services.backtesting_clock import MultiTimeframeReplayClock
from app.services.backtesting_execution import BacktestingExecutionSimulator
from app.services.backtesting_indicator_replay import BacktestingIndicatorReplay
from app.services.backtesting_strategy import (
    BacktestExecutionConfig,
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
        execution_config: BacktestExecutionConfig | None = None,
        account_config: BacktestAccountConfig | None = None,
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

        if execution_config is not None and not isinstance(
            execution_config, BacktestExecutionConfig
        ):
            raise TypeError(
                "execution_config must be a BacktestExecutionConfig instance or None"
            )

        if account_config is not None:
            if not isinstance(account_config, BacktestAccountConfig):
                raise TypeError(
                    "account_config must be a BacktestAccountConfig instance or None"
                )
            if execution_config is None:
                raise ValueError(
                    "execution_config is required when account_config is provided"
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
        self.execution = (
            BacktestingExecutionSimulator(
                execution_config,
                account_config=account_config,
            )
            if execution_config is not None
            else None
        )
        self.decision_count = 0

    def get_performance_summary(self) -> dict[str, Any] | None:
        if self.execution is None or self.execution.account is None:
            return None
        return self.execution.account.get_performance_summary()

    def advance(
        self,
        decision_time: datetime,
        *,
        allow_trading: bool = True,
    ):
        clock_result = self.clock.advance(decision_time)
        newly_closed = clock_result["newly_closed"]

        execution_events = {"opened": [], "closed": [], "rejected": []}
        if allow_trading and self.execution is not None:
            for m1_candle in newly_closed.get("M1", []):
                step_events = self.execution.process_m1_candle(
                    m1_candle,
                    self.strategy,
                )
                execution_events["opened"].extend(step_events["opened"])
                execution_events["closed"].extend(step_events["closed"])
                execution_events["rejected"].extend(step_events["rejected"])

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

        strategy_result = None
        if allow_trading:
            self.decision_count += 1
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
                if (
                    self.execution is not None
                    and isinstance(strategy_result, dict)
                    and strategy_result.get("trade_signal") in ("BUY", "SELL")
                ):
                    (
                        captured_signal,
                        captured_indicators,
                        captured_strategy_snapshot,
                    ) = self.strategy.capture_trade_context(
                        signal=strategy_result,
                        indicator_snapshots=indicator_snapshots,
                        strategy_snapshot=strategy_snapshots,
                    )
                    self.execution.queue_signal(
                        strategy_id=self.strategy.strategy_id,
                        symbol=self.symbol,
                        signal_timestamp=decision_time,
                        signal=captured_signal,
                        indicator_snapshots=captured_indicators,
                        strategy_snapshot=captured_strategy_snapshot,
                        pre_captured=True,
                    )

        execution_payload = None
        account_payload = None
        if self.execution is not None:
            exec_snapshot = self.execution.snapshot()
            account_payload = exec_snapshot.get("account")
            execution_payload = {
                **execution_events,
                **exec_snapshot,
            }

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
            "execution": execution_payload,
            "account": account_payload,
        }
