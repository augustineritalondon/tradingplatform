from datetime import datetime
from typing import Any

from app.services.backtesting_clock import MultiTimeframeReplayClock
from app.services.backtesting_smc_replay import BacktestingSMCReplay
from app.services.backtesting_indicator_replay import BacktestingIndicatorReplay
from app.services.strategy_engine import analyze_strategy


class BacktestingReplay:
    def __init__(self, timeframe_data: dict[str, list[dict[str, Any]]], symbol: str = 'Volatility 25 Index'):
        self.symbol = symbol
        self.clock = MultiTimeframeReplayClock(timeframe_data)
        self.smc = BacktestingSMCReplay()
        self.indicators = BacktestingIndicatorReplay()
        self.decision_count = 0

    def advance(self, decision_time: datetime):
        clock_result = self.clock.advance(decision_time)
        newly_closed = clock_result["newly_closed"]

        smc_snapshots = self.smc.update(newly_closed)
        indicator_snapshots = self.indicators.update(newly_closed)

        self.decision_count += 1

        required_timeframes = ("M1", "M5", "M15", "H1", "H4")
        strategy_result = None

        has_new_m1_candle = bool(newly_closed.get("M1"))

        if has_new_m1_candle and all(
            smc_snapshots.get(tf) is not None
            and indicator_snapshots.get(tf) is not None
            for tf in required_timeframes
        ):
            indicator_data = {
                tf: indicator_snapshots[tf]
                for tf in required_timeframes
            }
            smc_data = {
                tf: smc_snapshots[tf]
                for tf in required_timeframes
            }
            strategy_result = analyze_strategy(
                self.symbol,
                indicator_data,
                smc_data,
            )

        return {
            "decision_time": decision_time,
            "newly_closed": newly_closed,
            "latest_closed": clock_result["latest_closed"],
            "smc": smc_snapshots,
            "indicators": indicator_snapshots,
            "decision_count": self.decision_count,
            "strategy": strategy_result,
        }
