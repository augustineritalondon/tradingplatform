from datetime import datetime, timedelta
import pytest

from app.services.backtesting_account import (
    BacktestAccountConfig,
    BacktestSymbolSpec,
    BacktestingAccountSimulator,
)
from app.services.backtesting_execution import BacktestingExecutionSimulator
from app.services.backtesting_replay import BacktestingReplay
from app.services.backtesting_strategy import (
    BacktestExecutionConfig,
    BacktestingStrategy,
)
from app.services.risk_manager import DEFAULT_RISK_CONFIG


def make_symbol_spec(commission_per_lot: float = 0.0) -> BacktestSymbolSpec:
    return BacktestSymbolSpec(
        tick_size=0.001,
        tick_value=0.001,
        min_volume=0.01,
        max_volume=10.0,
        volume_step=0.01,
        commission_per_lot=commission_per_lot,
    )


def make_m1_candle(
    ts: datetime,
    o: float,
    h: float,
    l: float,
    c: float,
    spread: int = 0,
) -> dict:
    return {
        "timestamp": ts,
        "open": o,
        "high": h,
        "low": l,
        "close": c,
        "tick_volume": 100,
        "spread": spread,
        "real_volume": 100,
    }


class FixedLevelStrategy(BacktestingStrategy):
    strategy_id = "fixed_level_phase4"
    required_timeframes = ("M1",)
    required_indicators = {"M1": ()}
    decision_timeframe = "M1"

    def __init__(self, sl_distance: float, rr: float = 2.0) -> None:
        self.sl_distance = sl_distance
        self.rr = rr

    def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
        return {"trade_signal": "NONE"}

    def create_trade_parameters(
        self,
        *,
        signal,
        entry_price,
        indicator_snapshots,
        strategy_snapshot,
        execution_config,
    ):
        direction = signal.get("trade_signal")
        if direction == "BUY":
            return {
                "success": True,
                "direction": "BUY",
                "stop_loss": entry_price - self.sl_distance,
                "take_profit": entry_price + self.sl_distance * self.rr,
            }
        if direction == "SELL":
            return {
                "success": True,
                "direction": "SELL",
                "stop_loss": entry_price + self.sl_distance,
                "take_profit": entry_price - self.sl_distance * self.rr,
            }
        return {"success": False, "message": "Invalid direction"}


def test_symbol_spec_and_account_config_validation():
    spec = make_symbol_spec(commission_per_lot=2.5)
    assert spec.commission_per_lot == 2.5

    with pytest.raises(ValueError):
        BacktestSymbolSpec(0.0, 0.001, 0.01, 10.0, 0.01)
    with pytest.raises(ValueError):
        BacktestSymbolSpec(0.001, -0.001, 0.01, 10.0, 0.01)
    with pytest.raises(ValueError):
        BacktestSymbolSpec(0.001, 0.001, 0.5, 0.1, 0.01)
    with pytest.raises(ValueError):
        BacktestSymbolSpec(0.001, 0.001, 0.01, 10.0, 0.01, commission_per_lot=-1.0)

    with pytest.raises(ValueError):
        BacktestAccountConfig(0.0, spec, dict(DEFAULT_RISK_CONFIG))
    with pytest.raises(ValueError):
        bad_risk = dict(DEFAULT_RISK_CONFIG, risk_per_trade=2.0)
        BacktestAccountConfig(1000.0, spec, bad_risk)
    with pytest.raises(TypeError):
        BacktestAccountConfig(1000.0, "not_a_spec", dict(DEFAULT_RISK_CONFIG))  # type: ignore[arg-type]


def test_reward_risk_mismatch_and_missing_execution_config_rejected():
    spec = make_symbol_spec()
    acct_cfg = BacktestAccountConfig(1000.0, spec, dict(DEFAULT_RISK_CONFIG))
    exec_cfg_mismatch = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=3.0)

    with pytest.raises(ValueError, match="risk_reward_ratio"):
        BacktestingExecutionSimulator(exec_cfg_mismatch, account_config=acct_cfg)

    t0 = datetime(2026, 12, 1, 10, 0)
    candles = [make_m1_candle(t0, 100.0, 101.0, 99.0, 100.5)]
    with pytest.raises(ValueError, match="execution_config is required"):
        BacktestingReplay(
            {"M1": candles},
            strategy=FixedLevelStrategy(1.0),
            execution_config=None,
            account_config=acct_cfg,
        )


def test_commission_aware_buy_and_sell_position_sizing_and_exact_risk_budget():
    # Balance = 1000.5 -> exact 1% risk_amount = 10.005 (not rounded up to 10.01).
    # tick_size=0.001, tick_value=0.001 => 1.0 price move = $1.00 per lot.
    # sl_distance = 1.0 => loss_per_lot = $1.00.
    # commission_per_lot = $1.00 => total_risk_per_lot = $2.00.
    # raw_volume = 10.005 / 2.00 = 5.0025 -> floored to 0.01 step = 5.00 lots.
    # estimated_sl_loss = 5.00, estimated_commission = 5.00, estimated_risk = 10.00 <= 10.005.
    spec = make_symbol_spec(commission_per_lot=1.0)
    acct_cfg = BacktestAccountConfig(1000.5, spec, dict(DEFAULT_RISK_CONFIG))
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)

    for direction in ("BUY", "SELL"):
        sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)
        t0 = datetime(2026, 12, 1, 10, 0)
        t1 = datetime(2026, 12, 1, 10, 1)
        sim.queue_signal(
            strategy_id="s",
            symbol="V25",
            signal_timestamp=t0,
            signal={"trade_signal": direction},
            indicator_snapshots={},
            strategy_snapshot=None,
        )
        ev = sim.process_m1_candle(
            make_m1_candle(t1, 100.0, 100.5, 99.5, 100.2, spread=0),
            FixedLevelStrategy(1.0),
        )
        assert len(ev["opened"]) == 1
        trade = ev["opened"][0]
        assert trade["volume"] == 5.0
        assert trade["risk_amount"] == pytest.approx(10.005)
        assert trade["estimated_sl_loss"] == pytest.approx(5.0)
        assert trade["estimated_commission"] == pytest.approx(5.0)
        assert trade["estimated_risk"] == pytest.approx(10.0)
        assert trade["estimated_risk"] <= trade["risk_amount"]


def test_volume_step_flooring_max_cap_and_min_volume_rejection():
    spec = BacktestSymbolSpec(
        tick_size=0.001,
        tick_value=0.001,
        min_volume=0.5,
        max_volume=2.0,
        volume_step=0.25,
        commission_per_lot=0.0,
    )
    risk_cfg = dict(DEFAULT_RISK_CONFIG)
    acct = BacktestingAccountSimulator(BacktestAccountConfig(1000.0, spec, risk_cfg))
    acct.on_new_candle(datetime(2026, 12, 1, 10, 0))

    # Risk = $10.0. sl_distance = 1.0 -> raw_volume = 10.0 -> capped at max_volume = 2.0.
    res_cap = acct.evaluate_entry(
        entry_price=100.0, stop_loss=99.0, direction="BUY", open_trades_count=0
    )
    assert res_cap["approved"] is True
    assert res_cap["volume"] == 2.0

    # Risk = $10.0. sl_distance = 12.0 -> raw_volume = 0.8333... -> floored to 0.25 step = 0.75.
    res_floor = acct.evaluate_entry(
        entry_price=100.0, stop_loss=88.0, direction="BUY", open_trades_count=0
    )
    assert res_floor["approved"] is True
    assert res_floor["volume"] == 0.75

    # Risk = $10.0. sl_distance = 25.0 -> raw_volume = 0.4 < min_volume (0.5) -> rejected!
    res_min = acct.evaluate_entry(
        entry_price=100.0, stop_loss=75.0, direction="BUY", open_trades_count=0
    )
    assert res_min["approved"] is False
    assert "Minimum trade volume" in res_min["message"]


def test_commission_adjusted_realized_pnl_and_no_double_deduction():
    spec = make_symbol_spec(commission_per_lot=1.0)
    acct_cfg = BacktestAccountConfig(1000.0, spec, dict(DEFAULT_RISK_CONFIG))
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)

    t0 = datetime(2026, 12, 1, 10, 0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    sim.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=t0,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )
    # Opens at 100.0, SL=99.0, TP=102.0, volume=5.0, commission=5.0.
    # Closes candle at 101.0 -> unrealized gross +5.0 - 5.0 commission = 0.0 -> equity=1000.0.
    ev1 = sim.process_m1_candle(
        make_m1_candle(t1, 100.0, 101.2, 99.5, 101.0, spread=0),
        FixedLevelStrategy(1.0),
    )
    assert len(ev1["opened"]) == 1
    snap1 = sim.snapshot()["account"]
    assert snap1["balance"] == pytest.approx(1000.0)
    assert snap1["unrealized_pnl"] == pytest.approx(0.0)
    assert snap1["equity"] == pytest.approx(1000.0)

    # TP hit at 102.0: gross_pnl = (2.0 / 0.001) * 0.001 * 5.0 = +10.0, commission = 5.0 -> net +5.0.
    ev2 = sim.process_m1_candle(
        make_m1_candle(t2, 101.0, 102.5, 100.8, 102.0, spread=0),
        FixedLevelStrategy(1.0),
    )
    assert len(ev2["closed"]) == 1
    closed = ev2["closed"][0]
    assert closed["gross_pnl"] == pytest.approx(10.0)
    assert closed["commission"] == pytest.approx(5.0)
    assert closed["realized_pnl"] == pytest.approx(5.0)

    snap2 = sim.snapshot()["account"]
    assert snap2["balance"] == pytest.approx(1005.0)
    assert snap2["equity"] == pytest.approx(1005.0)
    assert snap2["unrealized_pnl"] == pytest.approx(0.0)


def test_buy_and_sell_mark_to_market_drawdown_and_recovery():
    spec = make_symbol_spec(commission_per_lot=0.0)
    acct_cfg = BacktestAccountConfig(1000.0, spec, dict(DEFAULT_RISK_CONFIG))
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)

    # SELL mark-to-market uses Ask close (Bid close + spread_price).
    sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)
    t0 = datetime(2026, 12, 1, 10, 0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)
    t3 = datetime(2026, 12, 1, 10, 3)

    sim.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=t0,
        signal={"trade_signal": "SELL"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )
    # Entry at Bid open = 100.0, SL=102.0, TP=96.0, sl_distance=2.0 -> volume=5.0.
    # Bid close = 101.0, spread = 500 points (0.50) -> Ask close = 101.5 -> unrealized = (100 - 101.5)*5 = -7.5.
    sim.process_m1_candle(
        make_m1_candle(t1, 100.0, 101.2, 99.8, 101.0, spread=500),
        FixedLevelStrategy(2.0),
    )
    snap1 = sim.snapshot()["account"]
    assert snap1["unrealized_pnl"] == pytest.approx(-7.5)
    assert snap1["equity"] == pytest.approx(992.5)
    assert snap1["current_drawdown"] == pytest.approx(7.5)
    assert snap1["max_drawdown"] == pytest.approx(7.5)
    assert snap1["max_drawdown_pct"] == pytest.approx(0.75)

    # Next candle recovers: Bid close = 98.0, spread = 0 -> Ask close = 98.0 -> unrealized = +10.0 -> equity = 1010.0.
    sim.process_m1_candle(
        make_m1_candle(t2, 101.0, 101.0, 97.5, 98.0, spread=0),
        FixedLevelStrategy(2.0),
    )
    snap2 = sim.snapshot()["account"]
    assert snap2["equity"] == pytest.approx(1010.0)
    assert snap2["peak_equity"] == pytest.approx(1010.0)
    assert snap2["current_drawdown"] == pytest.approx(0.0)
    assert snap2["max_drawdown"] == pytest.approx(7.5)

    # Next candle closes at TP=96.0 -> realized_pnl = +20.0 -> balance=1020.0.
    sim.process_m1_candle(
        make_m1_candle(t3, 98.0, 98.5, 95.5, 96.0, spread=0),
        FixedLevelStrategy(2.0),
    )
    snap3 = sim.snapshot()["account"]
    assert snap3["balance"] == pytest.approx(1020.0)
    assert snap3["equity"] == pytest.approx(1020.0)
    assert snap3["max_drawdown"] == pytest.approx(7.5)


def test_daily_equity_rollover_floating_loss_and_trade_limits():
    spec = make_symbol_spec(commission_per_lot=0.0)
    risk_cfg = {
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 3.0,
        "max_open_trades": 2,
        "max_trades_per_day": 3,
    }
    acct_cfg = BacktestAccountConfig(1000.0, spec, risk_cfg)
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)
    strategy = FixedLevelStrategy(1.0)

    day1_t0 = datetime(2026, 12, 1, 23, 50)
    day1_t1 = datetime(2026, 12, 1, 23, 51)
    day1_t2 = datetime(2026, 12, 1, 23, 52)
    day1_t3 = datetime(2026, 12, 1, 23, 53)
    day2_t0 = datetime(2026, 12, 2, 0, 0)
    day2_t1 = datetime(2026, 12, 2, 0, 1)

    # Trade 1 opens on Day 1: BUY at 100.0, SL=95.0 (use sl_distance=5.0? wait strategy has 1.0, let's use 10.0)
    # With sl_distance=0.25 -> volume = 40.0? max_volume=10.0, so with sl_distance=0.5 -> volume=10.0 (max_volume)
    # Wait: if sl_distance=1.0 -> volume=10.0. If Bid drops to 97.0 (with SL=96.0 -> sl_distance=4.0 -> volume=2.5).
    # Let's use sl_distance=1.0? No, if Bid drops 3.0 without hitting SL, sl_distance must be > 3.0, e.g. 4.0 -> volume=2.5 -> -3.0 drop = -$7.5 (-0.75%).
    # To reach >= 3% daily loss ($30) without hitting SL, use risk_per_trade=1.0, sl_distance=0.5? No, SL would hit first unless we have 2 open trades or large enough SL?
    # Wait: 1 trade can lose at most 1% at SL, so 2 open trades * 1% = 2%, OR we can have 3% loss after 3 losing trades, OR 1 trade with balance=1000, risk_per_trade=1%, wait: if 1 trade risks 1% ($10), how can floating loss be 3%? Only if 3 trades or gap or previous closed loss + floating loss!
    # Let's do: Trade 1 closes at SL (-$10, -1%), Trade 2 closes at SL (-$10, -1%), Trade 3 floats at -$10 (-1%) => total daily loss = 3.0% while Trade 3 is still open!
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=day1_t0,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(make_m1_candle(day1_t1, 100.0, 100.5, 98.5, 99.0), strategy)
    # Trade 1 opened at 100.0, SL=99.0, low=98.5 -> closed on same candle at SL (-$10.0 -> balance=990.0).
    assert sim.snapshot()["account"]["balance"] == pytest.approx(990.0)

    # Trade 2 opens and hits SL (-$9.90 -> balance=980.10).
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=day1_t1,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(make_m1_candle(day1_t2, 100.0, 100.5, 98.5, 99.0), strategy)
    assert sim.snapshot()["account"]["balance"] == pytest.approx(980.10)

    # Trade 3 opens at 100.0 (volume=9.80, SL=99.0) and floats down to 98.9? No, SL=99.0 would close it.
    # Let's float Trade 3 to 99.01 -> unrealized = -0.99 * 9.80 = -9.702. Total daily loss = 19.90 + 9.702 = 29.602 (<30).
    # Instead, let's use sl_distance=2.0 on Trade 3? Strategy is fixed, so let's pass FixedLevelStrategy(2.0) for Trade 3?
    # Even simpler: with 1.0% risk and max_daily_loss=1.5%, Trade 1 loses 1% (-$10) and Trade 2 floats -$6 -> 1.6% >= 1.5%!
    # Let's test both: here trades_today is already 2; let's open Trade 3 (now trades_today == 3 == max_trades_per_day),
    # then Day 1 Trade 4 is rejected by max_trades_per_day, and on Day 2 rollover trades_today resets to 0!
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=day1_t2,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(make_m1_candle(day1_t3, 100.0, 100.5, 99.5, 100.2), strategy)
    assert sim.snapshot()["account"]["trades_today"] == 3

    # Trade 4 on same day rejected by max_trades_per_day.
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=day1_t3,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    ev_rej = sim.process_m1_candle(
        make_m1_candle(datetime(2026, 12, 1, 23, 54), 100.0, 100.5, 99.5, 100.2),
        strategy,
    )
    assert len(ev_rej["rejected"]) == 1
    assert "Maximum daily trade count" in ev_rej["rejected"][0]["rejection_reason"]

    # Day 2 rollover: overnight open Trade 3 remains open, trades_today resets to 0, day_start_equity = equity.
    sim.process_m1_candle(make_m1_candle(day2_t0, 100.2, 100.5, 99.8, 100.3), strategy)
    snap_d2 = sim.snapshot()["account"]
    assert snap_d2["current_day"] == day2_t0.date()
    assert snap_d2["trades_today"] == 0
    assert len(sim.open_trades) == 1

    # New entry on Day 2 succeeds.
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=day2_t0,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    ev_d2 = sim.process_m1_candle(make_m1_candle(day2_t1, 100.3, 100.6, 99.9, 100.4), strategy)
    assert len(ev_d2["opened"]) == 1
    assert len(sim.open_trades) == 2

    # 3rd concurrent open trade rejected by max_open_trades = 2.
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=day2_t1,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    ev_max_open = sim.process_m1_candle(
        make_m1_candle(datetime(2026, 12, 2, 0, 2), 100.4, 100.7, 100.0, 100.5),
        strategy,
    )
    assert len(ev_max_open["rejected"]) == 1
    assert "Maximum open trades" in ev_max_open["rejected"][0]["rejection_reason"]


def test_floating_loss_triggers_daily_loss_limit():
    spec = make_symbol_spec(commission_per_lot=0.0)
    risk_cfg = {
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 1.5,
        "max_open_trades": 3,
        "max_trades_per_day": 5,
    }
    acct_cfg = BacktestAccountConfig(1000.0, spec, risk_cfg)
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)
    strategy = FixedLevelStrategy(2.0)

    t0 = datetime(2026, 12, 1, 10, 0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)
    t3 = datetime(2026, 12, 1, 10, 3)

    # Trade 1 closes at SL (-$10.0 -> -1.0%).
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t0,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(make_m1_candle(t1, 100.0, 100.2, 97.5, 98.0), strategy)

    # Trade 2 opens (volume=4.95, SL=98.0) and floats at 98.5 (-1.5 * 4.95 = -$7.425).
    # Total daily loss = 10.0 + 7.425 = 17.425 -> 1.7425% >= 1.5%.
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(make_m1_candle(t2, 100.0, 100.2, 98.2, 98.5), strategy)
    assert sim.snapshot()["account"]["daily_loss_percentage"] >= 1.5

    # Trade 3 is rejected due to floating daily loss limit.
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t2,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    ev = sim.process_m1_candle(make_m1_candle(t3, 98.5, 99.0, 98.2, 98.8), strategy)
    assert len(ev["rejected"]) == 1
    assert "Maximum daily loss limit" in ev["rejected"][0]["rejection_reason"]


def test_performance_summary_zero_all_winners_and_mixed():
    spec = make_symbol_spec(commission_per_lot=0.0)
    acct_cfg = BacktestAccountConfig(1000.0, spec, dict(DEFAULT_RISK_CONFIG))
    acct = BacktestingAccountSimulator(acct_cfg)

    empty = acct.get_performance_summary()
    assert empty["total_trades"] == 0
    assert empty["win_rate"] == 0.0
    assert empty["profit_factor"] == 0.0
    assert empty["net_profit"] == 0.0
    assert empty["total_return_pct"] == 0.0

    # All winners -> profit_factor is None
    acct.record_trade_close(
        {"direction": "BUY", "entry_price": 100.0, "exit_price": 102.0, "volume": 5.0}
    )
    winners = acct.get_performance_summary()
    assert winners["total_trades"] == 1
    assert winners["winning_trades"] == 1
    assert winners["losing_trades"] == 0
    assert winners["win_rate"] == 100.0
    assert winners["gross_profit"] == pytest.approx(10.0)
    assert winners["gross_loss"] == 0.0
    assert winners["profit_factor"] is None

    # Add a loser -> profit_factor = 10.0 / 5.0 = 2.0
    acct.record_trade_close(
        {"direction": "BUY", "entry_price": 100.0, "exit_price": 99.0, "volume": 5.0}
    )
    mixed = acct.get_performance_summary()
    assert mixed["total_trades"] == 2
    assert mixed["win_rate"] == pytest.approx(50.0)
    assert mixed["gross_profit"] == pytest.approx(10.0)
    assert mixed["gross_loss"] == pytest.approx(5.0)
    assert mixed["profit_factor"] == pytest.approx(2.0)
    assert mixed["net_profit"] == pytest.approx(5.0)
    assert mixed["total_return_pct"] == pytest.approx(0.5)


def test_deterministic_replay_with_account_and_phase3_compatibility():
    class ScriptedReplayStrategy(FixedLevelStrategy):
        strategy_id = "scripted_phase4"

        def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
            ts = latest_closed["M1"]["timestamp"]
            if ts.minute == 0:
                return {"trade_signal": "BUY"}
            return {"trade_signal": "NONE"}

    t0 = datetime(2026, 12, 1, 10, 0)
    candles = [
        make_m1_candle(t0, 100.0, 100.5, 99.5, 100.2, spread=10),
        make_m1_candle(t0 + timedelta(minutes=1), 100.2, 101.0, 99.8, 100.8, spread=10),
        make_m1_candle(t0 + timedelta(minutes=2), 100.8, 102.6, 100.5, 102.4, spread=10),
    ]
    decision_times = [
        t0 + timedelta(minutes=1),
        t0 + timedelta(minutes=2),
        t0 + timedelta(minutes=3),
    ]

    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    spec = make_symbol_spec(commission_per_lot=1.0)
    acct_cfg = BacktestAccountConfig(1000.0, spec, dict(DEFAULT_RISK_CONFIG))

    # Phase 3 compatibility: account_config=None
    replay_p3 = BacktestingReplay(
        {"M1": candles},
        strategy=ScriptedReplayStrategy(1.0),
        execution_config=exec_cfg,
        account_config=None,
    )
    for dt in decision_times:
        step = replay_p3.advance(dt)
        assert step["account"] is None
    assert replay_p3.get_performance_summary() is None
    assert "volume" not in replay_p3.execution.snapshot()["closed_trades"][0]

    # Phase 4 deterministic replay
    results = []
    for _ in range(2):
        replay_p4 = BacktestingReplay(
            {"M1": candles},
            strategy=ScriptedReplayStrategy(1.0),
            execution_config=exec_cfg,
            account_config=acct_cfg,
        )
        steps = [replay_p4.advance(dt) for dt in decision_times]
        results.append((steps[-1]["account"], replay_p4.get_performance_summary()))

    assert results[0] == results[1]
    summary = results[0][1]
    assert summary is not None
    assert summary["total_trades"] == 1
    assert summary["winning_trades"] == 1
    assert summary["net_profit"] > 0


def test_overnight_opening_gap_reaching_daily_loss_rejects_pending_entry():
    # risk_per_trade=1.0%, max_daily_loss=1.5%, initial_balance=1000.0
    # Open a BUY at 100.0 with SL=98.0 (volume=5.0) at end of Day 1.
    # Day 1 closes at 100.0 (equity=1000.0).
    # Signal is queued at Day 1 close for Day 2 open.
    # Day 2 opens with a gap down to 96.0 (gapping through SL=98.0 -> -20.0 / -2.0% >= 1.5%).
    # Opening mark-to-market must reflect the gap BEFORE evaluating the pending entry,
    # rejecting the pending entry while still closing Trade 1 at the gap open (96.0).
    spec = make_symbol_spec(commission_per_lot=0.0)
    risk_cfg = {
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 1.5,
        "max_open_trades": 3,
        "max_trades_per_day": 5,
    }
    acct_cfg = BacktestAccountConfig(1000.0, spec, risk_cfg)
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)
    strategy = FixedLevelStrategy(2.0)

    day1_t0 = datetime(2026, 12, 1, 23, 58)
    day1_t1 = datetime(2026, 12, 1, 23, 59)
    day2_t0 = datetime(2026, 12, 2, 0, 0)

    sim.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=day1_t0,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )
    ev1 = sim.process_m1_candle(
        make_m1_candle(day1_t1, 100.0, 100.2, 99.8, 100.0, spread=0),
        strategy,
    )
    assert len(ev1["opened"]) == 1
    assert sim.snapshot()["account"]["equity"] == pytest.approx(1000.0)

    # Queue a new signal before Day 2 open.
    sim.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=day1_t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )

    # Day 2 opens at 96.0 (gap down of 4.0 * 5.0 = -$20.0 => 2.0% >= 1.5%).
    ev2 = sim.process_m1_candle(
        make_m1_candle(day2_t0, 96.0, 96.5, 95.8, 96.2, spread=0),
        strategy,
    )
    assert ev2["opened"] == []
    assert len(ev2["rejected"]) == 1
    assert "Maximum daily loss limit" in ev2["rejected"][0]["rejection_reason"]
    assert len(ev2["closed"]) == 1
    assert ev2["closed"][0]["exit_reason"] == "STOP_LOSS"
    assert ev2["closed"][0]["exit_price"] == pytest.approx(96.0)
    assert sim.snapshot()["account"]["balance"] == pytest.approx(980.0)


def test_overnight_opening_gap_below_daily_loss_allows_pending_entry():
    # Same setup, but Day 2 opens at 98.5 (unrealized loss = -1.5 * 5.0 = -$7.50 => 0.75% < 1.5%).
    # Pending entry must be allowed to open at 98.5.
    spec = make_symbol_spec(commission_per_lot=0.0)
    risk_cfg = {
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 1.5,
        "max_open_trades": 3,
        "max_trades_per_day": 5,
    }
    acct_cfg = BacktestAccountConfig(1000.0, spec, risk_cfg)
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)
    strategy = FixedLevelStrategy(2.0)

    day1_t0 = datetime(2026, 12, 1, 23, 58)
    day1_t1 = datetime(2026, 12, 1, 23, 59)
    day2_t0 = datetime(2026, 12, 2, 0, 0)

    sim.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=day1_t0,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )
    sim.process_m1_candle(
        make_m1_candle(day1_t1, 100.0, 100.2, 99.8, 100.0, spread=0),
        strategy,
    )

    sim.queue_signal(
        strategy_id="s",
        symbol="V25",
        signal_timestamp=day1_t1,
        signal={"trade_signal": "BUY"},
        indicator_snapshots={},
        strategy_snapshot=None,
    )

    ev2 = sim.process_m1_candle(
        make_m1_candle(day2_t0, 98.5, 99.0, 98.2, 98.8, spread=0),
        strategy,
    )
    assert len(ev2["opened"]) == 1
    assert ev2["rejected"] == []
    assert ev2["closed"] == []
    assert len(sim.open_trades) == 2


def test_gap_through_tp_closes_before_max_open_trades_check():
    spec = make_symbol_spec(commission_per_lot=0.0)
    risk_cfg = {
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 3.0,
        "max_open_trades": 1,
        "max_trades_per_day": 5,
    }
    acct_cfg = BacktestAccountConfig(1000.0, spec, risk_cfg)
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)
    strategy = FixedLevelStrategy(2.0)

    t0 = datetime(2026, 12, 1, 10, 0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    # Trade 1 opens at 100.0 (SL=98.0, TP=104.0, volume=5.0).
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t0,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(make_m1_candle(t1, 100.0, 100.5, 99.5, 100.2), strategy)
    assert len(sim.open_trades) == 1

    # Queue Trade 2, then next candle gaps through TP (open=105.0 >= 104.0).
    # Trade 1 must close at 105.0 (+25.0 -> balance=1025.0) before Trade 2 is checked
    # against max_open_trades=1, so Trade 2 opens with balance=1025.0.
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    ev2 = sim.process_m1_candle(make_m1_candle(t2, 105.0, 105.5, 104.8, 105.2), strategy)
    assert len(ev2["closed"]) == 1
    assert ev2["closed"][0]["exit_reason"] == "TAKE_PROFIT"
    assert ev2["closed"][0]["exit_price"] == pytest.approx(105.0)
    assert len(ev2["opened"]) == 1
    assert ev2["rejected"] == []
    assert ev2["opened"][0]["risk_amount"] == pytest.approx(10.25)


def test_gap_through_sl_realises_loss_before_pending_entry_risk_sizing():
    spec = make_symbol_spec(commission_per_lot=0.0)
    risk_cfg = {
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 3.0,
        "max_open_trades": 1,
        "max_trades_per_day": 5,
    }
    acct_cfg = BacktestAccountConfig(1000.0, spec, risk_cfg)
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)
    strategy = FixedLevelStrategy(2.0)

    t0 = datetime(2026, 12, 1, 10, 0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    # Trade 1 opens at 100.0 (SL=98.0, TP=104.0, volume=5.0).
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t0,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(make_m1_candle(t1, 100.0, 100.5, 99.5, 100.2), strategy)

    # Queue Trade 2, then next candle gaps down to 96.0 (SL loss = -20.0 => 2.0% < 3.0%).
    # Trade 1 must close and realise -20.0 (balance=980.0) before Trade 2 sizes its risk (9.80).
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    ev2 = sim.process_m1_candle(make_m1_candle(t2, 96.0, 96.5, 95.8, 96.2), strategy)
    assert len(ev2["closed"]) == 1
    assert ev2["closed"][0]["exit_reason"] == "STOP_LOSS"
    assert ev2["closed"][0]["realized_pnl"] == pytest.approx(-20.0)
    assert len(ev2["opened"]) == 1
    assert ev2["opened"][0]["risk_amount"] == pytest.approx(9.80)


def test_intrabar_tp_hit_does_not_count_as_opening_gap_exit():
    spec = make_symbol_spec(commission_per_lot=0.0)
    risk_cfg = {
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 3.0,
        "max_open_trades": 1,
        "max_trades_per_day": 5,
    }
    acct_cfg = BacktestAccountConfig(1000.0, spec, risk_cfg)
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    sim = BacktestingExecutionSimulator(exec_cfg, account_config=acct_cfg)
    strategy = FixedLevelStrategy(2.0)

    t0 = datetime(2026, 12, 1, 10, 0)
    t1 = datetime(2026, 12, 1, 10, 1)
    t2 = datetime(2026, 12, 1, 10, 2)

    # Trade 1 opens at 100.0 (SL=98.0, TP=104.0).
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t0,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    sim.process_m1_candle(make_m1_candle(t1, 100.0, 100.5, 99.5, 100.2), strategy)

    # Candle opens at 100.5 (NOT a gap through TP=104.0) and later hits high=105.0.
    # Because high/low must NOT be used at the open, Trade 1 is still open when Trade 2
    # is checked against max_open_trades=1 -> Trade 2 is rejected, then Trade 1 closes intrabar at TP=104.0.
    sim.queue_signal(
        strategy_id="s", symbol="V25", signal_timestamp=t1,
        signal={"trade_signal": "BUY"}, indicator_snapshots={}, strategy_snapshot=None,
    )
    ev2 = sim.process_m1_candle(make_m1_candle(t2, 100.5, 105.0, 100.2, 104.5), strategy)
    assert ev2["opened"] == []
    assert len(ev2["rejected"]) == 1
    assert "Maximum open trades" in ev2["rejected"][0]["rejection_reason"]
    assert len(ev2["closed"]) == 1
    assert ev2["closed"][0]["exit_reason"] == "TAKE_PROFIT"
    assert ev2["closed"][0]["exit_price"] == pytest.approx(104.0)


def test_no_sl_entry_uses_broker_minimum_without_inventing_risk():
    spec = make_symbol_spec(commission_per_lot=2.0)
    account = BacktestingAccountSimulator(
        BacktestAccountConfig(1000.0, spec, dict(DEFAULT_RISK_CONFIG))
    )
    account.on_new_candle(datetime(2026, 12, 1, 10, 0))

    result = account.evaluate_no_sl_entry(
        direction="BUY",
        open_trades_count=0,
    )

    assert result["approved"] is True
    assert result["volume"] == spec.min_volume
    assert result["sizing_mode"] == "NO_SL_FIXED_LOT"
    assert result["estimated_commission"] == pytest.approx(
        spec.commission_per_lot * spec.min_volume
    )
    assert "risk_amount" not in result
    assert "estimated_sl_loss" not in result
    assert "estimated_risk" not in result


def test_no_sl_entry_validates_fixed_volume_and_direction():
    spec = make_symbol_spec()
    account = BacktestingAccountSimulator(
        BacktestAccountConfig(1000.0, spec, dict(DEFAULT_RISK_CONFIG))
    )
    account.on_new_candle(datetime(2026, 12, 1, 10, 0))

    invalid_volume = account.evaluate_no_sl_entry(
        direction="BUY",
        open_trades_count=0,
        fixed_volume=0.001,
    )
    invalid_direction = account.evaluate_no_sl_entry(
        direction="HOLD",
        open_trades_count=0,
    )

    assert invalid_volume["approved"] is False
    assert invalid_direction["approved"] is False


def test_no_sl_entry_respects_daily_trade_limits():
    risk_config = dict(DEFAULT_RISK_CONFIG, max_trades_per_day=1)
    account = BacktestingAccountSimulator(
        BacktestAccountConfig(1000.0, make_symbol_spec(), risk_config)
    )
    account.on_new_candle(datetime(2026, 12, 1, 10, 0))

    first = account.evaluate_no_sl_entry(
        direction="BUY",
        open_trades_count=0,
    )
    assert first["approved"] is True

    account.record_trade_open()

    second = account.evaluate_no_sl_entry(
        direction="SELL",
        open_trades_count=0,
    )
    assert second["approved"] is False
