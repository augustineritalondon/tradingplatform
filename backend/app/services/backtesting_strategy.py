from abc import ABC, abstractmethod
import copy
from dataclasses import dataclass
import math
from typing import Any, Callable

from app.services.backtesting_clock import TIMEFRAME_MINUTES


@dataclass(frozen=True)
class BacktestExecutionConfig:
    """Explicit configuration for historical trade execution simulation."""

    point_size: float
    risk_reward_ratio: float

    def __post_init__(self) -> None:
        if (
            isinstance(self.point_size, bool)
            or not isinstance(self.point_size, (int, float))
            or not math.isfinite(self.point_size)
            or self.point_size <= 0
        ):
            raise ValueError("point_size must be a finite number greater than zero")

        if (
            isinstance(self.risk_reward_ratio, bool)
            or not isinstance(self.risk_reward_ratio, (int, float))
            or not math.isfinite(self.risk_reward_ratio)
            or self.risk_reward_ratio <= 0
        ):
            raise ValueError(
                "risk_reward_ratio must be a finite number greater than zero"
            )


class BacktestingStrategy(ABC):
    """Contract for strategies executed by the generic backtesting replay."""

    strategy_id: str
    required_timeframes: tuple[str, ...]
    required_indicators: dict[str, tuple[str, ...]]
    decision_timeframe: str = "M1"
    exposes_smc_snapshot: bool = False

    def create_state(self) -> Any:
        """Create optional strategy-specific incremental state."""
        return None

    def update_state(
        self,
        state: Any,
        newly_closed: dict[str, list[dict[str, Any]]],
    ) -> Any:
        """Update strategy-specific state with newly closed candles."""
        return None

    def is_ready(
        self,
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
    ) -> bool:
        """Return True when required timeframe indicators are warmed up."""
        for timeframe in self.required_timeframes:
            snapshot = indicator_snapshots.get(timeframe)
            if snapshot is None:
                return False

            required_keys = self.required_indicators.get(timeframe, ())
            for key in required_keys:
                value = snapshot.get(key)
                if not _is_indicator_value_ready(value):
                    return False

        return True

    @abstractmethod
    def evaluate(
        self,
        symbol: str,
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
        latest_closed: dict[str, Any],
    ) -> dict[str, Any]:
        """Evaluate the strategy at the current decision point."""

    def capture_trade_context(
        self,
        *,
        signal: dict[str, Any],
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
    ) -> tuple[dict[str, Any], dict[str, Any], Any]:
        """Capture an isolated snapshot of signal-time state for deferred execution."""
        return (
            copy.deepcopy(signal),
            copy.deepcopy(indicator_snapshots),
            copy.deepcopy(strategy_snapshot),
        )

    def create_trade_parameters(
        self,
        *,
        signal: dict[str, Any],
        entry_price: float,
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
        execution_config: BacktestExecutionConfig,
    ) -> dict[str, Any]:
        """Generate stop-loss and take-profit levels for a pending entry."""
        return {
            "success": False,
            "message": (
                f"Strategy '{self.strategy_id}' does not implement "
                "trade parameter generation"
            ),
        }


def _is_indicator_value_ready(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, dict):
        return bool(value) and all(
            _is_indicator_value_ready(nested) for nested in value.values()
        )
    return True


def _validate_strategy_id(raw_id: Any) -> str:
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise ValueError("strategy_id must be a non-empty string")
    if raw_id != raw_id.strip():
        raise ValueError(
            "strategy_id must not have leading or trailing whitespace"
        )
    return raw_id


class StrategyRegistry:
    """Registry for looking up backtesting strategies by unique ID."""

    def __init__(self) -> None:
        self._strategies: dict[str, BacktestingStrategy] = {}
        self._lazy_loaders: dict[str, Callable[[], BacktestingStrategy]] = {}

    def validate_strategy(self, strategy: BacktestingStrategy) -> str:
        if not isinstance(strategy, BacktestingStrategy):
            raise TypeError("strategy must implement BacktestingStrategy")

        strategy_id = _validate_strategy_id(
            getattr(strategy, "strategy_id", None)
        )

        if not isinstance(getattr(strategy, "exposes_smc_snapshot", False), bool):
            raise ValueError(
                f"Strategy '{strategy_id}' exposes_smc_snapshot must be a bool"
            )

        required_timeframes = getattr(strategy, "required_timeframes", None)
        if not isinstance(required_timeframes, tuple) or not required_timeframes:
            raise ValueError(
                f"Strategy '{strategy_id}' must declare a non-empty tuple of required_timeframes"
            )

        seen_timeframes: set[str] = set()
        for timeframe in required_timeframes:
            if not isinstance(timeframe, str) or timeframe not in TIMEFRAME_MINUTES:
                raise ValueError(
                    f"Strategy '{strategy_id}' declared unsupported timeframe: {timeframe}"
                )
            if timeframe in seen_timeframes:
                raise ValueError(
                    f"Strategy '{strategy_id}' declared duplicate timeframe: {timeframe}"
                )
            seen_timeframes.add(timeframe)

        decision_timeframe = getattr(strategy, "decision_timeframe", None)
        if (
            not isinstance(decision_timeframe, str)
            or decision_timeframe not in TIMEFRAME_MINUTES
        ):
            raise ValueError(
                f"Strategy '{strategy_id}' declared unsupported decision_timeframe: "
                f"{decision_timeframe}"
            )
        if decision_timeframe not in seen_timeframes:
            raise ValueError(
                f"Strategy '{strategy_id}' decision_timeframe "
                f"'{decision_timeframe}' must be in required_timeframes"
            )

        required_indicators = getattr(strategy, "required_indicators", None)
        if not isinstance(required_indicators, dict):
            raise ValueError(
                f"Strategy '{strategy_id}' required_indicators must be a dict"
            )

        for timeframe, indicator_names in required_indicators.items():
            if not isinstance(timeframe, str) or timeframe not in seen_timeframes:
                raise ValueError(
                    f"Strategy '{strategy_id}' required_indicators references "
                    f"undeclared timeframe: {timeframe}"
                )
            if isinstance(indicator_names, (str, bytes)) or not isinstance(
                indicator_names, (tuple, list, set, frozenset)
            ):
                raise ValueError(
                    f"Strategy '{strategy_id}' required_indicators for '{timeframe}' "
                    "must be a collection of indicator names"
                )
            for name in indicator_names:
                if not isinstance(name, str) or not name.strip():
                    raise ValueError(
                        f"Strategy '{strategy_id}' has invalid indicator name "
                        f"for '{timeframe}': {name!r}"
                    )

        return strategy_id

    def register(
        self,
        strategy: BacktestingStrategy,
        *,
        overwrite: bool = False,
    ) -> None:
        strategy_id = self.validate_strategy(strategy)

        if (
            (strategy_id in self._strategies or strategy_id in self._lazy_loaders)
            and not overwrite
        ):
            raise ValueError(f"Strategy already registered: {strategy_id}")

        self._lazy_loaders.pop(strategy_id, None)
        self._strategies[strategy_id] = strategy

    def register_lazy(
        self,
        strategy_id: str,
        loader: Callable[[], BacktestingStrategy],
        *,
        overwrite: bool = False,
    ) -> None:
        cleaned_id = _validate_strategy_id(strategy_id)

        if not callable(loader):
            raise TypeError("loader must be callable")

        if (
            (cleaned_id in self._strategies or cleaned_id in self._lazy_loaders)
            and not overwrite
        ):
            raise ValueError(f"Strategy already registered: {cleaned_id}")

        self._strategies.pop(cleaned_id, None)
        self._lazy_loaders[cleaned_id] = loader

    def get(self, strategy_id: str) -> BacktestingStrategy:
        strategy_id = _validate_strategy_id(strategy_id)

        if strategy_id not in self._strategies:
            if strategy_id in self._lazy_loaders:
                loader = self._lazy_loaders[strategy_id]
                strategy = loader()
                loaded_id = self.validate_strategy(strategy)
                if loaded_id != strategy_id:
                    raise ValueError(
                        f"Lazy loader for '{strategy_id}' returned strategy '{loaded_id}'"
                    )
                self._lazy_loaders.pop(strategy_id, None)
                self._strategies[strategy_id] = strategy
            else:
                available = ", ".join(self.list_ids()) or "none"
                raise KeyError(
                    f"Unknown backtesting strategy '{strategy_id}'. "
                    f"Available strategies: {available}"
                )
        return self._strategies[strategy_id]

    def list_ids(self) -> list[str]:
        return sorted(set(self._strategies) | set(self._lazy_loaders))


def _load_smc_strategy() -> BacktestingStrategy:
    from app.services.backtesting_smc_strategy import SMCStrategy

    return SMCStrategy()


DEFAULT_STRATEGY_REGISTRY = StrategyRegistry()
DEFAULT_STRATEGY_REGISTRY.register_lazy("smc", _load_smc_strategy)
