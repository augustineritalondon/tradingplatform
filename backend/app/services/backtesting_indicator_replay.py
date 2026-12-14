"""Incremental, causal indicator replay for historical backtesting.

Output Contract (per timeframe snapshot):
    BacktestingIndicatorReplay returns a flat dictionary per timeframe mapping
    each requested indicator name to its latest value (or ``None`` while the
    indicator is still warming up):

    - ``"ema20"`` -> ``float | None`` (matches ``calculate_indicator_snapshot()["ema"]["ema_20"]``)
    - ``"ema50"`` -> ``float | None`` (matches ``calculate_indicator_snapshot()["ema"]["ema_50"]``)
    - ``"rsi"`` -> ``float | None`` (matches ``calculate_indicator_snapshot()["rsi"]``)
    - ``"atr"`` -> ``float | None`` (matches ``calculate_indicator_snapshot()["atr"]``)
    - ``"bollinger_bands"`` -> ``{"upper": float, "middle": float, "lower": float} | None``
    - ``"macd"`` -> ``{"macd": float, "signal": float, "histogram": float} | None``
    - ``"stochastic"`` -> ``{"k": float, "d": float} | None``
    - ``"adx"`` -> ``{"adx": float, "plus_di": float, "minus_di": float} | None``

    Composite indicators return ``None`` until **all** of their output fields
    are warmed up and available.
"""

from collections import deque
import math
from typing import Any, Callable, Protocol


class IncrementalIndicator(Protocol):
    """Protocol for incremental per-candle indicator calculators."""

    value: Any

    def update(self, candle: dict[str, Any]) -> Any:
        ...


class IncrementalEMA:
    def __init__(self, period: int):
        if period <= 0:
            raise ValueError("EMA period must be greater than zero")
        self.period = period
        self.count = 0
        self.seed: list[float] = []
        self.value: float | None = None
        self.multiplier = 2 / (period + 1)

    def update(self, candle: dict[str, Any]) -> float | None:
        close = float(candle["close"])
        self.count += 1

        if self.count < self.period:
            self.seed.append(close)
        elif self.count == self.period:
            self.seed.append(close)
            self.value = sum(self.seed) / self.period
            self.seed.clear()
        else:
            self.value += (close - self.value) * self.multiplier

        return self.value


class IncrementalRSI:
    def __init__(self, period: int = 14):
        if period <= 0:
            raise ValueError("RSI period must be greater than zero")
        self.period = period
        self.previous_close: float | None = None
        self.gains: list[float] = []
        self.losses: list[float] = []
        self.avg_gain: float | None = None
        self.avg_loss: float | None = None
        self.value: float | None = None

    def update(self, candle: dict[str, Any]) -> float | None:
        close = float(candle["close"])

        if self.previous_close is not None:
            change = close - self.previous_close
            gain = max(change, 0)
            loss = max(-change, 0)

            if self.avg_gain is None:
                self.gains.append(gain)
                self.losses.append(loss)

                if len(self.gains) == self.period:
                    self.avg_gain = sum(self.gains) / self.period
                    self.avg_loss = sum(self.losses) / self.period
                    self.gains.clear()
                    self.losses.clear()
            else:
                self.avg_gain = (
                    self.avg_gain * (self.period - 1) + gain
                ) / self.period
                self.avg_loss = (
                    self.avg_loss * (self.period - 1) + loss
                ) / self.period

        self.previous_close = close

        if self.avg_gain is None or self.avg_loss is None:
            self.value = None
        elif self.avg_loss == 0:
            self.value = 100.0 if self.avg_gain > 0 else 50.0
        else:
            rs = self.avg_gain / self.avg_loss
            self.value = 100 - (100 / (1 + rs))

        return self.value


class IncrementalATR:
    def __init__(self, period: int = 14):
        if period <= 0:
            raise ValueError("ATR period must be greater than zero")
        self.period = period
        self.previous_close: float | None = None
        self.true_ranges: list[float] = []
        self.value: float | None = None

    def update(self, candle: dict[str, Any]) -> float | None:
        close = float(candle["close"])
        high = float(candle["high"])
        low = float(candle["low"])

        if self.previous_close is not None:
            true_range = max(
                high - low,
                abs(high - self.previous_close),
                abs(low - self.previous_close),
            )

            if self.value is None:
                self.true_ranges.append(true_range)

                if len(self.true_ranges) == self.period:
                    self.value = sum(self.true_ranges) / self.period
                    self.true_ranges.clear()
            else:
                self.value = (
                    self.value * (self.period - 1) + true_range
                ) / self.period

        self.previous_close = close
        return self.value


class IncrementalBollingerBands:
    def __init__(self, period: int = 20, standard_deviations: float = 2.0):
        if period <= 0:
            raise ValueError("Period must be greater than zero")
        if standard_deviations <= 0:
            raise ValueError("Standard deviations must be greater than zero")
        self.period = period
        self.standard_deviations = standard_deviations
        self.window: deque[float] = deque(maxlen=period)
        self.value: dict[str, float] | None = None

    def update(self, candle: dict[str, Any]) -> dict[str, float] | None:
        self.window.append(float(candle["close"]))

        if len(self.window) < self.period:
            self.value = None
            return self.value

        sma = sum(self.window) / self.period
        variance = sum((price - sma) ** 2 for price in self.window) / self.period
        std_dev = math.sqrt(variance)

        self.value = {
            "upper": sma + self.standard_deviations * std_dev,
            "middle": sma,
            "lower": sma - self.standard_deviations * std_dev,
        }
        return self.value


class IncrementalMACD:
    def __init__(
        self,
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9,
    ):
        if fast_period <= 0 or slow_period <= 0 or signal_period <= 0:
            raise ValueError("MACD periods must be greater than zero")
        if fast_period >= slow_period:
            raise ValueError("Fast period must be smaller than slow period")
        self.fast_ema = IncrementalEMA(fast_period)
        self.slow_ema = IncrementalEMA(slow_period)
        self.signal_ema = IncrementalEMA(signal_period)
        self.value: dict[str, float] | None = None

    def update(self, candle: dict[str, Any]) -> dict[str, float] | None:
        fast = self.fast_ema.update(candle)
        slow = self.slow_ema.update(candle)

        if fast is None or slow is None:
            self.value = None
            return self.value

        macd = fast - slow
        signal = self.signal_ema.update({"close": macd})

        if signal is None:
            self.value = None
            return self.value

        self.value = {
            "macd": macd,
            "signal": signal,
            "histogram": macd - signal,
        }
        return self.value


class IncrementalStochastic:
    def __init__(
        self,
        k_period: int = 14,
        d_period: int = 3,
        slowing: int = 3,
    ):
        if k_period <= 0 or d_period <= 0 or slowing <= 0:
            raise ValueError("Stochastic periods must be greater than zero")
        self.k_period = k_period
        self.d_period = d_period
        self.slowing = slowing
        self.highs: deque[float] = deque(maxlen=k_period)
        self.lows: deque[float] = deque(maxlen=k_period)
        self.raw_k_window: deque[float] = deque(maxlen=slowing)
        self.k_window: deque[float] = deque(maxlen=d_period)
        self.value: dict[str, float] | None = None

    def update(self, candle: dict[str, Any]) -> dict[str, float] | None:
        high = float(candle["high"])
        low = float(candle["low"])
        close = float(candle["close"])

        self.highs.append(high)
        self.lows.append(low)

        if len(self.highs) < self.k_period:
            self.value = None
            return self.value

        highest_high = max(self.highs)
        lowest_low = min(self.lows)
        price_range = highest_high - lowest_low

        if price_range == 0:
            raw_k = 50.0
        else:
            raw_k = ((close - lowest_low) / price_range) * 100

        self.raw_k_window.append(raw_k)
        if len(self.raw_k_window) < self.slowing:
            self.value = None
            return self.value

        k_value = sum(self.raw_k_window) / self.slowing
        self.k_window.append(k_value)

        if len(self.k_window) < self.d_period:
            self.value = None
            return self.value

        d_value = sum(self.k_window) / self.d_period
        self.value = {
            "k": k_value,
            "d": d_value,
        }
        return self.value


class IncrementalADX:
    def __init__(self, period: int = 14):
        if period <= 0:
            raise ValueError("ADX period must be greater than zero")
        self.period = period
        self.previous_high: float | None = None
        self.previous_low: float | None = None
        self.previous_close: float | None = None

        self.tr_seed: list[float] = []
        self.plus_dm_seed: list[float] = []
        self.minus_dm_seed: list[float] = []

        self.smoothed_tr: float | None = None
        self.smoothed_plus_dm: float | None = None
        self.smoothed_minus_dm: float | None = None

        self.dx_seed: list[float] = []
        self.adx: float | None = None
        self.value: dict[str, float] | None = None

    def update(self, candle: dict[str, Any]) -> dict[str, float] | None:
        high = float(candle["high"])
        low = float(candle["low"])
        close = float(candle["close"])

        if self.previous_close is None:
            self.previous_high = high
            self.previous_low = low
            self.previous_close = close
            self.value = None
            return self.value

        upward_move = high - self.previous_high
        downward_move = self.previous_low - low

        true_range = max(
            high - low,
            abs(high - self.previous_close),
            abs(low - self.previous_close),
        )
        positive_dm = (
            upward_move
            if upward_move > downward_move and upward_move > 0
            else 0.0
        )
        negative_dm = (
            downward_move
            if downward_move > upward_move and downward_move > 0
            else 0.0
        )

        self.previous_high = high
        self.previous_low = low
        self.previous_close = close

        if self.smoothed_tr is None:
            self.tr_seed.append(true_range)
            self.plus_dm_seed.append(positive_dm)
            self.minus_dm_seed.append(negative_dm)

            if len(self.tr_seed) < self.period:
                self.value = None
                return self.value

            self.smoothed_tr = sum(self.tr_seed)
            self.smoothed_plus_dm = sum(self.plus_dm_seed)
            self.smoothed_minus_dm = sum(self.minus_dm_seed)
            self.tr_seed.clear()
            self.plus_dm_seed.clear()
            self.minus_dm_seed.clear()
        else:
            self.smoothed_tr = (
                self.smoothed_tr - (self.smoothed_tr / self.period) + true_range
            )
            self.smoothed_plus_dm = (
                self.smoothed_plus_dm
                - (self.smoothed_plus_dm / self.period)
                + positive_dm
            )
            self.smoothed_minus_dm = (
                self.smoothed_minus_dm
                - (self.smoothed_minus_dm / self.period)
                + negative_dm
            )

        if self.smoothed_tr == 0:
            plus_di = 0.0
            minus_di = 0.0
        else:
            plus_di = (self.smoothed_plus_dm / self.smoothed_tr) * 100
            minus_di = (self.smoothed_minus_dm / self.smoothed_tr) * 100

        di_sum = plus_di + minus_di
        dx = abs(plus_di - minus_di) / di_sum * 100 if di_sum != 0 else 0.0

        if self.adx is None:
            self.dx_seed.append(dx)
            if len(self.dx_seed) < self.period:
                self.value = None
                return self.value
            self.adx = sum(self.dx_seed) / self.period
            self.dx_seed.clear()
        else:
            self.adx = ((self.adx * (self.period - 1)) + dx) / self.period

        self.value = {
            "adx": self.adx,
            "plus_di": plus_di,
            "minus_di": minus_di,
        }
        return self.value


DEFAULT_INDICATORS: tuple[str, ...] = ("ema20", "ema50", "rsi", "atr")

DEFAULT_INDICATOR_FACTORIES: dict[str, Callable[[], IncrementalIndicator]] = {
    "ema20": lambda: IncrementalEMA(20),
    "ema50": lambda: IncrementalEMA(50),
    "rsi": lambda: IncrementalRSI(14),
    "atr": lambda: IncrementalATR(14),
    "bollinger_bands": lambda: IncrementalBollingerBands(20, 2.0),
    "macd": lambda: IncrementalMACD(12, 26, 9),
    "stochastic": lambda: IncrementalStochastic(14, 3, 3),
    "adx": lambda: IncrementalADX(14),
}


def register_indicator_factory(
    name: str,
    factory: Callable[[], IncrementalIndicator],
    *,
    overwrite: bool = False,
) -> None:
    cleaned = name.strip() if isinstance(name, str) else ""
    if not cleaned:
        raise ValueError("Indicator name must be a non-empty string")
    if not callable(factory):
        raise TypeError(f"Indicator factory for '{cleaned}' must be callable")
    if cleaned in DEFAULT_INDICATOR_FACTORIES and not overwrite:
        raise ValueError(f"Indicator already registered: {cleaned}")
    DEFAULT_INDICATOR_FACTORIES[cleaned] = factory


class _IndicatorState:
    def __init__(
        self,
        indicator_names: tuple[str, ...] = DEFAULT_INDICATORS,
        factories: dict[str, Callable[[], IncrementalIndicator]] | None = None,
    ):
        merged_factories = dict(DEFAULT_INDICATOR_FACTORIES)
        if factories is not None:
            merged_factories.update(factories)

        self.calculators: dict[str, IncrementalIndicator] = {}
        for name in indicator_names:
            if name not in merged_factories:
                raise ValueError(f"Unsupported indicator: {name}")
            factory = merged_factories[name]
            if not callable(factory):
                raise TypeError(
                    f"Indicator factory for '{name}' must be callable"
                )
            calculator = factory()
            if not callable(getattr(calculator, "update", None)) or not hasattr(
                calculator, "value"
            ):
                raise TypeError(
                    f"Indicator factory for '{name}' returned an invalid "
                    "calculator: must define 'value' and callable 'update()'"
                )
            self.calculators[name] = calculator

        self.latest: dict[str, Any] = {name: None for name in self.calculators}

    def update(self, candle: dict[str, Any]) -> None:
        self.latest = {
            name: calculator.update(candle)
            for name, calculator in self.calculators.items()
        }


class BacktestingIndicatorReplay:
    """Incremental multi-timeframe indicator replay.

    ``indicator_factories`` extends ``DEFAULT_INDICATOR_FACTORIES`` for this
    replay instance; matching keys override the built-in factory without
    removing other built-in indicators or mutating global defaults.
    """

    def __init__(
        self,
        timeframes: tuple[str, ...] = ("M1", "M5", "M15", "H1", "H4"),
        indicators_by_timeframe: dict[str, tuple[str, ...]] | None = None,
        indicator_factories: dict[str, Callable[[], IncrementalIndicator]] | None = None,
    ):
        if indicator_factories is not None:
            if not isinstance(indicator_factories, dict):
                raise TypeError("indicator_factories must be a dict")
            for name, factory in indicator_factories.items():
                if not isinstance(name, str) or not name.strip():
                    raise ValueError(
                        "Custom indicator name must be a non-empty string"
                    )
                if not callable(factory):
                    raise TypeError(
                        f"Indicator factory for '{name}' must be callable"
                    )

        self.candles = {tf: [] for tf in timeframes}
        self.states = {
            tf: _IndicatorState(
                indicator_names=(
                    indicators_by_timeframe.get(tf, ())
                    if indicators_by_timeframe is not None
                    else DEFAULT_INDICATORS
                ),
                factories=indicator_factories,
            )
            for tf in timeframes
        }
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
