from typing import Any

from app.services.backtesting_smc_engine import IncrementalSMC
from app.services.backtesting_smc_adapter import IncrementalSMCAdapter


class BacktestingSMCReplay:
    def __init__(self, timeframes=("M1", "M5", "M15", "H1", "H4")):
        self.engines = {
            timeframe: IncrementalSMC()
            for timeframe in timeframes
        }
        self._adapters = {
            timeframe: IncrementalSMCAdapter(engine)
            for timeframe, engine in self.engines.items()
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

            engine = self.engines[timeframe]
            tf_candles = self.candles[timeframe]
            for candle in candles:
                engine.update(candle)
                tf_candles.append(candle)

            self.snapshots[timeframe] = self._adapters[
                timeframe
            ].build_snapshot(tf_candles)

        return dict(self.snapshots)

    def snapshot(self):
        return dict(self.snapshots)
