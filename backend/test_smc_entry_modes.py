from __future__ import annotations

import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as app_main
from app.services import backtesting_runner, strategy_config_store
from app.services.backtesting_replay import BacktestingReplay
from app.services.backtesting_smc_strategy import SMCStrategy
from app.services.backtesting_strategy import BacktestExecutionConfig
from app.services.strategy_engine import analyze_strategy, determine_market_bias


@pytest.fixture()
def isolated_strategy_db(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_strategy_config.db"
        monkeypatch.setattr(strategy_config_store, "DB_PATH", db_path)
        strategy_config_store.initialize_strategy_config_table()
        yield db_path


def _bullish_m15_smc(candle_count: int = 100):
    return {
        "success": True,
        "candles_analyzed": candle_count,
        "market_structure": {"current_structure": "BULLISH"},
        "premium_discount": {"current_zone": "DISCOUNT"},
        "liquidity": {
            "sweeps": [
                {
                    "direction": "BULLISH",
                    "liquidity": "SELL_SIDE",
                    "sweep_index": candle_count - 4,
                }
            ],
            "inducements": [],
        },
        "order_blocks": [
            {
                "direction": "BULLISH",
                "invalidated": False,
                "fully_mitigated": False,
                "bos_index": candle_count - 3,
            }
        ],
        "fair_value_gaps": [],
        "swings": [{"swing_low": 2990.0, "index": candle_count - 2}],
    }


def _bearish_m15_smc(candle_count: int = 100):
    return {
        "success": True,
        "candles_analyzed": candle_count,
        "market_structure": {"current_structure": "BEARISH"},
        "premium_discount": {"current_zone": "PREMIUM"},
        "liquidity": {
            "sweeps": [
                {
                    "direction": "BEARISH",
                    "liquidity": "BUY_SIDE",
                    "sweep_index": candle_count - 4,
                }
            ],
            "inducements": [],
        },
        "order_blocks": [
            {
                "direction": "BEARISH",
                "invalidated": False,
                "fully_mitigated": False,
                "bos_index": candle_count - 3,
            }
        ],
        "fair_value_gaps": [],
        "swings": [{"swing_high": 3020.0, "index": candle_count - 2}],
    }


def _bullish_m5_smc(candle_count: int = 100):
    return {
        "success": True,
        "candles_analyzed": candle_count,
        "latest_candle": {"high": 3005.0, "low": 2998.0},
        "market_structure": {
            "current_structure": "BULLISH",
            "events": [
                {"direction": "BULLISH", "type": "BOS", "break_index": candle_count - 2}
            ],
        },
        "order_blocks": [
            {
                "direction": "BULLISH",
                "invalidated": False,
                "fully_mitigated": False,
                "bos_index": candle_count - 2,
                "zone_high": 3002.0,
                "zone_low": 2997.0,
            }
        ],
        "fair_value_gaps": [],
        "swings": [{"swing_low": 2995.0, "index": candle_count - 2}],
    }


# 1. Directional bias (H4 only)
def test_h4_sole_directional_bias():
    # H4 bullish + H1 bearish -> BULLISH
    r1 = determine_market_bias(
        {
            "H4": {"ema20": 3100.0, "ema50": 3050.0},
            "H1": {"ema20": 3000.0, "ema50": 3050.0},
        }
    )
    assert r1["success"] is True
    assert r1["bias"] == "BULLISH"

    # H4 bearish + H1 bullish -> BEARISH
    r2 = determine_market_bias(
        {
            "H4": {"ema20": 3000.0, "ema50": 3050.0},
            "H1": {"ema20": 3100.0, "ema50": 3050.0},
        }
    )
    assert r2["success"] is True
    assert r2["bias"] == "BEARISH"

    # H4 neutral -> NEUTRAL
    r3 = determine_market_bias({"H4": {"ema20": 3050.0, "ema50": 3050.0}})
    assert r3["success"] is True
    assert r3["bias"] == "NEUTRAL"

    # Missing H4 indicators prevents bias calculation
    r4 = determine_market_bias({"H1": {"ema20": 3100.0, "ema50": 3050.0}})
    assert r4["success"] is False
    assert r4["bias"] == "NEUTRAL"


# 2. M15 Entry Mode
def test_m15_entry_mode_without_m5_or_m1():
    indicators = {
        "H4": {"ema20": 3100.0, "ema50": 3050.0, "rsi": 60.0, "atr": 5.0},
        "M15": {"ema20": 3010.0, "ema50": 3000.0, "rsi": 55.0, "atr": 2.0},
    }
    smc = {"H4": {"success": True}, "M15": _bullish_m15_smc()}

    res = analyze_strategy("Volatility 25 Index", indicators, smc, entry_timeframe="M15")
    assert res["success"] is True, res
    assert res["entry_timeframe"] == "M15"
    assert res["trade_signal"] == "BUY"
    assert res["m5_confirmation"] is None
    assert res["m1_entry"] is None

    # Neutral H4 bias blocks M15 entry
    neutral_ind = {
        **indicators,
        "H4": {"ema20": 3050.0, "ema50": 3050.0, "rsi": 50.0, "atr": 5.0},
    }
    res_neutral = analyze_strategy(
        "Volatility 25 Index", neutral_ind, smc, entry_timeframe="M15"
    )
    assert res_neutral["trade_signal"] == "NO_TRADE"

    # Counter-H4-bias setup blocked
    res_against = analyze_strategy(
        "Volatility 25 Index",
        indicators,
        {"H4": {"success": True}, "M15": _bearish_m15_smc()},
        entry_timeframe="M15",
    )
    assert res_against["trade_signal"] == "NO_TRADE"


# 3. M5 Entry Mode
def test_m5_entry_mode_requires_m15_and_m5():
    indicators = {
        "H4": {"ema20": 3100.0, "ema50": 3050.0, "rsi": 60.0, "atr": 5.0},
        "M15": {"ema20": 3010.0, "ema50": 3000.0, "rsi": 55.0, "atr": 2.0},
        "M5": {"ema20": 3004.0, "ema50": 3000.0, "rsi": 58.0, "atr": 1.2},
    }
    smc = {
        "H4": {"success": True},
        "M15": _bullish_m15_smc(),
        "M5": _bullish_m5_smc(),
    }

    res = analyze_strategy("Volatility 25 Index", indicators, smc, entry_timeframe="M5")
    assert res["success"] is True, res
    assert res["entry_timeframe"] == "M5"
    assert res["trade_signal"] == "BUY"
    assert res["m1_entry"] is None

    # M5 confirmation failure (e.g. RSI <= 50) blocks entry
    bad_m5_ind = {
        **indicators,
        "M5": {"ema20": 3004.0, "ema50": 3000.0, "rsi": 45.0, "atr": 1.2},
    }
    res_fail = analyze_strategy(
        "Volatility 25 Index", bad_m5_ind, smc, entry_timeframe="M5"
    )
    assert res_fail["trade_signal"] == "NO_TRADE"


# 4. Persistence & API
def test_strategy_config_persistence_and_validation(isolated_strategy_db):
    client = TestClient(app_main.app)

    # Default is M5
    get0 = client.get("/strategy/config")
    assert get0.status_code == 200
    assert get0.json()["config"]["entry_timeframe"] == "M5"
    assert get0.json()["is_default"] is True

    # Save M15
    put1 = client.put("/strategy/config", json={"entry_timeframe": "M15"})
    assert put1.status_code == 200
    assert put1.json()["config"]["entry_timeframe"] == "M15"
    assert put1.json()["is_default"] is False

    # Reinitialize table -> still M15
    strategy_config_store.initialize_strategy_config_table()
    assert client.get("/strategy/config").json()["config"]["entry_timeframe"] == "M15"

    # Reject invalid entry timeframe
    bad = client.put("/strategy/config", json={"entry_timeframe": "M1"})
    assert bad.status_code == 400
    bad_h1 = client.put("/strategy/config", json={"entry_timeframe": "H1"})
    assert bad_h1.status_code == 400


# 5. Backtesting adapter M15 vs M5 decision timeframe, no M1 decisions, SL/TP source
def _candle(ts: datetime, price: float):
    return {
        "timestamp": ts,
        "open": price,
        "high": price + 2.0,
        "low": price - 2.0,
        "close": price + 1.0,
    }


def _series(end_close: datetime, count: int, step_minutes: int):
    dur = timedelta(minutes=step_minutes)
    first = end_close - dur * count
    return [_candle(first + dur * i, 100.0 + i * 0.1) for i in range(count)]


def test_backtesting_smc_m15_and_m5_decision_timeframes_and_sl_source(monkeypatch):
    s_m15 = SMCStrategy(entry_timeframe="M15")
    assert s_m15.decision_timeframe == "M15"
    assert s_m15.required_timeframes == ("M15", "H4")

    s_m5 = SMCStrategy(entry_timeframe="M5")
    assert s_m5.decision_timeframe == "M5"
    assert s_m5.required_timeframes == ("M5", "M15", "H4")

    # Verify M15 mode does not evaluate on M1/M5 closes and waits for M15 close
    ready_time = datetime(2026, 12, 10, 0, 0)
    data = {
        "M1": _series(ready_time + timedelta(minutes=15), 65, 1),
        "M5": _series(ready_time + timedelta(minutes=15), 53, 5),
        "M15": _series(ready_time + timedelta(minutes=15), 51, 15),
        "H4": _series(ready_time, 50, 240),
    }

    eval_times = []

    def fake_analyze(symbol, ind, smc, entry_timeframe="M5"):
        eval_times.append((entry_timeframe, smc[entry_timeframe]["candles_analyzed"]))
        return {"success": True, "trade_signal": "NO_TRADE"}

    import app.services.backtesting_smc_strategy as smc_mod

    monkeypatch.setattr(smc_mod, "analyze_strategy", fake_analyze)

    replay = BacktestingReplay(data, strategy=SMCStrategy(entry_timeframe="M15"))
    replay.advance(ready_time)
    assert len(eval_times) == 1

    # Advance 5m (M1 & M5 close, M15 has NOT closed) -> no evaluation
    replay.advance(ready_time + timedelta(minutes=5))
    assert len(eval_times) == 1

    # Advance 15m (M15 closes) -> evaluates once
    replay.advance(ready_time + timedelta(minutes=15))
    assert len(eval_times) == 2
    assert eval_times[1] == ("M15", 51)

    # Verify capture_trade_context & create_trade_parameters use M15 ATR/swings in M15 mode
    exec_cfg = BacktestExecutionConfig(point_size=0.001, risk_reward_ratio=2.0)
    cap_sig, cap_ind, cap_smc = s_m15.capture_trade_context(
        signal={"trade_signal": "BUY"},
        indicator_snapshots={"M15": {"atr": 2.5}, "M5": {"atr": 0.5}},
        strategy_snapshot={
            "M15": {"swings": [{"type": "LOW", "price": 98.0, "index": 10}]},
            "M5": {"swings": [{"type": "LOW", "price": 99.5, "index": 10}]},
        },
    )
    assert set(cap_ind.keys()) == {"M15"}
    assert set(cap_smc.keys()) == {"M15"}
    params = s_m15.create_trade_parameters(
        signal=cap_sig,
        entry_price=100.0,
        indicator_snapshots=cap_ind,
        strategy_snapshot=cap_smc,
        execution_config=exec_cfg,
    )
    assert params["success"] is True
    # SL uses M15 swing 98.0 - 0.1 * 2.5 = 97.75
    assert params["stop_loss"] == pytest.approx(97.75)


def test_changing_saved_strategy_setting_does_not_alter_submitted_run(
    isolated_strategy_db, monkeypatch
):
    with tempfile.TemporaryDirectory() as tmpdir:
        runner = backtesting_runner.BacktestRunner(data_directory=Path(tmpdir))
        try:
            # Mock CSV existence checks so submit_run captures immutable config snapshot
            monkeypatch.setattr(Path, "is_file", lambda self: True)
            submitted_strategies = []

            def fake_execute(run_id, *, strategy_or_id, **kwargs):
                submitted_strategies.append((run_id, strategy_or_id.entry_timeframe))

            monkeypatch.setattr(runner, "_execute_run", fake_execute)

            # Submit run explicitly with M15
            run1 = runner.submit_run(
                strategy_id="smc",
                symbol="Volatility 25 Index",
                start_date=datetime(2026, 12, 1).date(),
                end_date=datetime(2026, 12, 2).date(),
                initial_balance=10000.0,
                risk_per_trade=1.0,
                risk_reward_ratio=2.0,
                max_daily_loss=3.0,
                max_open_trades=2,
                max_trades_per_day=5,
                entry_timeframe="M15",
            )
            # Change global saved setting to M5 while run1 is queued
            strategy_config_store.save_strategy_config({"entry_timeframe": "M5"})

            # Submit second run with M5
            run2 = runner.submit_run(
                strategy_id="smc",
                symbol="Volatility 25 Index",
                start_date=datetime(2026, 12, 1).date(),
                end_date=datetime(2026, 12, 2).date(),
                initial_balance=10000.0,
                risk_per_trade=1.0,
                risk_reward_ratio=2.0,
                max_daily_loss=3.0,
                max_open_trades=2,
                max_trades_per_day=5,
                entry_timeframe="M5",
            )
            assert run1["config"]["entry_timeframe"] == "M15"
            assert run1["config"]["decision_timeframe"] == "M15"
            assert run2["config"]["entry_timeframe"] == "M5"
            assert run2["config"]["decision_timeframe"] == "M5"
        finally:
            runner.shutdown(wait=True)
