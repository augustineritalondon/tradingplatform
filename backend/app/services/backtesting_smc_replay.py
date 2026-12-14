from typing import Any

from app.services.backtesting_smc_engine import IncrementalSMC
from app.services.backtesting_smc_adapter import adapt_smc_snapshot


class BacktestingSMCReplay:
    def __init__(self, timeframes=("M1", "M5", "M15", "H1", "H4")):
        self.engines = {
            timeframe: IncrementalSMC()
            for timeframe in timeframes
        }
        self.candles = {
            timeframe: []
            for timeframe in timeframes
        }
        self.snapshots = {
            timeframe: None
            for timeframe in timeframes
        }

    def update(self, newly_closed: dict[str, list[dict[str, Any]]]):
        for timeframe, candles in newly_closed.items():
            if timeframe not in self.engines:
                raise ValueError(f"Unsupported timeframe: {timeframe}")

            if not candles:
                continue

            for candle in candles:
                self.engines[timeframe].update(candle)
                self.candles[timeframe].append(candle)

            raw_snapshot = self.engines[timeframe].snapshot()
            self.snapshots[timeframe] = adapt_smc_snapshot(
                raw_snapshot,
                self.candles[timeframe],
            )

        return dict(self.snapshots)

    def snapshot(self):
        return dict(self.snapshots)
