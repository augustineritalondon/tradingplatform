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

    def update(self, newly_closed: dict[str, list[dict[str, Any]]]):
        snapshots = {}

        for timeframe, candles in newly_closed.items():
            if timeframe not in self.engines:
                raise ValueError(f"Unsupported timeframe: {timeframe}")

            for candle in candles:
                self.engines[timeframe].update(candle)
                self.candles[timeframe].append(candle)

            if self.candles[timeframe]:
                raw_snapshot = self.engines[timeframe].snapshot()

                snapshots[timeframe] = adapt_smc_snapshot(
                    raw_snapshot,
                    self.candles[timeframe],
                )
            else:
                snapshots[timeframe] = None

        return snapshots

    def snapshot(self):
        return {
            timeframe: (
                adapt_smc_snapshot(
                    self.engines[timeframe].snapshot(),
                    self.candles[timeframe],
                )
                if self.candles[timeframe]
                else None
            )
            for timeframe in self.engines
        }
