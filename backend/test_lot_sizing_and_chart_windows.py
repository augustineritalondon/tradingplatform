from __future__ import annotations

import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as app_main
from app.services import backtesting_runner, execution_engine, risk_config_store
from app.services.backtesting_account import (
    BacktestAccountConfig,
    BacktestSymbolSpec,
    BacktestingAccountSimulator,
)
from app.services.risk_manager import assess_trade_risk, validate_fixed_volume


@pytest.fixture()
def isolated_dbs(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_lot_sizing.db"
        monkeypatch.setattr(risk_config_store, "DB_PATH", db_path)
        monkeypatch.setattr(execution_engine, "DB_PATH", db_path)
        risk_config_store.initialize_risk_config_table()
        execution_engine.initialize_database()
        yield db_path


def test_fixed_lot_validation_against_symbol_specs():
    # Valid multiple of 0.01 within [0.50, 400.0]
    ok = validate_fixed_volume(1.25, min_volume=0.50, max_volume=400.0, volume_step=0.01)
    assert ok["valid"] is True
    assert ok["volume"] == 1.25

    # Below min_volume -> rejected without silent adjustment
    low = validate_fixed_volume(0.10, min_volume=0.50, max_volume=400.0, volume_step=0.01)
    assert low["valid"] is False
    assert "minimum volume" in low["message"].lower()

    # Above max_volume -> rejected
    high = validate_fixed_volume(500.0, min_volume=0.50, max_volume=400.0, volume_step=0.01)
    assert high["valid"] is False
    assert "maximum volume" in high["message"].lower()

    # Not aligned with volume_step -> rejected
    misaligned = validate_fixed_volume(0.555, min_volume=0.50, max_volume=400.0, volume_step=0.01)
    assert misaligned["valid"] is False
    assert "volume step" in misaligned["message"].lower()


def test_fixed_lot_config_saved_loaded_and_used_in_risk_assessment(isolated_dbs):
    client = TestClient(app_main.app)

    payload = {
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 3.0,
        "max_open_trades": 2,
        "max_trades_per_day": 5,
        "sizing_mode": "FIXED_LOT",
        "fixed_lot_size": 1.5,
    }
    put_res = client.put("/risk/config", json=payload)
    assert put_res.status_code == 200
    assert put_res.json()["config"]["sizing_mode"] == "FIXED_LOT"
    assert put_res.json()["config"]["fixed_lot_size"] == 1.5

    get_res = client.get("/risk/config")
    assert get_res.status_code == 200
    assert get_res.json()["config"]["sizing_mode"] == "FIXED_LOT"
    assert get_res.json()["config"]["fixed_lot_size"] == 1.5

    # Assess trade risk using saved FIXED_LOT config
    assessed = assess_trade_risk(
        balance=10000.0,
        entry_price=3000.0,
        stop_loss=2990.0,
        direction="BUY",
        config=get_res.json()["config"],
        open_trades=0,
        trades_today=0,
        daily_loss_percentage=0.0,
        tick_size=0.001,
        tick_value=0.001,
        min_volume=0.50,
        max_volume=400.0,
        volume_step=0.01,
    )
    assert assessed["approved"] is True
    assert assessed["sizing_mode"] == "FIXED_LOT"
    assert assessed["volume"] == 1.5

    # Invalid fixed_lot_size (missing when FIXED_LOT) rejected on PUT
    bad = {**payload, "fixed_lot_size": None}
    assert client.put("/risk/config", json=bad).status_code == 400


def test_fixed_lot_and_risk_based_in_backtesting_account():
    spec = BacktestSymbolSpec(
        tick_size=0.001,
        tick_value=0.001,
        min_volume=0.50,
        max_volume=400.0,
        volume_step=0.01,
        commission_per_lot=2.0,
    )

    fixed_cfg = BacktestAccountConfig(
        initial_balance=10000.0,
        symbol_spec=spec,
        risk_config={
            "risk_per_trade": 1.0,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 2,
            "max_trades_per_day": 5,
            "sizing_mode": "FIXED_LOT",
            "fixed_lot_size": 2.5,
        },
    )
    sim_fixed = BacktestingAccountSimulator(fixed_cfg)
    entry_fixed = sim_fixed.evaluate_entry(
        direction="BUY",
        entry_price=3000.0,
        stop_loss=2990.0,
        open_trades_count=0,
    )
    assert entry_fixed["approved"] is True
    assert entry_fixed["sizing_mode"] == "FIXED_LOT"
    assert entry_fixed["volume"] == 2.5
    # 10.0 distance / 0.001 * 0.001 * 2.5 = 25.0 SL loss + 5.0 commission = 30.0
    assert entry_fixed["estimated_risk"] == pytest.approx(30.0)

    # Risk-based mode still calculates dynamic volume from 1% risk ($100)
    risk_cfg = BacktestAccountConfig(
        initial_balance=10000.0,
        symbol_spec=spec,
        risk_config={
            "risk_per_trade": 1.0,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 2,
            "max_trades_per_day": 5,
            "sizing_mode": "RISK_BASED",
            "fixed_lot_size": None,
        },
    )
    sim_risk = BacktestingAccountSimulator(risk_cfg)
    entry_risk = sim_risk.evaluate_entry(
        direction="BUY",
        entry_price=3000.0,
        stop_loss=2990.0,
        open_trades_count=0,
    )
    assert entry_risk["approved"] is True
    assert entry_risk["sizing_mode"] == "RISK_BASED"
    # $100 / ($10 + $2) = 8.333... -> floored to 8.33
    assert entry_risk["volume"] == pytest.approx(8.33)


def test_historical_candle_window_pagination_and_center_lookup():
    runner = backtesting_runner.BacktestRunner()
    try:
        base = datetime(2026, 12, 1, 0, 0)
        all_candles = [
            {
                "timestamp": (base + timedelta(minutes=i)).isoformat(),
                "open": 3000.0 + i,
                "high": 3001.0 + i,
                "low": 2999.0 + i,
                "close": 3000.5 + i,
            }
            for i in range(1500)
        ]
        run_id = "testwin123"
        with runner._lock:
            runner._runs[run_id] = {
                "run_id": run_id,
                "status": "COMPLETED",
                "config": {},
                "all_candles": all_candles,
                "progress_snapshot": None,
            }

        # Page from start (offset=0, limit=500)
        start_win = runner.get_run_candles(run_id, offset=0, limit=500)
        assert start_win["total_candles"] == 1500
        assert start_win["offset"] == 0
        assert len(start_win["candles"]) == 500
        assert start_win["candles"][0]["timestamp"] == all_candles[0]["timestamp"]

        # Center on trade at index 750 -> returns window [500, 1000)
        center_win = runner.get_run_candles(
            run_id,
            center_timestamp=all_candles[750]["timestamp"],
            limit=500,
        )
        assert center_win["offset"] == 500
        assert len(center_win["candles"]) == 500
        assert center_win["candles"][250]["timestamp"] == all_candles[750]["timestamp"]

        # Latest window (offset omitted)
        latest_win = runner.get_run_candles(run_id, limit=500)
        assert latest_win["offset"] == 1000
        assert latest_win["candles"][-1]["timestamp"] == all_candles[-1]["timestamp"]
    finally:
        runner.shutdown(wait=True)
