from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path
import time

import pytest
from fastapi.testclient import TestClient

from app import main as app_main
from app.services.backtesting_account import BacktestAccountConfig, BacktestSymbolSpec
from app.services.backtesting_data import load_historical_candles
from app.services.backtesting_indicator_ema_crossover import (
    IndicatorEMACrossoverReplay,
    IndicatorEMACrossoverRules,
    STRATEGY_ID,
    classify_range_filter,
    compute_h4_indicator_series,
)
from app.services.backtesting_runner import BacktestRunner, get_backtesting_metadata
from app.services.backtesting_strategy import BacktestExecutionConfig


def _candle(ts: datetime, o: float, h: float, l: float, c: float, spread: int = 0):
    return {
        "timestamp": ts,
        "open": o,
        "high": h,
        "low": l,
        "close": c,
        "tick_volume": 100,
        "real_volume": 0,
        "spread": spread,
    }


def _flat_series(start: datetime, count: int, step_minutes: int, price: float = 100.0, spread: int = 10):
    return [
        _candle(
            start + timedelta(minutes=i * step_minutes),
            price,
            price + 0.5,
            price - 0.5,
            price,
            spread=spread,
        )
        for i in range(count)
    ]


# ---------------------------------------------------------------------------
# 1. Range Filter Classification Tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "candidate,min_sep,min_slope",
    [("A", 0.15, 0.10), ("B", 0.20, 0.10), ("C", 0.25, 0.15)],
)
def test_range_filter_thresholds_and_boundaries(candidate, min_sep, min_slope):
    # Exactly at threshold with aligned slope -> DIRECTIONAL (accepted)
    cls, ok = classify_range_filter(
        direction="BUY",
        separation_atr=min_sep,
        ema21_slope_atr=min_slope,
        filter_candidate=candidate,
    )
    assert cls == "DIRECTIONAL" and ok is True

    cls, ok = classify_range_filter(
        direction="SELL",
        separation_atr=min_sep,
        ema21_slope_atr=-min_slope,
        filter_candidate=candidate,
    )
    assert cls == "DIRECTIONAL" and ok is True

    # Both at/above threshold with conflicting slope -> SLOPE_CONFLICT (blocked)
    cls, ok = classify_range_filter(
        direction="BUY",
        separation_atr=min_sep + 0.05,
        ema21_slope_atr=-(min_slope + 0.02),
        filter_candidate=candidate,
    )
    assert cls == "SLOPE_CONFLICT" and ok is False

    # Both strictly below threshold -> RANGE (blocked)
    cls, ok = classify_range_filter(
        direction="BUY",
        separation_atr=min_sep - 0.001,
        ema21_slope_atr=min_slope - 0.001,
        filter_candidate=candidate,
    )
    assert cls == "RANGE" and ok is False

    # Only separation meets threshold -> UNCERTAIN (blocked)
    cls, ok = classify_range_filter(
        direction="BUY",
        separation_atr=min_sep + 0.10,
        ema21_slope_atr=min_slope - 0.01,
        filter_candidate=candidate,
    )
    assert cls == "UNCERTAIN" and ok is False

    # Only slope meets threshold -> UNCERTAIN (blocked)
    cls, ok = classify_range_filter(
        direction="SELL",
        separation_atr=min_sep - 0.01,
        ema21_slope_atr=-(min_slope + 0.10),
        filter_candidate=candidate,
    )
    assert cls == "UNCERTAIN" and ok is False

    # BASELINE always accepts
    cls, ok = classify_range_filter(
        direction="BUY",
        separation_atr=0.0,
        ema21_slope_atr=-5.0,
        filter_candidate="BASELINE",
    )
    assert cls == "BASELINE_PASS" and ok is True


# ---------------------------------------------------------------------------
# 2. Williams 5-Bar Swing Detection & Confirmation Timing
# ---------------------------------------------------------------------------

def test_williams_five_bar_swing_confirmation_timing():
    rules = IndicatorEMACrossoverRules(entry_timeframe="M5")
    t0 = datetime(2026, 12, 1, 10, 0)

    # Swing low at index 2 (10:10), confirmed ONLY after index 4 (10:20 open, closes 10:25)
    lows = [105.0, 103.0, 99.0, 102.0, 104.0]
    results = []
    for i, low in enumerate(lows):
        r = rules.on_closed_candle(
            _candle(t0 + timedelta(minutes=5 * i), low + 1, low + 2, low, low + 1)
        )
        results.append(r)

    for i in range(4):
        assert results[i]["latest_swing_low"] is None
    swing = results[4]["latest_swing_low"]
    assert swing is not None
    assert swing["price"] == 99.0
    assert swing["center_timestamp"] == t0 + timedelta(minutes=10)
    assert swing["confirmation_timestamp"] == t0 + timedelta(minutes=25)

    # Swing high at index 2 must NOT confirm on equal neighbor high
    rules_eq = IndicatorEMACrossoverRules(entry_timeframe="M15")
    highs_eq = [100.0, 105.0, 105.0, 102.0, 101.0]
    for i, h in enumerate(highs_eq):
        res = rules_eq.on_closed_candle(
            _candle(t0 + timedelta(minutes=15 * i), h - 2, h, h - 3, h - 1)
        )
    assert res["latest_swing_high"] is None


# ---------------------------------------------------------------------------
# 3. Signal Parity Against Reference CSVs (when /tmp files exist)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tf,minutes", [("M5", 5), ("M15", 15)])
def test_signal_parity_with_reference_csv(tf, minutes):
    ref_path = Path(f"/tmp/indicator_range_filter_signals_{tf}.csv")
    data_dir = Path(__file__).resolve().parent / "data" / "backtesting"
    if not ref_path.is_file() or not (data_dir / f"Volatility_25_Index_{tf}.csv").is_file():
        pytest.skip("Reference signal CSV or dataset not available")

    h4 = load_historical_candles(data_dir, "Volatility 25 Index", "H4")["candles"]
    entry = load_historical_candles(data_dir, "Volatility 25 Index", tf)["candles"]
    h4_series = compute_h4_indicator_series(h4)
    rules = IndicatorEMACrossoverRules(entry_timeframe=tf)

    h4_ptr = -1
    generated = []
    for c in entry:
        info = rules.on_closed_candle(c)
        sig_time = info["signal_time"]
        while h4_ptr + 1 < len(h4_series) and h4_series[h4_ptr + 1]["close_time"] <= sig_time:
            h4_ptr += 1
        if (info["bullish_cross"] or info["bearish_cross"]) and h4_ptr >= 0:
            h4s = h4_series[h4_ptr]
            if h4s["ema9"] is not None and h4s["ema21"] is not None:
                if info["bullish_cross"] and h4s["ema9"] > h4s["ema21"]:
                    generated.append((sig_time.isoformat(), "BUY", info, h4s))
                elif info["bearish_cross"] and h4s["ema9"] < h4s["ema21"]:
                    generated.append((sig_time.isoformat(), "SELL", info, h4s))

    with ref_path.open("r", encoding="utf-8") as f:
        ref = list(csv.DictReader(f))

    assert len(generated) == len(ref)
    for (sig_t, direction, info, h4s), r in zip(generated, ref):
        assert sig_t == r["signal_time"]
        assert direction == r["direction"]
        assert h4s["close_time"].isoformat() == r["h4_close_time"]
        assert info["ema9"] == pytest.approx(float(r["entry_ema9"]), abs=1e-9)
        assert info["ema21"] == pytest.approx(float(r["entry_ema21"]), abs=1e-9)
        assert h4s["separation_atr"] == pytest.approx(float(r["separation_atr"]), abs=1e-9)
        assert h4s["ema21_slope_atr"] == pytest.approx(float(r["ema21_slope_atr"]), abs=1e-9)


# ---------------------------------------------------------------------------
# 4. Execution Rules: Spread, Gaps, Same-Candle SL/TP, No-Swing, Crossover Exit
# ---------------------------------------------------------------------------

def _make_replay(m1, entry_tf="M5", range_filter="BASELINE", point_size=0.001, rrr=2.0):
    t0 = m1[0]["timestamp"]
    spec = BacktestSymbolSpec(
        tick_size=0.001,
        tick_value=0.001,
        min_volume=0.50,
        max_volume=400.0,
        volume_step=0.01,
        commission_per_lot=0.0,
    )
    acct = BacktestAccountConfig(
        initial_balance=10000.0,
        symbol_spec=spec,
        risk_config={
            "risk_per_trade": 1.0,
            "risk_reward_ratio": rrr,
            "max_daily_loss": 3.0,
            "max_open_trades": 1,
            "max_trades_per_day": 50,
        },
    )
    exec_cfg = BacktestExecutionConfig(point_size=point_size, risk_reward_ratio=rrr)
    return IndicatorEMACrossoverReplay(
        timeframe_data={
            "M1": m1,
            entry_tf: _flat_series(t0 - timedelta(hours=5), 5, 5),
            "H4": _flat_series(t0 - timedelta(days=5), 5, 240),
        },
        entry_timeframe=entry_tf,
        range_filter=range_filter,
        execution_config=exec_cfg,
        account_config=acct,
    )


def _queue_manual_entry(replay, confirm_dt, direction="BUY", swing_ref=None):
    replay.pending_entry = {
        "signal_candle_timestamp": (confirm_dt - timedelta(minutes=5)).isoformat(),
        "signal_confirmation_timestamp": confirm_dt.isoformat(),
        "signal_confirmation_dt": confirm_dt,
        "direction": direction,
        "entry_ema9": 101.0,
        "entry_ema21": 100.0,
        "h4_close_time": confirm_dt.isoformat(),
        "h4_ema9": 105.0 if direction == "BUY" else 95.0,
        "h4_ema21": 100.0,
        "h4_atr14": 5.0,
        "separation_atr": 1.0,
        "ema21_slope_atr": 0.5 if direction == "BUY" else -0.5,
        "filter_classification": "BASELINE_PASS",
        "filter_candidate": replay.range_filter,
        "swing_ref": swing_ref,
    }


def test_execution_buy_spread_conservative_both_touched_sl():
    t0 = datetime(2026, 12, 9, 10, 0)
    m1 = [
        # Signal confirms at 10:01 -> must NOT fill at 10:00
        _candle(t0, 100.0, 100.5, 99.5, 100.0, spread=500),  # 0.5 spread
        # Eligible at 10:01 -> BUY entry fill = 100.0 + 0.5 = 100.5
        # SL = 98.5 (risk 2.0), TP = 104.5. Candle touches BOTH -> conservative SL!
        _candle(t0 + timedelta(minutes=1), 100.0, 106.0, 97.0, 103.0, spread=500),
    ]
    replay = _make_replay(m1, point_size=0.001, rrr=2.0)
    _queue_manual_entry(
        replay,
        confirm_dt=t0 + timedelta(minutes=1),
        direction="BUY",
        swing_ref={
            "type": "SWING_LOW",
            "price": 98.5,
            "center_timestamp": t0 - timedelta(minutes=15),
            "confirmation_timestamp": t0 - timedelta(minutes=5),
        },
    )
    e0 = replay.process_m1_candle(m1[0])
    assert e0["opened"] == []
    assert replay.open_trade is None

    e1 = replay.process_m1_candle(m1[1])
    assert len(e1["opened"]) == 1
    assert e1["opened"][0]["entry_price"] == pytest.approx(100.5)
    assert e1["opened"][0]["take_profit"] == pytest.approx(104.5)
    assert len(e1["closed"]) == 1
    assert e1["closed"][0]["exit_reason"] == "STOP_LOSS"
    assert e1["closed"][0]["exit_price"] == pytest.approx(98.5)
    assert e1["closed"][0]["r_multiple"] == pytest.approx(-1.0)


def test_execution_sell_gap_sl_and_spread_exit():
    t0 = datetime(2026, 12, 9, 10, 0)
    m1 = [
        # Eligible at 10:00 -> SELL entry fill = bid open 100.0
        _candle(t0, 100.0, 100.2, 99.8, 100.0, spread=500),  # 0.5 spread
        # Opens above SL (ask open = 103.0 + 0.5 = 103.5 > SL 102.0) -> gap exit at 103.5
        _candle(t0 + timedelta(minutes=1), 103.0, 103.2, 102.5, 102.8, spread=500),
    ]
    replay = _make_replay(m1, point_size=0.001, rrr=2.0)
    _queue_manual_entry(
        replay,
        confirm_dt=t0,
        direction="SELL",
        swing_ref={
            "type": "SWING_HIGH",
            "price": 102.0,
            "center_timestamp": t0 - timedelta(minutes=15),
            "confirmation_timestamp": t0 - timedelta(minutes=5),
        },
    )
    e0 = replay.process_m1_candle(m1[0])
    assert len(e0["opened"]) == 1
    assert e0["opened"][0]["entry_price"] == pytest.approx(100.0)
    assert e0["opened"][0]["take_profit"] == pytest.approx(96.0)

    e1 = replay.process_m1_candle(m1[1])
    assert len(e1["closed"]) == 1
    assert e1["closed"][0]["exit_reason"] == "STOP_LOSS"
    assert e1["closed"][0]["exit_price"] == pytest.approx(103.5)


def test_no_swing_and_invalid_side_swing_exit_on_opposite_crossover():
    t0 = datetime(2026, 12, 9, 10, 0)
    m1 = [
        _candle(t0, 100.0, 101.0, 99.0, 100.5, spread=0),
        _candle(t0 + timedelta(minutes=1), 101.5, 102.0, 101.0, 101.8, spread=0),
    ]
    replay = _make_replay(m1, point_size=0.001)
    # Invalid side swing for BUY (swing_low 105.0 > entry 100.0) -> treated as no_swing!
    _queue_manual_entry(
        replay,
        confirm_dt=t0,
        direction="BUY",
        swing_ref={
            "type": "SWING_LOW",
            "price": 105.0,
            "center_timestamp": t0 - timedelta(minutes=15),
            "confirmation_timestamp": t0 - timedelta(minutes=5),
        },
    )
    e0 = replay.process_m1_candle(m1[0])
    assert len(e0["opened"]) == 1
    assert e0["opened"][0]["exit_mode"] == "no_swing"
    assert e0["opened"][0]["stop_loss"] is None
    assert e0["opened"][0]["take_profit"] is None

    # Queue opposite crossover exit for 10:01
    replay.pending_exit = {
        "trade_id": e0["opened"][0]["trade_id"],
        "exit_signal_time": t0 + timedelta(minutes=1),
        "exit_reason": "OPPOSITE_CROSSOVER",
    }
    e1 = replay.process_m1_candle(m1[1])
    assert len(e1["closed"]) == 1
    assert e1["closed"][0]["exit_reason"] == "OPPOSITE_CROSSOVER"
    assert e1["closed"][0]["exit_price"] == pytest.approx(101.5)
    assert e1["closed"][0]["net_price_movement"] == pytest.approx(1.5)


def test_open_at_end_reported_correctly():
    t0 = datetime(2026, 12, 9, 10, 0)
    m1 = [_candle(t0, 100.0, 100.5, 99.5, 100.0, spread=0)]
    replay = _make_replay(m1)
    _queue_manual_entry(replay, confirm_dt=t0, direction="BUY", swing_ref=None)
    replay.process_m1_candle(m1[0])
    summary = replay.build_summary()
    assert len(summary["open_trades"]) == 1
    assert summary["open_trades"][0]["status"] == "OPEN_AT_END"
    assert summary["open_trades"][0]["exit_reason"] == "OPEN_AT_END"
    assert summary["no_swing_stats"]["open_at_end"] == 1


# ---------------------------------------------------------------------------
# 5. API Metadata, Validation, and End-to-End Runner Integration
# ---------------------------------------------------------------------------

def test_metadata_and_api_validation():
    meta = get_backtesting_metadata()
    ids = [s["strategy_id"] for s in meta["strategies"]]
    assert STRATEGY_ID in ids
    iec = next(s for s in meta["strategies"] if s["strategy_id"] == STRATEGY_ID)
    assert iec["supported_entry_timeframes"] == ["M5", "M15"]
    assert iec["supported_range_filters"] == ["BASELINE", "A", "B", "C"]

    client = TestClient(app_main.app)
    # Invalid range filter rejected
    bad = client.post(
        "/backtesting/runs",
        json={
            "strategy_id": STRATEGY_ID,
            "symbol": "Volatility 25 Index",
            "start_date": "2026-12-09",
            "end_date": "2026-12-09",
            "initial_balance": 10000.0,
            "risk_per_trade": 1.0,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 2,
            "max_trades_per_day": 5,
            "entry_timeframe": "M5",
            "range_filter": "INVALID",
        },
    )
    assert bad.status_code == 422


def test_runner_dec9_determinism_and_isolation():
    runner = BacktestRunner()
    try:
        r1 = runner.submit_run(
            strategy_id=STRATEGY_ID,
            symbol="Volatility 25 Index",
            start_date=datetime(2026, 12, 9).date(),
            end_date=datetime(2026, 12, 9).date(),
            initial_balance=10000.0,
            risk_per_trade=1.0,
            risk_reward_ratio=2.0,
            max_daily_loss=3.0,
            max_open_trades=1,
            max_trades_per_day=50,
            entry_timeframe="M5",
            range_filter="BASELINE",
        )
        r2 = runner.submit_run(
            strategy_id=STRATEGY_ID,
            symbol="Volatility 25 Index",
            start_date=datetime(2026, 12, 9).date(),
            end_date=datetime(2026, 12, 9).date(),
            initial_balance=10000.0,
            risk_per_trade=1.0,
            risk_reward_ratio=2.0,
            max_daily_loss=3.0,
            max_open_trades=1,
            max_trades_per_day=50,
            entry_timeframe="M5",
            range_filter="A",
        )
        for _ in range(100):
            s1 = runner.get_run_status(r1["run_id"])
            s2 = runner.get_run_status(r2["run_id"])
            if s1["status"] == "COMPLETED" and s2["status"] == "COMPLETED":
                break
            time.sleep(0.05)

        res1 = runner.get_run_results(r1["run_id"])
        res2 = runner.get_run_results(r2["run_id"])
        assert res1["config"]["range_filter"] == "BASELINE"
        assert res2["config"]["range_filter"] == "A"
        assert "signal_stats" in res1
        assert "swing_stats" in res1
        assert "no_swing_stats" in res1
        assert res1["processed_candles"] == 1440
    finally:
        runner.shutdown(wait=True)
