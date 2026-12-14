from datetime import datetime, timedelta

import pytest

from app.services.backtesting_replay import BacktestingReplay
from app.services.backtesting_smc_strategy import SMCStrategy
from app.services.backtesting_strategy import (
    BacktestingStrategy,
    DEFAULT_STRATEGY_REGISTRY,
    StrategyRegistry,
)


def make_candle(timestamp, close=100.0):
    return {
        "timestamp": timestamp,
        "open": close - 0.5,
        "high": close + 1.0,
        "low": close - 1.0,
        "close": close,
    }


class TestOnlyM5MomentumStrategy(BacktestingStrategy):
    """Test-only strategy with custom timeframes and no SMC dependency."""

    strategy_id = "test_m5_momentum"
    required_timeframes = ("M5", "H1")
    required_indicators = {
        "M5": ("ema20", "rsi"),
        "H1": ("ema20",),
    }
    decision_timeframe = "M5"

    def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
        return {
            "success": True,
            "symbol": symbol,
            "strategy_id": self.strategy_id,
            "m5_ema20": indicator_snapshots["M5"]["ema20"],
            "h1_close": latest_closed["H1"]["close"],
            "strategy_snapshot": strategy_snapshot,
        }


def test_smc_strategy_is_registered_and_can_be_registered_in_fresh_registry():
    assert "smc" in DEFAULT_STRATEGY_REGISTRY.list_ids()

    registry = StrategyRegistry()
    registry.register(SMCStrategy())

    assert registry.list_ids() == ["smc"]
    assert isinstance(registry.get("smc"), SMCStrategy)


def warmed_series(end_close_time, count, step_minutes, base_price=100.0):
    duration = timedelta(minutes=step_minutes)
    first_open = end_close_time - duration * count
    return [
        make_candle(first_open + duration * i, base_price + i * 0.1)
        for i in range(count)
    ]


def test_smc_strategy_executes_through_generic_interface():
    ready_time = datetime(2026, 12, 10, 0, 0)
    data = {
        "M1": warmed_series(ready_time, 50, 1),
        "M5": warmed_series(ready_time, 50, 5),
        "M15": warmed_series(ready_time, 50, 15),
        "H1": warmed_series(ready_time, 50, 60),
        "H4": warmed_series(ready_time, 50, 240),
    }

    replay = BacktestingReplay(data, strategy="smc")
    result = replay.advance(ready_time)

    assert result["strategy_id"] == "smc"
    assert result["smc"] is not None
    assert result["strategy"] is not None
    assert "success" in result["strategy"]


def test_non_smc_strategy_registers_and_runs_without_smc_engine():
    registry = StrategyRegistry()
    registry.register(TestOnlyM5MomentumStrategy())

    # M5 needs 20 candles (ema20 + rsi14); H1 needs 20 candles (ema20).
    start = datetime(2026, 12, 1, 0, 0)
    h1_ready = start + timedelta(hours=20)
    data = {
        "M1": [make_candle(start + timedelta(minutes=i), 100.0 + i) for i in range(5)],
        "M5": warmed_series(h1_ready, 240, 5),
        "H1": warmed_series(h1_ready, 20, 60),
    }

    replay = BacktestingReplay(
        data,
        symbol="Volatility 50 Index",
        strategy="test_m5_momentum",
        registry=registry,
    )

    assert replay.smc is None
    assert replay.strategy_state is None
    assert set(replay.indicators.states) == {"M5", "H1"}

    # At 19h: H1 has only 19 closed candles (ema20 is None) -> not ready, no lookahead.
    early = replay.advance(start + timedelta(hours=19))
    assert early["smc"] is None
    assert early["strategy"] is None

    # At 20h: H1(20th) and M5 close -> all required indicators warmed up -> evaluates once.
    at_h1 = replay.advance(h1_ready)
    assert at_h1["smc"] is None
    assert at_h1["strategy"] is not None
    assert at_h1["strategy"]["strategy_id"] == "test_m5_momentum"
    assert at_h1["strategy"]["symbol"] == "Volatility 50 Index"
    assert at_h1["strategy"]["m5_ema20"] is not None
    assert at_h1["strategy"]["strategy_snapshot"] is None

    # At 20h01m: only M1 closes, decision_timeframe is M5 -> no strategy evaluation.
    between_m5 = replay.advance(h1_ready + timedelta(minutes=1))
    assert between_m5["strategy"] is None


def test_is_ready_rejects_indicator_key_with_none_value():
    strategy = TestOnlyM5MomentumStrategy()

    # Key exists ("ema20": None) -> must NOT be considered ready.
    assert strategy.is_ready(
        {
            "M5": {"ema20": 100.0, "rsi": 55.0},
            "H1": {"ema20": None},
        },
        None,
    ) is False

    assert strategy.is_ready(
        {
            "M5": {"ema20": 100.0, "rsi": 55.0},
            "H1": {"ema20": 101.0},
        },
        None,
    ) is True


def test_is_ready_rejects_partially_warmed_composite_indicator():
    class CompositeStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "composite_test"
        required_timeframes = ("M1",)
        required_indicators = {"M1": ("macd",)}
        decision_timeframe = "M1"

    strategy = CompositeStrategy()

    assert strategy.is_ready(
        {"M1": {"macd": {"macd": 1.2, "signal": None, "histogram": None}}},
        None,
    ) is False

    assert strategy.is_ready(
        {"M1": {"macd": {"macd": 1.2, "signal": 0.9, "histogram": 0.3}}},
        None,
    ) is True


def test_abstract_strategy_cannot_be_instantiated_without_evaluate():
    class IncompleteStrategy(BacktestingStrategy):
        strategy_id = "incomplete"
        required_timeframes = ("M1",)
        required_indicators = {"M1": ("rsi",)}
        decision_timeframe = "M1"

    with pytest.raises(TypeError, match="abstract"):
        IncompleteStrategy()  # type: ignore[abstract]


def test_importing_smc_adapter_does_not_overwrite_existing_registration():
    import importlib
    import app.services.backtesting_smc_strategy as smc_module

    class CustomSMCOverride(TestOnlyM5MomentumStrategy):
        strategy_id = "smc"

    original = DEFAULT_STRATEGY_REGISTRY.get("smc")
    custom = CustomSMCOverride()
    try:
        DEFAULT_STRATEGY_REGISTRY.register(custom, overwrite=True)
        importlib.reload(smc_module)
        assert DEFAULT_STRATEGY_REGISTRY.get("smc") is custom
    finally:
        DEFAULT_STRATEGY_REGISTRY.register(original, overwrite=True)


def test_registry_rejects_malformed_ids_timeframes_indicators_and_lazy_loaders():
    registry = StrategyRegistry()

    class NonStringIdStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = None  # type: ignore[assignment]

    with pytest.raises(ValueError, match="non-empty string"):
        registry.register(NonStringIdStrategy())

    class ListTimeframesStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "list_tf"
        required_timeframes = ["M5"]  # type: ignore[assignment]

    with pytest.raises(ValueError, match="non-empty tuple"):
        registry.register(ListTimeframesStrategy())

    class DuplicateTimeframeStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "dup_tf"
        required_timeframes = ("M5", "M5")

    with pytest.raises(ValueError, match="duplicate timeframe"):
        registry.register(DuplicateTimeframeStrategy())

    class UnsupportedDecisionTfStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "bad_dec"
        required_timeframes = ("M5",)
        required_indicators = {"M5": ("ema20",)}
        decision_timeframe = "M30"

    with pytest.raises(ValueError, match="unsupported decision_timeframe"):
        registry.register(UnsupportedDecisionTfStrategy())

    class NonDictIndicatorsStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "non_dict_ind"
        required_timeframes = ("M5",)
        required_indicators = ["ema20"]  # type: ignore[assignment]
        decision_timeframe = "M5"

    with pytest.raises(ValueError, match="must be a dict"):
        registry.register(NonDictIndicatorsStrategy())

    class StringIndicatorCollectionStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "str_ind"
        required_timeframes = ("M5",)
        required_indicators = {"M5": "ema20"}  # type: ignore[dict-item]
        decision_timeframe = "M5"

    with pytest.raises(ValueError, match="collection of indicator names"):
        registry.register(StringIndicatorCollectionStrategy())

    class BlankIndicatorNameStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "blank_ind"
        required_timeframes = ("M5",)
        required_indicators = {"M5": ("",)}
        decision_timeframe = "M5"

    with pytest.raises(ValueError, match="invalid indicator name"):
        registry.register(BlankIndicatorNameStrategy())

    with pytest.raises(TypeError, match="callable"):
        registry.register_lazy("bad_lazy", "not_callable")  # type: ignore[arg-type]


def test_lazy_loader_wrong_id_and_failure_retry_safety():
    registry = StrategyRegistry()

    class WrongIdStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "different_id"

    registry.register_lazy("expected_id", lambda: WrongIdStrategy())
    with pytest.raises(ValueError, match="returned strategy 'different_id'"):
        registry.get("expected_id")
    assert "expected_id" in registry.list_ids()

    attempts = {"count": 0}

    def flaky_loader():
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("transient load failure")
        return TestOnlyM5MomentumStrategy()

    registry.register_lazy("test_m5_momentum", flaky_loader)

    with pytest.raises(RuntimeError, match="transient load failure"):
        registry.get("test_m5_momentum")

    assert "test_m5_momentum" in registry.list_ids()
    loaded = registry.get("test_m5_momentum")
    assert isinstance(loaded, TestOnlyM5MomentumStrategy)
    assert registry.get("test_m5_momentum") is loaded


def test_registry_get_rejects_empty_or_non_string_id():
    registry = StrategyRegistry()

    with pytest.raises(ValueError, match="non-empty string"):
        registry.get("")

    with pytest.raises(ValueError, match="non-empty string"):
        registry.get("   ")

    with pytest.raises(ValueError, match="non-empty string"):
        registry.get(None)  # type: ignore[arg-type]


def test_registry_rejects_non_boolean_exposes_smc_snapshot():
    registry = StrategyRegistry()

    class BadSMCFlagStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "bad_smc_flag"
        exposes_smc_snapshot = "yes"  # type: ignore[assignment]

    with pytest.raises(ValueError, match="exposes_smc_snapshot must be a bool"):
        registry.register(BadSMCFlagStrategy())


def test_lazy_loader_returning_invalid_strategy_object_is_rejected():
    registry = StrategyRegistry()
    registry.register_lazy("invalid_obj", lambda: {"not": "a_strategy"})  # type: ignore[arg-type,return-value]

    with pytest.raises(TypeError, match="BacktestingStrategy"):
        registry.get("invalid_obj")

    assert "invalid_obj" in registry.list_ids()


def test_strategy_ids_with_leading_or_trailing_whitespace_are_rejected():
    registry = StrategyRegistry()

    class PaddedIdStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = " smc "

    with pytest.raises(ValueError, match="leading or trailing whitespace"):
        registry.register(PaddedIdStrategy())

    with pytest.raises(ValueError, match="leading or trailing whitespace"):
        registry.register_lazy(" smc ", lambda: TestOnlyM5MomentumStrategy())

    with pytest.raises(ValueError, match="leading or trailing whitespace"):
        DEFAULT_STRATEGY_REGISTRY.get(" smc ")

    assert DEFAULT_STRATEGY_REGISTRY.get("smc").strategy_id == "smc"


def test_non_smc_strategy_runs_without_importing_smc_adapter():
    import subprocess
    import sys

    code = (
        "import sys\n"
        "from datetime import datetime, timedelta\n"
        "from app.services.backtesting_replay import BacktestingReplay\n"
        "from app.services.backtesting_strategy import BacktestingStrategy\n"
        "class S(BacktestingStrategy):\n"
        "    strategy_id = 'no_smc'\n"
        "    required_timeframes = ('M1',)\n"
        "    required_indicators = {'M1': ('rsi',)}\n"
        "    decision_timeframe = 'M1'\n"
        "    def evaluate(self, symbol, ind, st, lc): return {'rsi': ind['M1']['rsi']}\n"
        "start = datetime(2026, 12, 1, 0, 0)\n"
        "candles = [{'timestamp': start + timedelta(minutes=i), 'open': 100, 'high': 102, 'low': 98, 'close': 100 + i} for i in range(15)]\n"
        "r = BacktestingReplay({'M1': candles}, strategy=S())\n"
        "res = r.advance(start + timedelta(minutes=15))\n"
        "assert res['strategy']['rsi'] == 100.0\n"
        "assert 'app.services.backtesting_smc_strategy' not in sys.modules\n"
        "assert 'app.services.backtesting_smc_replay' not in sys.modules\n"
        "assert 'app.services.backtesting_smc_engine' not in sys.modules\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_registry_rejects_missing_and_invalid_registrations():
    registry = StrategyRegistry()

    with pytest.raises(KeyError, match="Unknown backtesting strategy 'missing'"):
        registry.get("missing")

    with pytest.raises(TypeError, match="BacktestingStrategy"):
        registry.register("not_a_strategy")  # type: ignore[arg-type]

    class EmptyIdStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "   "

    with pytest.raises(ValueError, match="non-empty string"):
        registry.register(EmptyIdStrategy())

    class BadTimeframeStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "bad_tf"
        required_timeframes = ("M30",)

    with pytest.raises(ValueError, match="unsupported timeframe"):
        registry.register(BadTimeframeStrategy())

    class BadDecisionTimeframeStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "bad_decision_tf"
        required_timeframes = ("M5",)
        required_indicators = {"M5": ("ema20",)}
        decision_timeframe = "M1"

    with pytest.raises(ValueError, match="decision_timeframe"):
        registry.register(BadDecisionTimeframeStrategy())

    class UndeclaredIndicatorTfStrategy(TestOnlyM5MomentumStrategy):
        strategy_id = "bad_ind_tf"
        required_timeframes = ("M5",)
        required_indicators = {"H1": ("ema20",)}
        decision_timeframe = "M5"

    with pytest.raises(ValueError, match="undeclared timeframe"):
        registry.register(UndeclaredIndicatorTfStrategy())

    registry.register(TestOnlyM5MomentumStrategy())
    with pytest.raises(ValueError, match="already registered"):
        registry.register(TestOnlyM5MomentumStrategy())


def test_replay_rejects_unknown_or_invalid_strategy_argument():
    start = datetime(2026, 12, 1, 0, 0)
    data = {"M1": [make_candle(start)]}

    with pytest.raises(KeyError, match="Unknown backtesting strategy"):
        BacktestingReplay(data, strategy="does_not_exist")

    with pytest.raises(TypeError, match="strategy_id string or BacktestingStrategy"):
        BacktestingReplay(data, strategy=123)  # type: ignore[arg-type]
