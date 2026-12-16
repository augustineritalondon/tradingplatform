from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as app_main
from app.services import platform_settings_store


@pytest.fixture()
def isolated_settings_db(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_settings.db"
        monkeypatch.setattr(platform_settings_store, "DB_PATH", db_path)
        platform_settings_store.initialize_platform_settings_table()
        yield db_path


def test_default_preferences(isolated_settings_db):
    client = TestClient(app_main.app)
    res = client.get("/settings/preferences")
    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert body["is_default"] is True
    assert body["updated_at"] is None
    assert body["preferences"] == {
        "notifications": {
            "trade_opened": True,
            "trade_closed": True,
            "risk_alerts": True,
            "connection_alerts": True,
            "strategy_alerts": False,
        },
        "refresh_interval_seconds": 5,
        "timezone": "Africa/Lagos",
    }


def test_save_reload_and_persistence_across_reinit(isolated_settings_db):
    client = TestClient(app_main.app)
    payload = {
        "notifications": {
            "trade_opened": False,
            "trade_closed": True,
            "risk_alerts": True,
            "connection_alerts": False,
            "strategy_alerts": True,
        },
        "refresh_interval_seconds": 15,
        "timezone": "Europe/London",
    }

    put_res = client.put("/settings/preferences", json=payload)
    assert put_res.status_code == 200
    put_body = put_res.json()
    assert put_body["success"] is True
    assert put_body["preferences"] == payload
    assert put_body["is_default"] is False
    assert put_body["updated_at"] is not None

    # Simulate service reinitialization
    platform_settings_store.initialize_platform_settings_table()
    get_res = client.get("/settings/preferences")
    assert get_res.status_code == 200
    assert get_res.json()["preferences"] == payload
    assert get_res.json()["updated_at"] == put_body["updated_at"]


@pytest.mark.parametrize("bad_interval", [1, 3, 7, 60, 0, -5, "5", True])
def test_invalid_refresh_interval_rejected(isolated_settings_db, bad_interval):
    client = TestClient(app_main.app)
    payload = {
        "notifications": {
            "trade_opened": True,
            "trade_closed": True,
            "risk_alerts": True,
            "connection_alerts": True,
            "strategy_alerts": False,
        },
        "refresh_interval_seconds": bad_interval,
        "timezone": "Africa/Lagos",
    }
    res = client.put("/settings/preferences", json=payload)
    assert res.status_code in (400, 422)


@pytest.mark.parametrize("bad_tz", ["Mars/Olympus", "", "   ", "Invalid/Zone", 123])
def test_invalid_timezone_rejected(isolated_settings_db, bad_tz):
    client = TestClient(app_main.app)
    payload = {
        "notifications": {
            "trade_opened": True,
            "trade_closed": True,
            "risk_alerts": True,
            "connection_alerts": True,
            "strategy_alerts": False,
        },
        "refresh_interval_seconds": 5,
        "timezone": bad_tz,
    }
    res = client.put("/settings/preferences", json=payload)
    assert res.status_code in (400, 422)


def test_invalid_notification_and_unknown_fields_rejected(isolated_settings_db):
    client = TestClient(app_main.app)

    bad_notif = {
        "notifications": {
            "trade_opened": "yes",
            "trade_closed": True,
            "risk_alerts": True,
            "connection_alerts": True,
            "strategy_alerts": False,
        },
        "refresh_interval_seconds": 5,
        "timezone": "UTC",
    }
    assert client.put("/settings/preferences", json=bad_notif).status_code in (400, 422)

    unknown_top = {
        "notifications": {
            "trade_opened": True,
            "trade_closed": True,
            "risk_alerts": True,
            "connection_alerts": True,
            "strategy_alerts": False,
        },
        "refresh_interval_seconds": 5,
        "timezone": "UTC",
        "enable_live_trading": True,
    }
    assert client.put("/settings/preferences", json=unknown_top).status_code in (400, 422)

    unknown_nested = {
        "notifications": {
            "trade_opened": True,
            "trade_closed": True,
            "risk_alerts": True,
            "connection_alerts": True,
            "strategy_alerts": False,
            "telegram": True,
        },
        "refresh_interval_seconds": 5,
        "timezone": "UTC",
    }
    assert client.put("/settings/preferences", json=unknown_nested).status_code in (400, 422)


def test_status_when_no_mt5_data(monkeypatch):
    monkeypatch.setattr(app_main, "latest_ticks", {})
    monkeypatch.setattr(app_main, "account_snapshots", {})

    client = TestClient(app_main.app)
    res = client.get("/settings/status")
    assert res.status_code == 200
    body = res.json()
    assert body["backend"]["healthy"] is True
    assert body["mt5_terminal"]["connected"] is False
    assert body["mt5_terminal"]["status"] == "disconnected"
    assert body["trading_account"]["available"] is False
    assert body["trading_account"]["account_mode"] == "UNAVAILABLE"


@pytest.mark.parametrize(
    "mode_code,expected_label",
    [(0, "DEMO"), (1, "CONTEST"), (2, "REAL")],
)
def test_status_fresh_and_account_mode_mapping(monkeypatch, mode_code, expected_label):
    now = datetime.now(timezone.utc)
    sym = "Volatility 25 Index"
    monkeypatch.setattr(
        app_main,
        "latest_ticks",
        {
            sym: app_main.MarketTick(
                symbol=sym, bid=3000.0, ask=3000.5, last=3000.0, timestamp=now
            )
        },
    )
    monkeypatch.setattr(
        app_main,
        "account_snapshots",
        {
            sym: {
                "symbol": sym,
                "account_mode": mode_code,
                "account_server": "Deriv-Demo",
                "account_company": "Deriv Holdings",
                "currency": "USD",
                "timestamp": now.isoformat(),
            }
        },
    )

    client = TestClient(app_main.app)
    res = client.get("/settings/status")
    assert res.status_code == 200
    body = res.json()
    assert body["backend"]["healthy"] is True
    assert body["mt5_terminal"]["connected"] is True
    assert body["mt5_terminal"]["status"] == "connected"
    assert body["trading_account"]["available"] is True
    assert body["trading_account"]["account_mode"] == expected_label
    assert body["trading_account"]["server"] == "Deriv-Demo"
    assert body["trading_account"]["company"] == "Deriv Holdings"
    assert body["trading_account"]["currency"] == "USD"


def test_status_stale_tick_and_stale_snapshot(monkeypatch):
    now = datetime.now(timezone.utc)
    stale = now - timedelta(seconds=30)
    sym = "Volatility 25 Index"

    # Stale tick, fresh snapshot
    monkeypatch.setattr(
        app_main,
        "latest_ticks",
        {sym: app_main.MarketTick(symbol=sym, bid=3000.0, ask=3000.5, timestamp=stale)},
    )
    monkeypatch.setattr(
        app_main,
        "account_snapshots",
        {sym: {"symbol": sym, "account_mode": 0, "timestamp": now.isoformat()}},
    )
    client = TestClient(app_main.app)
    res1 = client.get("/settings/status").json()
    assert res1["backend"]["healthy"] is True
    assert res1["mt5_terminal"]["connected"] is False
    assert res1["mt5_terminal"]["status"] == "stale"
    assert res1["mt5_terminal"]["tick_fresh"] is False
    assert res1["mt5_terminal"]["account_fresh"] is True

    # Fresh tick, stale snapshot
    monkeypatch.setattr(
        app_main,
        "latest_ticks",
        {sym: app_main.MarketTick(symbol=sym, bid=3000.0, ask=3000.5, timestamp=now)},
    )
    monkeypatch.setattr(
        app_main,
        "account_snapshots",
        {sym: {"symbol": sym, "account_mode": 0, "timestamp": stale.isoformat()}},
    )
    res2 = client.get("/settings/status").json()
    assert res2["mt5_terminal"]["connected"] is False
    assert res2["mt5_terminal"]["status"] == "stale"
    assert res2["mt5_terminal"]["tick_fresh"] is True
    assert res2["mt5_terminal"]["account_fresh"] is False
    assert res2["trading_account"]["status"] == "stale"
