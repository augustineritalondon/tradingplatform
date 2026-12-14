from typing import Any


class _IndicatorState:
    def __init__(self):
        self.count = 0
        self.previous_close = None
        self.previous_ema20 = None
        self.previous_ema50 = None
        self.ema20_seed = []
        self.ema50_seed = []

        self.gains = []
        self.losses = []
        self.avg_gain = None
        self.avg_loss = None

        self.true_ranges = []
        self.atr = None

        self.latest = {
            "ema20": None,
            "ema50": None,
            "rsi": None,
            "atr": None,
        }

    def update(self, candle):
        close = float(candle["close"])
        high = float(candle["high"])
        low = float(candle["low"])

        self.count += 1

        if self.count < 20:
            self.ema20_seed.append(close)
        elif self.count == 20:
            self.ema20_seed.append(close)
            self.previous_ema20 = sum(self.ema20_seed) / 20
            self.ema20_seed.clear()
        else:
            self.previous_ema20 += (
                (close - self.previous_ema20) * (2 / 21)
            )

        if self.count < 50:
            self.ema50_seed.append(close)
        elif self.count == 50:
            self.ema50_seed.append(close)
            self.previous_ema50 = sum(self.ema50_seed) / 50
            self.ema50_seed.clear()
        else:
            self.previous_ema50 += (
                (close - self.previous_ema50) * (2 / 51)
            )

        if self.previous_close is not None:
            change = close - self.previous_close
            gain = max(change, 0)
            loss = max(-change, 0)

            if self.avg_gain is None:
                self.gains.append(gain)
                self.losses.append(loss)

                if len(self.gains) == 14:
                    self.avg_gain = sum(self.gains) / 14
                    self.avg_loss = sum(self.losses) / 14
            else:
                self.avg_gain = (
                    self.avg_gain * 13 + gain
                ) / 14
                self.avg_loss = (
                    self.avg_loss * 13 + loss
                ) / 14

            true_range = max(
                high - low,
                abs(high - self.previous_close),
                abs(low - self.previous_close),
            )

            if self.atr is None:
                self.true_ranges.append(true_range)

                if len(self.true_ranges) == 14:
                    self.atr = sum(self.true_ranges) / 14
            else:
                self.atr = (
                    self.atr * 13 + true_range
                ) / 14

        self.previous_close = close

        rsi = None
        if self.avg_gain is not None:
            if self.avg_loss == 0:
                rsi = 100.0 if self.avg_gain > 0 else 50.0
            else:
                rs = self.avg_gain / self.avg_loss
                rsi = 100 - (100 / (1 + rs))

        self.latest = {
            "ema20": self.previous_ema20,
            "ema50": self.previous_ema50,
            "rsi": rsi,
            "atr": self.atr,
        }


class BacktestingIndicatorReplay:
    def __init__(self, timeframes=("M1", "M5", "M15", "H1", "H4")):
        self.candles = {tf: [] for tf in timeframes}
        self.states = {tf: _IndicatorState() for tf in timeframes}
        self.snapshots = {tf: None for tf in timeframes}

    def update(self, newly_closed: dict[str, list[dict[str, Any]]]):
        for timeframe, candles in newly_closed.items():
            if timeframe not in self.states:
                raise ValueError(f"Unsupported timeframe: {timeframe}")

            for candle in candles:
                self.candles[timeframe].append(candle)
                self.states[timeframe].update(candle)

            if self.candles[timeframe]:
                self.snapshots[timeframe] = dict(
                    self.states[timeframe].latest
                )

        return dict(self.snapshots)

    def snapshot(self):
        return dict(self.snapshots)
