from datetime import datetime, timedelta

import pytest

from app.services.backtesting_account import BacktestAccountConfig, BacktestSymbolSpec
from app.services.backtesting_ema_flow_execution import EMAFlowExecutionSimulator
from app.services.backtesting_strategy import BacktestExecutionConfig
from app.services.risk_manager import DEFAULT_RISK_CONFIG


def make_simulator():
    spec = BacktestSymbolSpec(
        tick_size=0.001, tick_value=0.001,
        min_volume=0.50, max_volume=400.0,
        volume_step=0.01, commission_per_lot=0.0,
    )
    risk = dict(DEFAULT_RISK_CONFIG)
    risk.update({
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 3.0,
        "max_open_trades": 2,
        "max_trades_per_day": 5,
    })
    account = BacktestAccountConfig(10000.0, spec, risk)
    config = BacktestExecutionConfig(0.001, 2.0)
    return EMAFlowExecutionSimulator(config, account)


def candle(ts, o=100.0, h=100.5, l=99.5, c=100.0, spread=10):
    return {
        "timestamp": ts, "open": o, "high": h,
        "low": l, "close": c, "spread": spread,
    }


def no_swing_signal(sim, ts, direction="BUY"):
    return sim.queue_entry(
        symbol="Volatility 25 Index",
        signal_timestamp=ts,
        signal={
            "direction": direction,
            "exit_mode": "OPPOSITE_CROSSOVER",
            "swing_reference": None,
        },
    )


def test_no_swing_entry_uses_spread_minimum_volume_and_no_sl_tp():
    sim = make_simulator()
    ts = datetime(2026, 12, 1, 10, 5)
    no_swing_signal(sim, ts)

    events = sim.process_m1_candle(candle(ts, spread=20))
    trade = events["opened"][0]

    assert trade["entry_price"] == pytest.approx(100.02)
    assert trade["volume"] == pytest.approx(0.50)
    assert trade["stop_loss"] is None
    assert trade["take_profit"] is None
    assert trade["risk_amount"] is None
    assert trade["estimated_sl_loss"] is None


def test_no_swing_opposite_cross_exits_at_next_m1_open():
    sim = make_simulator()
    t0 = datetime(2026, 12, 1, 10, 5)
    t1 = t0 + timedelta(minutes=1)
    no_swing_signal(sim, t0, direction="SELL")
    trade = sim.process_m1_candle(candle(t0))["opened"][0]

    assert sim.queue_exit(signal_timestamp=t1, trade_id=trade["trade_id"])
    closed = sim.process_m1_candle(
        candle(t1, o=101.0, h=101.5, l=100.8, c=101.2)
    )["closed"][0]

    assert closed["exit_reason"] == "OPPOSITE_EMA_CROSSOVER"
    assert closed["exit_timestamp"] == t1
    assert closed["exit_price"] == pytest.approx(101.01)
    assert not sim.open_trades


def test_swing_trade_uses_swing_sl_two_r_target_and_sl_wins_ambiguous_bar():
    sim = make_simulator()
    t0 = datetime(2026, 12, 1, 10, 5)
    t1 = t0 + timedelta(minutes=1)
    sim.queue_entry(
        symbol="Volatility 25 Index",
        signal_timestamp=t0,
        signal={
            "direction": "BUY",
            "exit_mode": "SWING",
            "swing_reference": {"price": 99.0},
        },
    )
    trade = sim.process_m1_candle(candle(t0))["opened"][0]
    assert trade["stop_loss"] == pytest.approx(99.0)
    assert trade["take_profit"] == pytest.approx(
        trade["entry_price"] + (trade["entry_price"] - 99.0) * 2
    )

    closed = sim.process_m1_candle(
        candle(t1, o=100.0, h=103.0, l=98.0, c=101.0, spread=0)
    )["closed"][0]
    assert closed["exit_reason"] == "STOP_LOSS"
    assert closed["exit_price"] == pytest.approx(99.0)


def test_swing_trade_can_be_closed_by_opposite_crossover():
    sim = make_simulator()
    ts = datetime(2026, 12, 1, 10, 5)
    sim.queue_entry(
        symbol="Volatility 25 Index",
        signal_timestamp=ts,
        signal={
            "direction": "BUY",
            "exit_mode": "SWING",
            "swing_reference": {"price": 99.0},
        },
    )
    sim.process_m1_candle(candle(ts))
    trade_id = sim.open_trades[0]["trade_id"]

    assert sim.queue_exit(
        signal_timestamp=ts + timedelta(minutes=1),
        trade_id=trade_id,
    )

    closed = sim.process_m1_candle(
        candle(
            ts + timedelta(minutes=1),
            o=100.0,
            h=100.5,
            l=99.5,
            c=100.0,
            spread=10,
        )
    )["closed"][0]

    assert closed["exit_reason"] == "OPPOSITE_EMA_CROSSOVER"
