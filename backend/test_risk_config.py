from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as app_main
from app.services import execution_engine, risk_config_store
from app.services.risk_manager import DEFAULT_RISK_CONFIG


@pytest.fixture()
def isolated_risk_db(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_risk.db"
        monkeypatch.setattr(risk_config_store, "DB_PATH", db_path)
        monkeypatch.setattr(execution_engine, "DB_PATH", db_path)
        risk_config_store.initialize_risk_config_table()
        execution_engine.initialize_database()
        yield db_path


def test_default_risk_config(isolated_risk_db):
    client = TestClient(app_main.app)
    res = client.get("/risk/config")
    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert body["config"] == DEFAULT_RISK_CONFIG
    assert body["defaults"] == DEFAULT_RISK_CONFIG
    assert body["is_default"] is True


def test_save_retrieve_restart_and_reset(isolated_risk_db):
    client = TestClient(app_main.app)
    updated = {
        "risk_per_trade": 0.5,
        "risk_reward_ratio": 3.0,
        "max_daily_loss": 1.5,
        "max_open_trades": 1,
        "max_trades_per_day": 3,
        "sizing_mode": "RISK_BASED",
        "fixed_lot_size": None,
    }

    put_res = client.put("/risk/config", json=updated)
    assert put_res.status_code == 200
    put_body = put_res.json()
    assert put_body["success"] is True
    assert put_body["config"] == updated
    assert put_body["is_default"] is False
    assert put_body["updated_at"] is not None

    # Verify fresh retrieval & persistence across simulated restart
    get_res = client.get("/risk/config")
    assert get_res.status_code == 200
    assert get_res.json()["config"] == updated
    assert risk_config_store.get_effective_risk_config() == updated

    # Reset back to backend defaults
    reset_res = client.post("/risk/config/reset")
    assert reset_res.status_code == 200
    assert reset_res.json()["config"] == DEFAULT_RISK_CONFIG
    assert reset_res.json()["is_default"] is True


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {
            "risk_per_trade": 1.5,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 2,
            "max_trades_per_day": 5,
        },
        {
            "risk_per_trade": 0.0,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 2,
            "max_trades_per_day": 5,
        },
        {
            "risk_per_trade": 1.0,
            "risk_reward_ratio": 0.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 2,
            "max_trades_per_day": 5,
        },
        {
            "risk_per_trade": 1.0,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.5,
            "max_open_trades": 2,
            "max_trades_per_day": 5,
        },
        {
            "risk_per_trade": 1.0,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 1.5,
            "max_trades_per_day": 5,
        },
        {
            "risk_per_trade": 1.0,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 2,
            "max_trades_per_day": 0,
        },
        {
            "risk_per_trade": True,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 2,
            "max_trades_per_day": 5,
        },
    ],
)
def test_invalid_risk_config_rejected(isolated_risk_db, invalid_payload):
    client = TestClient(app_main.app)
    res = client.put("/risk/config", json=invalid_payload)
    assert res.status_code == 400
    assert client.get("/risk/config").json()["config"] == DEFAULT_RISK_CONFIG


def _setup_mock_market_and_account(
    monkeypatch,
    *,
    symbol: str = "Volatility 25 Index",
    daily_pnl: float = 0.0,
    day_start_equity: float = 10000.0,
    open_positions: list | None = None,
    trades_today: int = 0,
):
    now = datetime.now(timezone.utc)
    tick = app_main.MarketTick(
        symbol=symbol,
        bid=3000.0,
        ask=3000.5,
        last=3000.0,
        timestamp=now,
    )
    monkeypatch.setitem(app_main.latest_ticks, symbol, tick)

    candles = [
        {
            "timestamp": (now - timedelta(minutes=60 - i)).isoformat(),
            "open": 3000.0 + i * 0.1,
            "high": 3001.0 + i * 0.1,
            "low": 2999.0 + i * 0.1,
            "close": 3000.5 + i * 0.1,
            "tick_volume": 100,
            "real_volume": 0,
            "spread": 50,
        }
        for i in range(60)
    ]
    for tf in ("M1", "M5", "M15", "H1", "H4"):
        monkeypatch.setitem(
            app_main.market_candles,
            f"{symbol}:{tf}",
            {"symbol": symbol, "timeframe": tf, "candles": candles},
        )

    monkeypatch.setitem(
        app_main.account_snapshots,
        symbol,
        {
            "symbol": symbol,
            "balance": 10000.0,
            "equity": 10000.0,
            "free_margin": 9500.0,
            "currency": "USD",
            "account_mode": 0,
            "trade_allowed": True,
            "open_positions": open_positions or [],
            "trades_today": trades_today,
            "daily_pnl": daily_pnl,
            "day_start_equity": day_start_equity,
            "tick_size": 0.001,
            "tick_value": 0.001,
            "min_volume": 0.01,
            "max_volume": 100.0,
            "volume_step": 0.01,
            "timestamp": now.isoformat(),
            "history_timestamp": now.isoformat(),
        },
    )

    monkeypatch.setattr(
        app_main,
        "calculate_indicator_snapshot",
        lambda _: {
            "ema": {"ema_20": 3000.0, "ema_50": 2995.0},
            "rsi": 55.0,
            "atr": 2.0,
        },
    )
    monkeypatch.setattr(
        app_main,
        "analyze_smc",
        lambda _: {"swings": [{"swing_low": 2990.0, "index": 1}]},
    )
    monkeypatch.setattr(
        app_main,
        "analyze_strategy",
        lambda symbol, indicator_data, smc_data, entry_timeframe="M5": {
            "success": True,
            "symbol": symbol,
            "market_bias": {"bias": "BULLISH"},
            "m15_setup": {"valid": True},
            "m5_confirmation": {"confirmed": True},
            "m1_entry": {"entry": "BUY"},
            "trade_signal": "BUY",
            "message": "BUY setup",
        },
    )


def test_saved_config_used_by_trade_analysis(isolated_risk_db, monkeypatch):
    client = TestClient(app_main.app)

    # Save custom 0.5% risk and 3.0 R:R
    client.put(
        "/risk/config",
        json={
            "risk_per_trade": 0.5,
            "risk_reward_ratio": 3.0,
            "max_daily_loss": 1.5,
            "max_open_trades": 1,
            "max_trades_per_day": 2,
        },
    )

    _setup_mock_market_and_account(monkeypatch)
    res = client.post("/trade/analyze/Volatility%2025%20Index")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "APPROVED", body.get("message")
    assert body["risk_config"]["risk_per_trade"] == 0.5
    assert body["risk_config"]["risk_reward_ratio"] == 3.0
    assert body["risk_assessment"]["risk_amount"] <= 50.0  # 0.5% of 10,000

    # Daily loss 2.0% exceeds saved 1.5% limit (even though default 3.0% would allow it)
    _setup_mock_market_and_account(monkeypatch, daily_pnl=-200.0, day_start_equity=10000.0)
    daily_loss_res = client.post("/trade/analyze/Volatility%2025%20Index").json()
    assert daily_loss_res["status"] == "REJECTED"

    # Open trades == 1 reaches saved max_open_trades == 1
    _setup_mock_market_and_account(monkeypatch, open_positions=[{"ticket": 1}])
    open_trades_res = client.post("/trade/analyze/Volatility%2025%20Index").json()
    assert open_trades_res["status"] == "REJECTED"

    # Trades today == 2 reaches saved max_trades_per_day == 2
    _setup_mock_market_and_account(monkeypatch, trades_today=2)
    daily_trades_res = client.post("/trade/analyze/Volatility%2025%20Index").json()
    assert daily_trades_res["status"] == "REJECTED"
