from datetime import datetime, timedelta
import subprocess
import sys

import pytest

from app.services.backtesting_execution import BacktestingExecutionSimulator
from app.services.backtesting_replay import BacktestingReplay
from app.services.backtesting_smc_strategy import (
    SMCStrategy,
    _convert_swings_for_stop_loss,
)
from app.services.backtesting_strategy import (
    BacktestExecutionConfig,
    BacktestingStrategy,
)
import app.services.backtesting_smc_strategy as smc_strategy_module


def m1_candle(timestamp, open_p, high_p, low_p, close_p, spread=100):
    return {
        "timestamp": timestamp,
        "open": open_p,
        "high": high_p,
        "low": low_p,
        "close": close_p,
        "tick_volume": 10,
        "spread": spread,
        "real_volume": 0,
    }


class FixedParamsStrategy(BacktestingStrategy):
    strategy_id = "fixed_params_test"
    required_timeframes = ("M1",)
    required_indicators = {"M1": ("rsi",)}
    decision_timeframe = "M1"

    def __init__(self, signals_by_time, sl_distance=1.0):
        self.signals_by_time = signals_by_time
        self.sl_distance = sl_distance

    def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
        ts = latest_closed["M1"]["timestamp"]
        direction = self.signals_by_time.get(ts, "NO_TRADE")
        return {"success": True, "trade_signal": direction}

    def create_trade_parameters(
        self,
        *,
        signal,
        entry_price,
        indicator_snapshots,
        strategy_snapshot,
        execution_config,
    ):
        direction = signal["trade_signal"]
        rr = execution_config.risk_reward_ratio
        if direction == "BUY":
            sl = entry_price - self.sl_distance
            tp = entry_price + self.sl_distance * rr
        else:
            sl = entry_price + self.sl_distance
            tp = entry_price - self.sl_distance * rr
        return {
            "success": True,
            "direction": direction,
            "stop_loss": sl,
            "take_profit": tp,
        }


# ==============================
# CONFIGURATION & VALIDATION
# ==============================

def test_invalid_execution_config_is_rejected():
    with pytest.raises(ValueError, match="point_size"):
        BacktestExecutionConfig(point_size=0, risk_reward_ratio=2.0)

    with pytest.raises(ValueError, match="point_size"):
        BacktestExecutionConfig(point_size=-0.001, risk_reward_ratio=2.0)

    with pytest.raises(ValueError, match="point_size"):
        BacktestExecutionConfig(point_size=float("nan"), risk_reward_ratio=2.0)

    with pytest.raises(ValueError, match="risk_reward_ratio"):
        BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=0)

    with pytest.raises(ValueError, match="risk_reward_ratio"):
        BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=-1.5)


def test_missing_negative_or_invalid_spread_is_rejected():
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    strategy = FixedParamsStrategy({})
    ts = datetime(2026, 12, 1, 10, 0)

    bad_missing = {"timestamp": ts, "open": 100, "high": 101, "low": 99, "close": 100}
    with pytest.raises(ValueError, match="missing required field: spread"):
        sim.process_m1_candle(bad_missing, strategy)

    with pytest.raises(ValueError, match="spread cannot be negative"):
        sim.process_m1_candle(m1_candle(ts, 100, 101, 99, 100, spread=-1), strategy)

    with pytest.raises(ValueError, match="finite number"):
        sim.process_m1_candle(
            m1_candle(ts, 100, 101, 99, 100, spread=float("nan")), strategy
        )


# ==============================
# ENTRY TIMING & SPREAD MODEL
# ==============================

def test_signal_cannot_enter_on_signal_candle_and_executes_once_on_next_m1():
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    t0 = datetime(2026, 12, 1, 10, 0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)
    strategy = FixedParamsStrategy({}, sl_distance=1.0)

    # Signal queued at close of t0 (10:01) does NOT open immediately.
    queued = sim.queue_signal(
        strategy_id="fixed_params_test",
        symbol="Volatility 25 Index",
        signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )
    assert queued["status"] == "PENDING"
    assert sim.open_trades == []

    # Duplicate queue for same decision timestamp is ignored.
    assert sim.queue_signal(
        strategy_id="fixed_params_test",
        symbol="Volatility 25 Index",
        signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    ) is None

    # Next M1 candle (t1, spread=200 points = 0.200) opens BUY at Bid open + spread.
    ev1 = sim.process_m1_candle(m1_candle(t1, 100.0, 100.5, 99.5, 100.2, spread=200), strategy)
    assert len(ev1["opened"]) == 1
    assert ev1["opened"][0]["entry_price"] == pytest.approx(100.2)
    assert ev1["opened"][0]["entry_timestamp"] == t1
    assert ev1["opened"][0]["spread_points"] == 200
    assert sim.pending_entries == []

    # Following M1 candle (t2) does not re-execute the signal.
    ev2 = sim.process_m1_candle(m1_candle(t2, 100.2, 100.6, 99.8, 100.4, spread=100), strategy)
    assert ev2["opened"] == []
    assert len(sim.open_trades) == 1


def test_sell_enters_at_next_m1_bid_open_and_ignores_invalid_direction():
    config = BacktestExecutionConfig(point_size=0.01, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    t1 = datetime(2026, 12, 1, 10, 1)
    strategy = FixedParamsStrategy({}, sl_distance=2.0)

    assert sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "NO_TRADE"},
        indicator_snapshots={}, strategy_snapshot=None,
    ) is None
    assert sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "HOLD"},
        indicator_snapshots={}, strategy_snapshot=None,
    ) is None

    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "SELL"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    ev = sim.process_m1_candle(m1_candle(t1, 150.0, 151.0, 149.0, 149.5, spread=50), strategy)
    assert len(ev["opened"]) == 1
    # SELL enters at Bid open (150.0), not Bid + spread.
    assert ev["opened"][0]["entry_price"] == pytest.approx(150.0)


def test_different_candles_use_their_own_historical_spread():
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    strategy = FixedParamsStrategy({}, sl_distance=5.0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    ev1 = sim.process_m1_candle(m1_candle(t1, 100.0, 100.5, 99.5, 100.1, spread=100), strategy)

    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t2,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    ev2 = sim.process_m1_candle(m1_candle(t2, 100.0, 100.5, 99.5, 100.1, spread=450), strategy)

    assert ev1["opened"][0]["entry_price"] == pytest.approx(100.1)
    assert ev2["opened"][0]["entry_price"] == pytest.approx(100.45)


# ==============================
# EXIT BEHAVIOR & AMBIGUITY
# ==============================

def test_buy_sl_and_tp_trigger_on_bid_prices():
    config = BacktestExecutionConfig(point_size=0.01, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    strategy = FixedParamsStrategy({}, sl_distance=1.0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    # BUY entry = 100.0 + 0.10 = 100.10; SL = 99.10, TP = 102.10
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(m1_candle(t1, 100.0, 100.5, 99.5, 100.2, spread=10), strategy)
    assert len(sim.open_trades) == 1

    # Neither touched -> remains open
    ev_mid = sim.process_m1_candle(m1_candle(t2, 100.2, 102.0, 99.2, 101.0, spread=10), strategy)
    assert ev_mid["closed"] == []
    assert len(sim.open_trades) == 1

    # Bid high hits TP (102.10)
    t3 = datetime(2026, 12, 1, 10, 3)
    ev_tp = sim.process_m1_candle(m1_candle(t3, 101.0, 102.10, 100.5, 102.0, spread=10), strategy)
    assert len(ev_tp["closed"]) == 1
    assert ev_tp["closed"][0]["exit_reason"] == "TAKE_PROFIT"
    assert ev_tp["closed"][0]["exit_price"] == pytest.approx(102.10)
    assert sim.open_trades == []

    # Subsequent candle cannot close already-closed trade twice
    t4 = datetime(2026, 12, 1, 10, 4)
    ev_after = sim.process_m1_candle(m1_candle(t4, 98.0, 99.0, 97.0, 98.0, spread=10), strategy)
    assert ev_after["closed"] == []
    assert len(sim.closed_trades) == 1


def test_sell_sl_and_tp_trigger_on_ask_prices():
    config = BacktestExecutionConfig(point_size=0.01, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    strategy = FixedParamsStrategy({}, sl_distance=1.0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    # SELL entry = 100.0 (Bid open); SL = 101.0, TP = 98.0
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "SELL"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(m1_candle(t1, 100.0, 100.4, 99.5, 99.8, spread=20), strategy)

    # Bid low is 98.0, but spread=20 (0.20) so Ask low is 98.20 > 98.0 -> TP NOT hit!
    # Bid high is 100.85, so Ask high is 101.05 >= 101.0 -> SL IS hit!
    ev = sim.process_m1_candle(m1_candle(t2, 99.8, 100.85, 98.0, 99.0, spread=20), strategy)
    assert len(ev["closed"]) == 1
    assert ev["closed"][0]["exit_reason"] == "STOP_LOSS"
    assert ev["closed"][0]["exit_price"] == pytest.approx(101.0)


def test_sell_tp_triggers_when_ask_low_reaches_tp():
    config = BacktestExecutionConfig(point_size=0.01, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    strategy = FixedParamsStrategy({}, sl_distance=1.0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    # SELL entry = 100.0; SL = 101.0, TP = 98.0
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "SELL"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(m1_candle(t1, 100.0, 100.2, 99.5, 99.8, spread=20), strategy)

    # Bid low = 97.80 + 0.20 spread -> Ask low = 98.0 -> TP hit!
    ev = sim.process_m1_candle(m1_candle(t2, 99.5, 100.0, 97.80, 98.0, spread=20), strategy)
    assert len(ev["closed"]) == 1
    assert ev["closed"][0]["exit_reason"] == "TAKE_PROFIT"
    assert ev["closed"][0]["exit_price"] == pytest.approx(98.0)


def test_gap_open_closes_at_opening_executable_price_for_sl_and_tp():
    config = BacktestExecutionConfig(point_size=0.01, risk_reward_ratio=2.0)
    strategy = FixedParamsStrategy({}, sl_distance=1.0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    # BUY SL gap
    sim_sl = BacktestingExecutionSimulator(config)
    sim_sl.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    sim_sl.process_m1_candle(m1_candle(t1, 100.0, 100.5, 99.5, 100.0, spread=0), strategy)
    ev_sl = sim_sl.process_m1_candle(m1_candle(t2, 97.5, 98.0, 97.0, 97.8, spread=0), strategy)
    assert ev_sl["closed"][0]["exit_reason"] == "STOP_LOSS"
    assert ev_sl["closed"][0]["exit_price"] == pytest.approx(97.5)

    # BUY TP gap
    sim_tp = BacktestingExecutionSimulator(config)
    sim_tp.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    sim_tp.process_m1_candle(m1_candle(t1, 100.0, 100.5, 99.5, 100.0, spread=0), strategy)
    ev_tp = sim_tp.process_m1_candle(m1_candle(t2, 103.5, 104.0, 103.0, 103.8, spread=0), strategy)
    assert ev_tp["closed"][0]["exit_reason"] == "TAKE_PROFIT"
    assert ev_tp["closed"][0]["exit_price"] == pytest.approx(103.5)


def test_same_candle_sl_and_tp_ambiguity_resolves_to_stop_loss():
    config = BacktestExecutionConfig(point_size=0.01, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    strategy = FixedParamsStrategy({}, sl_distance=1.0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    # BUY entry = 100.0; SL = 99.0, TP = 102.0
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(m1_candle(t1, 100.0, 100.2, 99.5, 100.0, spread=0), strategy)

    # Open 100.0 (neither crossed), high 103.0 (TP touched), low 98.0 (SL touched) -> SL wins.
    ev = sim.process_m1_candle(m1_candle(t2, 100.0, 103.0, 98.0, 102.5, spread=0), strategy)
    assert len(ev["closed"]) == 1
    assert ev["closed"][0]["exit_reason"] == "STOP_LOSS"
    assert ev["closed"][0]["exit_price"] == pytest.approx(99.0)


# ==============================
# TRADE PARAMETERS & SMC ADAPTER
# ==============================

def test_invalid_strategy_trade_parameters_rejects_trade():
    class BadParamsStrategy(FixedParamsStrategy):
        def create_trade_parameters(self, **kwargs):
            return {
                "success": True,
                "direction": "BUY",
                "stop_loss": kwargs["entry_price"] + 1.0,  # Invalid BUY SL >= entry
                "take_profit": kwargs["entry_price"] + 2.0,
            }

    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    t1 = datetime(2026, 12, 1, 10, 1)

    sim.queue_signal(
        strategy_id="bad", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    ev = sim.process_m1_candle(m1_candle(t1, 100.0, 101.0, 99.0, 100.5, spread=10), BadParamsStrategy({}))
    assert ev["opened"] == []
    assert len(ev["rejected"]) == 1
    assert ev["rejected"][0]["status"] == "REJECTED"
    assert "BUY trade requires stop_loss < entry_price < take_profit" in ev["rejected"][0]["rejection_reason"]


def test_smc_swing_conversion_and_buy_sell_stop_loss_and_tp():
    raw_swings = [
        {"type": "LOW", "index": 4, "timestamp": "4", "price": 98.0, "confirmation_index": 6},
        {"type": "HIGH", "index": 8, "timestamp": "8", "price": 102.0, "confirmation_index": 10},
    ]
    converted = _convert_swings_for_stop_loss(raw_swings)
    assert converted == [
        {"index": 4, "timestamp": "4", "swing_high": None, "swing_low": 98.0},
        {"index": 8, "timestamp": "8", "swing_high": 102.0, "swing_low": None},
    ]

    smc_strategy = SMCStrategy()
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=3.0)

    buy_params = smc_strategy.create_trade_parameters(
        signal={"trade_signal": "BUY"},
        entry_price=100.0,
        indicator_snapshots={"M5": {"atr": 2.0}},
        strategy_snapshot={"M5": {"swings": raw_swings}},
        execution_config=config,
    )
    # BUY SL = 98.0 - max(2.0 * 0.1, 0.001 * 2) = 97.8; TP = 100 + (2.2 * 3) = 106.6
    assert buy_params["success"] is True
    assert buy_params["stop_loss"] == pytest.approx(97.8)
    assert buy_params["take_profit"] == pytest.approx(106.6)

    sell_params = smc_strategy.create_trade_parameters(
        signal={"trade_signal": "SELL"},
        entry_price=100.0,
        indicator_snapshots={"M5": {"atr": 2.0}},
        strategy_snapshot={"M5": {"swings": raw_swings}},
        execution_config=config,
    )
    # SELL SL = 102.0 + 0.2 = 102.2; TP = 100 - (2.2 * 3) = 93.4
    assert sell_params["success"] is True
    assert sell_params["stop_loss"] == pytest.approx(102.2)
    assert sell_params["take_profit"] == pytest.approx(93.4)

    missing_swing = smc_strategy.create_trade_parameters(
        signal={"trade_signal": "BUY"},
        entry_price=100.0,
        indicator_snapshots={"M5": {"atr": 2.0}},
        strategy_snapshot={"M5": {"swings": []}},
        execution_config=config,
    )
    assert missing_swing["success"] is False


def test_smc_adapter_uses_captured_signal_time_snapshot_not_future_mutations():
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(config)
    smc_strategy = SMCStrategy()
    t1 = datetime(2026, 12, 1, 10, 1)

    captured_smc = {
        "M5": {
            "swings": [
                {"index": 2, "timestamp": "2", "swing_high": None, "swing_low": 95.0}
            ]
        }
    }
    captured_ind = {"M5": {"atr": 1.0}}

    sim.queue_signal(
        strategy_id="smc",
        symbol="Volatility 25 Index",
        signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots=captured_ind,
        strategy_snapshot=captured_smc,
    )

    # Mutate original dicts after signal queueing (simulating future SMC updates).
    captured_smc["M5"]["swings"].append(
        {"index": 10, "timestamp": "10", "swing_high": None, "swing_low": 99.0}
    )
    captured_ind["M5"]["atr"] = 5.0

    ev = sim.process_m1_candle(m1_candle(t1, 100.0, 101.0, 99.5, 100.5, spread=0), smc_strategy)
    assert len(ev["opened"]) == 1
    # Must use swing_low=95.0 and atr=1.0 -> SL = 94.9, not 99.0 - 0.5 = 98.5!
    assert ev["opened"][0]["stop_loss"] == pytest.approx(94.9)


def test_generic_execution_works_without_importing_smc_modules():
    code = (
        "import sys\n"
        "from datetime import datetime\n"
        "from app.services.backtesting_execution import BacktestingExecutionSimulator\n"
        "from app.services.backtesting_strategy import BacktestExecutionConfig, BacktestingStrategy\n"
        "class S(BacktestingStrategy):\n"
        "    strategy_id = 'no_smc_exec'\n"
        "    required_timeframes = ('M1',)\n"
        "    required_indicators = {'M1': ()}\n"
        "    def evaluate(self, symbol, ind, st, lc): return {'trade_signal': 'BUY'}\n"
        "    def create_trade_parameters(self, *, signal, entry_price, indicator_snapshots, strategy_snapshot, execution_config):\n"
        "        return {'success': True, 'direction': 'BUY', 'stop_loss': entry_price - 1.0, 'take_profit': entry_price + 2.0}\n"
        "sim = BacktestingExecutionSimulator(BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0))\n"
        "t = datetime(2026, 12, 1, 10, 0)\n"
        "sim.queue_signal(strategy_id='no_smc_exec', symbol='V25', signal_timestamp=t, signal={'trade_signal': 'BUY'}, indicator_snapshots={}, strategy_snapshot=None)\n"
        "ev = sim.process_m1_candle({'timestamp': t, 'open': 100.0, 'high': 101.0, 'low': 99.5, 'close': 100.5, 'spread': 10}, S())\n"
        "assert len(ev['opened']) == 1\n"
        "assert 'app.services.backtesting_smc_strategy' not in sys.modules\n"
        "assert 'app.services.backtesting_smc_engine' not in sys.modules\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


# ==============================
# REPLAY INTEGRATION & DETERMINISM
# ==============================

def test_replay_executes_on_next_m1_keeps_end_signal_pending_and_is_deterministic():
    start = datetime(2026, 12, 1, 10, 0)
    # 16 M1 candles: rsi warms up at candle 14 (closes at 10:15).
    candles = [
        m1_candle(start + timedelta(minutes=i), 100.0 + i, 101.5 + i, 99.5 + i, 101.0 + i, spread=100)
        for i in range(16)
    ]
    # Make candle 15 (10:15 -> 10:16) hit TP or stay open, and emit another BUY at 10:16 (end of data).
    signals = {
        start + timedelta(minutes=14): "BUY",  # Candle 14 (10:14->10:15) -> fills on candle 15 (10:15 open) at 10:16
        start + timedelta(minutes=15): "BUY",  # Candle 15 (10:15->10:16, end of data) -> remains PENDING
    }
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)

    def run_once():
        replay = BacktestingReplay(
            {"M1": candles},
            strategy=FixedParamsStrategy(signals, sl_distance=1.0),
            execution_config=config,
        )
        results = [
            replay.advance(start + timedelta(minutes=i))
            for i in range(1, 17)
        ]
        return results

    r1 = run_once()
    r2 = run_once()

    # At 10:15 (index 14): signal queued, NOT filled on 10:15 candle.
    assert r1[14]["strategy"] == {"success": True, "trade_signal": "BUY"}
    assert r1[14]["execution"]["opened"] == []
    assert len(r1[14]["execution"]["pending"]) == 1

    # At 10:16 (index 15): 10:15 signal fills on next M1 candle (10:15 open = 115.0 + 0.1 = 115.1).
    assert len(r1[15]["execution"]["opened"]) == 1
    assert r1[15]["execution"]["opened"][0]["entry_price"] == pytest.approx(115.1)
    # Signal emitted at 10:16 remains pending (no future candle).
    assert len(r1[15]["execution"]["pending"]) == 1

    # Determinism: identical inputs produce identical execution results.
    assert r1[-1]["execution"] == r2[-1]["execution"]


def test_execution_does_not_alter_strategy_signals_and_strategy_only_callers_work(monkeypatch):
    calls = []

    def fake_smc(symbol, ind, smc, entry_timeframe="M5"):
        calls.append(symbol)
        return {"success": True, "trade_signal": "NO_TRADE"}

    monkeypatch.setattr(smc_strategy_module, "analyze_strategy", fake_smc)

    ready_time = datetime(2026, 12, 10, 0, 0)

    def series(count, step_min):
        dur = timedelta(minutes=step_min)
        first = ready_time - dur * count
        return [
            m1_candle(first + dur * i, 100.0 + i * 0.1, 102.0 + i * 0.1, 98.0 + i * 0.1, 101.0 + i * 0.1, spread=10)
            for i in range(count)
        ]

    data = {
        "M1": series(50, 1),
        "M5": series(50, 5),
        "M15": series(50, 15),
        "H1": series(50, 60),
        "H4": series(50, 240),
    }

    replay_no_exec = BacktestingReplay(data)
    res_no_exec = replay_no_exec.advance(ready_time)
    assert res_no_exec["execution"] is None

    replay_with_exec = BacktestingReplay(
        data,
        execution_config=BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0),
    )
    res_with_exec = replay_with_exec.advance(ready_time)
    assert res_with_exec["strategy"] == res_no_exec["strategy"]
    assert res_with_exec["execution"] is not None


def test_buy_and_sell_sl_tp_are_conservatively_aligned_to_point_size():
    class UnalignedParamsStrategy(FixedParamsStrategy):
        def __init__(self, sl, tp):
            super().__init__({})
            self.sl = sl
            self.tp = tp

        def create_trade_parameters(self, *, signal, entry_price, **kwargs):
            return {
                "success": True,
                "direction": signal["trade_signal"],
                "stop_loss": self.sl,
                "take_profit": self.tp,
            }

    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    t1 = datetime(2026, 12, 1, 10, 1)

    # BUY: SL rounds down (99.1239 -> 99.123), TP rounds up (101.4561 -> 101.457)
    sim_buy = BacktestingExecutionSimulator(config)
    sim_buy.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    ev_buy = sim_buy.process_m1_candle(
        m1_candle(t1, 100.0, 100.5, 99.5, 100.2, spread=0),
        UnalignedParamsStrategy(99.1239, 101.4561),
    )
    assert ev_buy["opened"][0]["stop_loss"] == pytest.approx(99.123)
    assert ev_buy["opened"][0]["take_profit"] == pytest.approx(101.457)

    # SELL: SL rounds up (101.4561 -> 101.457), TP rounds down (98.1239 -> 98.123)
    sim_sell = BacktestingExecutionSimulator(config)
    sim_sell.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "SELL"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    ev_sell = sim_sell.process_m1_candle(
        m1_candle(t1, 100.0, 100.5, 99.5, 99.8, spread=0),
        UnalignedParamsStrategy(101.4561, 98.1239),
    )
    assert ev_sell["opened"][0]["stop_loss"] == pytest.approx(101.457)
    assert ev_sell["opened"][0]["take_profit"] == pytest.approx(98.123)

    # Already-aligned prices remain unchanged
    sim_aligned = BacktestingExecutionSimulator(config)
    sim_aligned.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    ev_aligned = sim_aligned.process_m1_candle(
        m1_candle(t1, 100.0, 100.5, 99.5, 100.2, spread=0),
        UnalignedParamsStrategy(99.123, 101.457),
    )
    assert ev_aligned["opened"][0]["stop_loss"] == 99.123
    assert ev_aligned["opened"][0]["take_profit"] == 101.457

    # Rounding SL down to 0.0 is revalidated and rejected
    sim_zero = BacktestingExecutionSimulator(config)
    sim_zero.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={}, strategy_snapshot=None,
    )
    ev_zero = sim_zero.process_m1_candle(
        m1_candle(t1, 1.0, 1.5, 0.5, 1.2, spread=0),
        UnalignedParamsStrategy(0.0005, 2.0),
    )
    assert ev_zero["opened"] == []
    assert len(ev_zero["rejected"]) == 1
    assert "must be positive" in ev_zero["rejected"][0]["rejection_reason"]


def test_buy_and_sell_entry_price_uses_decimal_arithmetic():
    # Choose values where float arithmetic produces binary representation drift:
    # 100.1 + 37 * 0.001 == 100.13700000000001 in float, but 100.137 with Decimal.
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    t1 = datetime(2026, 12, 1, 10, 1)

    class EntryCaptureStrategy(FixedParamsStrategy):
        def __init__(self):
            super().__init__({})
            self.captured_entry_prices: list[float] = []

        def create_trade_parameters(self, *, signal, entry_price, **kwargs):
            self.captured_entry_prices.append(entry_price)
            direction = signal["trade_signal"]
            if direction == "BUY":
                return {
                    "success": True,
                    "direction": "BUY",
                    "stop_loss": 99.0,
                    "take_profit": 102.0,
                }
            return {
                "success": True,
                "direction": "SELL",
                "stop_loss": 102.0,
                "take_profit": 99.0,
            }

    buy_strategy = EntryCaptureStrategy()
    sim_buy = BacktestingExecutionSimulator(config)
    sim_buy.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )
    ev_buy = sim_buy.process_m1_candle(
        m1_candle(t1, 100.1, 100.5, 99.5, 100.2, spread=37),
        buy_strategy,
    )
    assert buy_strategy.captured_entry_prices == [100.137]
    assert ev_buy["opened"][0]["entry_price"] == 100.137
    assert isinstance(ev_buy["opened"][0]["entry_price"], float)

    sell_strategy = EntryCaptureStrategy()
    sim_sell = BacktestingExecutionSimulator(config)
    sim_sell.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=t1,
        signal={"trade_signal": "SELL"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )
    ev_sell = sim_sell.process_m1_candle(
        m1_candle(t1, 100.1, 100.5, 99.5, 100.0, spread=37),
        sell_strategy,
    )
    assert sell_strategy.captured_entry_prices == [100.1]
    assert ev_sell["opened"][0]["entry_price"] == 100.1
    assert isinstance(ev_sell["opened"][0]["entry_price"], float)


def test_pending_signal_does_not_fill_on_earlier_m1_candle():
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    strategy = FixedParamsStrategy(
        {"success": True, "direction": "BUY", "stop_loss": 99.0, "take_profit": 102.0}
    )

    sig_ts = datetime(2026, 12, 1, 10, 1, 30)
    c_1001 = datetime(2026, 12, 1, 10, 1, 0)
    c_1002 = datetime(2026, 12, 1, 10, 2, 0)

    sim = BacktestingExecutionSimulator(config)
    sim.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=sig_ts,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={"M1": {"ema20": 100.0}},
        strategy_snapshot={"marker": "kept"},
    )

    # 10:01:00 < 10:01:30 -> must remain pending and not execute.
    ev_early = sim.process_m1_candle(
        m1_candle(c_1001, 100.0, 100.5, 99.5, 100.2, spread=0),
        strategy,
    )
    assert ev_early["opened"] == []
    assert ev_early["rejected"] == []
    assert len(sim.pending_entries) == 1

    # 10:02:00 >= 10:01:30 -> fills at 10:02:00 with preserved snapshot.
    ev_fill = sim.process_m1_candle(
        m1_candle(c_1002, 100.3, 100.8, 100.1, 100.6, spread=0),
        strategy,
    )
    assert len(ev_fill["opened"]) == 1
    assert ev_fill["opened"][0]["entry_timestamp"] == c_1002
    assert ev_fill["opened"][0]["entry_price"] == 100.3
    assert ev_fill["opened"][0]["signal_timestamp"] == sig_ts
    assert sim.pending_entries == []


def test_pending_signal_at_exact_candle_open_fills_on_that_candle_and_preserves_fifo():
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    strategy = FixedParamsStrategy(
        {"success": True, "direction": "BUY", "stop_loss": 99.0, "take_profit": 102.0}
    )

    ts_1001_30 = datetime(2026, 12, 1, 10, 1, 30)
    ts_1001_00 = datetime(2026, 12, 1, 10, 1, 0)
    ts_1002_00 = datetime(2026, 12, 1, 10, 2, 0)

    sim = BacktestingExecutionSimulator(config)
    sim.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=ts_1001_30,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )
    sim.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=ts_1001_00,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )

    # At 10:01:00, the 10:01:00 signal fills, while 10:01:30 stays queued.
    ev1 = sim.process_m1_candle(
        m1_candle(ts_1001_00, 100.0, 100.5, 99.5, 100.2, spread=0),
        strategy,
    )
    assert len(ev1["opened"]) == 1
    assert ev1["opened"][0]["signal_timestamp"] == ts_1001_00
    assert ev1["opened"][0]["entry_timestamp"] == ts_1001_00
    assert len(sim.pending_entries) == 1
    assert sim.pending_entries[0]["signal_timestamp"] == ts_1001_30

    # At 10:02:00, the deferred 10:01:30 signal fills.
    ev2 = sim.process_m1_candle(
        m1_candle(ts_1002_00, 100.4, 100.8, 100.1, 100.6, spread=0),
        strategy,
    )
    assert len(ev2["opened"]) == 1
    assert ev2["opened"][0]["signal_timestamp"] == ts_1001_30
    assert ev2["opened"][0]["entry_timestamp"] == ts_1002_00


def test_smc_capture_trade_context_isolates_deferred_and_multiple_signals():
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    smc_strategy = SMCStrategy()
    sim = BacktestingExecutionSimulator(config)

    live_swings_m5 = [
        {"type": "LOW", "price": 95.0, "index": 2, "confirmation_index": 4, "timestamp": "2"}
    ]
    live_strategy_snapshot = {
        "M1": {"swings": [{"type": "LOW", "price": 99.0}], "equal_levels": [{"price": 99.0}] * 100},
        "M5": {"swings": live_swings_m5, "equal_levels": [{"price": 95.0}] * 50},
        "M15": {"swings": []},
        "H1": {"swings": []},
        "H4": {"swings": []},
    }
    live_indicators = {
        "M1": {"atr": 0.2},
        "M5": {"atr": 1.0},
    }
    live_signal = {"trade_signal": "BUY"}

    # Capture Signal 1 at 10:01:30 (will be deferred past 10:01:00).
    sig1, ind1, st1 = smc_strategy.capture_trade_context(
        signal=live_signal,
        indicator_snapshots=live_indicators,
        strategy_snapshot=live_strategy_snapshot,
    )
    assert set(st1.keys()) == {"M5"}
    assert set(st1["M5"].keys()) == {"swings"}
    assert isinstance(st1["M5"]["swings"], tuple)
    assert set(ind1.keys()) == {"M5"}

    ts_deferred = datetime(2026, 12, 1, 10, 1, 30)
    sim.queue_signal(
        strategy_id="smc",
        symbol="Volatility 25 Index",
        signal_timestamp=ts_deferred,
        signal=sig1,
        indicator_snapshots=ind1,
        strategy_snapshot=st1,
        pre_captured=True,
    )

    # Mutate live state in-place before Signal 2 is captured at 10:01:00.
    live_swings_m5[0]["price"] = 99.5
    live_swings_m5.append(
        {"type": "LOW", "price": 98.0, "index": 8, "confirmation_index": 10, "timestamp": "8"}
    )
    live_indicators["M5"]["atr"] = 4.0
    live_signal["trade_signal"] = "SELL"

    sig2, ind2, st2 = smc_strategy.capture_trade_context(
        signal={"trade_signal": "BUY"},
        indicator_snapshots=live_indicators,
        strategy_snapshot=live_strategy_snapshot,
    )
    ts_immediate = datetime(2026, 12, 1, 10, 1, 0)
    sim.queue_signal(
        strategy_id="smc",
        symbol="Volatility 25 Index",
        signal_timestamp=ts_immediate,
        signal=sig2,
        indicator_snapshots=ind2,
        strategy_snapshot=st2,
        pre_captured=True,
    )

    # Mutate live state again after both signals are queued.
    live_swings_m5.clear()
    live_indicators["M5"]["atr"] = 10.0

    # At 10:01:00, Signal 2 fills using latest swing_low=98.0 (index=8) and atr=4.0 -> SL = 97.6.
    ev1 = sim.process_m1_candle(
        m1_candle(ts_immediate, 100.0, 100.5, 99.6, 100.2, spread=0),
        smc_strategy,
    )
    assert len(ev1["opened"]) == 1
    assert ev1["opened"][0]["signal_timestamp"] == ts_immediate
    assert ev1["opened"][0]["stop_loss"] == pytest.approx(97.6)

    # At 10:02:00, deferred Signal 1 fills using its original swing_low=95.0 and atr=1.0 -> SL = 94.9.
    ev2 = sim.process_m1_candle(
        m1_candle(datetime(2026, 12, 1, 10, 2, 0), 100.0, 100.5, 99.6, 100.2, spread=0),
        smc_strategy,
    )
    assert len(ev2["opened"]) == 1
    assert ev2["opened"][0]["signal_timestamp"] == ts_deferred
    assert ev2["opened"][0]["stop_loss"] == pytest.approx(94.9)


def test_pre_captured_multiple_signals_fifo_on_eligible_m1_candle():
    config = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    smc_strategy = SMCStrategy()
    sim = BacktestingExecutionSimulator(config)

    ts_1 = datetime(2026, 12, 1, 10, 1, 10)
    ts_2 = datetime(2026, 12, 1, 10, 1, 30)
    ts_3 = datetime(2026, 12, 1, 10, 1, 50)
    c_1002 = datetime(2026, 12, 1, 10, 2, 0)

    for idx, ts in enumerate((ts_1, ts_2, ts_3), start=1):
        sig, ind, st = smc_strategy.capture_trade_context(
            signal={"trade_signal": "BUY"},
            indicator_snapshots={"M5": {"atr": 1.0}},
            strategy_snapshot={
                "M5": {
                    "swings": [
                        {
                            "type": "LOW",
                            "price": 95.0 + idx * 0.5,
                            "index": idx,
                            "confirmation_index": idx + 2,
                            "timestamp": str(idx),
                        }
                    ]
                }
            },
        )
        queued = sim.queue_signal(
            strategy_id="smc",
            symbol="Volatility 25 Index",
            signal_timestamp=ts,
            signal=sig,
            indicator_snapshots=ind,
            strategy_snapshot=st,
            pre_captured=True,
        )
        assert queued is not None

    # Duplicate signal_timestamp is still rejected.
    assert (
        sim.queue_signal(
            strategy_id="smc",
            symbol="Volatility 25 Index",
            signal_timestamp=ts_1,
            signal={"trade_signal": "BUY"},
            indicator_snapshots={"M5": {"atr": 1.0}},
            strategy_snapshot={"M5": {"swings": ()}},
            pre_captured=True,
        )
        is None
    )

    ev = sim.process_m1_candle(
        m1_candle(c_1002, 100.0, 100.5, 99.6, 100.2, spread=0),
        smc_strategy,
    )
    assert [t["signal_timestamp"] for t in ev["opened"]] == [ts_1, ts_2, ts_3]
    assert [t["trade_id"] for t in ev["opened"]] == ["TRD-0001", "TRD-0002", "TRD-0003"]
    assert [t["stop_loss"] for t in ev["opened"]] == pytest.approx([95.4, 95.9, 96.4])


def test_generic_strategy_capture_trade_context_isolates_nested_mutations():
    class CustomStrategy(BacktestingStrategy):
        strategy_id = "custom_generic_capture"
        required_timeframes = ("M1",)
        required_indicators = {"M1": ("ema20",)}

        def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
            return {"trade_signal": "BUY"}

    strategy = CustomStrategy()
    live_signal = {"trade_signal": "BUY", "meta": {"tags": ["a"]}}
    live_indicators = {"M1": {"ema20": 100.0, "nested": [1, 2]}}
    live_strategy_snapshot = {"M1": {"levels": [{"price": 99.0}]}}

    cap_sig, cap_ind, cap_st = strategy.capture_trade_context(
        signal=live_signal,
        indicator_snapshots=live_indicators,
        strategy_snapshot=live_strategy_snapshot,
    )

    # Mutate all nested containers after capture.
    live_signal["meta"]["tags"].append("b")
    live_indicators["M1"]["nested"].append(3)
    live_strategy_snapshot["M1"]["levels"][0]["price"] = 50.0

    assert cap_sig == {"trade_signal": "BUY", "meta": {"tags": ["a"]}}
    assert cap_ind == {"M1": {"ema20": 100.0, "nested": [1, 2]}}
    assert cap_st == {"M1": {"levels": [{"price": 99.0}]}}
