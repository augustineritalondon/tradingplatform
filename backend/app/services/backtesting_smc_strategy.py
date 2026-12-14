from typing import Any

from app.services.backtesting_smc_replay import BacktestingSMCReplay
from app.services.backtesting_strategy import BacktestingStrategy
from app.services.strategy_engine import analyze_strategy


class SMCStrategy(BacktestingStrategy):
    """Adapter for the existing multi-timeframe SMC strategy."""

    strategy_id = "smc"
    required_timeframes = ("M1", "M5", "M15", "H1", "H4")
    required_indicators = {
        timeframe: ("ema20", "ema50", "rsi", "atr")
        for timeframe in required_timeframes
    }
    decision_timeframe = "M1"
    exposes_smc_snapshot = True

    def create_state(self) -> BacktestingSMCReplay:
        return BacktestingSMCReplay(timeframes=self.required_timeframes)

    def update_state(
        self,
        state: BacktestingSMCReplay,
        newly_closed: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        return state.update(newly_closed)

    def is_ready(
        self,
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
    ) -> bool:
        if not super().is_ready(indicator_snapshots, strategy_snapshot):
            return False

        if not isinstance(strategy_snapshot, dict):
            return False

        return all(
            strategy_snapshot.get(timeframe) is not None
            for timeframe in self.required_timeframes
        )

    def evaluate(
        self,
        symbol: str,
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
        latest_closed: dict[str, Any],
    ) -> dict[str, Any]:
        indicator_data = {
            timeframe: indicator_snapshots[timeframe]
            for timeframe in self.required_timeframes
        }
        smc_data = {
            timeframe: strategy_snapshot[timeframe]
            for timeframe in self.required_timeframes
        }
        return analyze_strategy(symbol, indicator_data, smc_data)
