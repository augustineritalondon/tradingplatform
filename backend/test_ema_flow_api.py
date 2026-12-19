from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app, market_candles


client = TestClient(app)


@pytest.fixture(autouse=True)
def clear_market_candles():
    market_candles.clear()
    yield
    market_candles.clear()


def make_candles(count, start=100, step=1):
    base_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    candles = []

    for index in range(count):
        close = start + index * step
        candles.append({
            "timestamp": (base_time + timedelta(hours=4 * index)).isoformat(),
            "open": close,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "tick_volume": 100,
            "real_volume": 0,
            "spread": 1,
        })

    return candles


def test_ema_flow_endpoint_uses_closed_h4_candles_only():
    candles = make_candles(100)
    forming_candle = make_candles(1, start=1, step=0)[0]
    forming_candle["timestamp"] = (
        datetime(2026, 1, 1, tzinfo=timezone.utc)
        + timedelta(hours=4 * 100)
    ).isoformat()
    candles[-1] = forming_candle

    market_candles["Volatility 25 Index:H4"] = {
        "symbol": "Volatility 25 Index",
        "timeframe": "H4",
        "candles": candles,
    }

    response = client.get("/ema-flow/Volatility 25 Index")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["strategy"] == "EMA_FLOW"
    assert data["market_direction"] == "BULLISH"
    assert data["is_consolidating"] is False
    assert data["allowed_direction"] == "BUY_ONLY"
    assert data["analysis"]["ema20"] > data["analysis"]["ema50"]
    assert data["analysis"]["separation_atr"] >= 0.10
    assert data["candles_received"] == 100
    assert data["closed_candles_used"] == 99
    assert data["analysis"]["last_closed_candle_timestamp"] == candles[-2]["timestamp"]


def test_ema_flow_endpoint_returns_no_new_entries_without_flow():
    candles = make_candles(100, start=100, step=0.001)

    market_candles["Volatility 25 Index:H4"] = {
        "symbol": "Volatility 25 Index",
        "timeframe": "H4",
        "candles": candles,
    }

    response = client.get("/ema-flow/Volatility 25 Index")

    assert response.status_code == 200
    data = response.json()
    assert data["market_direction"] in ("BULLISH", "BEARISH", "NEUTRAL")
    assert data["is_consolidating"] is True
    assert data["allowed_direction"] == "NO_NEW_ENTRIES"
    assert data["analysis"]["separation_atr"] < 0.10


def test_ema_flow_endpoint_reports_missing_h4_data():
    response = client.get("/ema-flow/Volatility 25 Index")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert data["stage"] == "MARKET_DATA"

def test_ema_flow_settings_accept_m5_and_m15_but_reject_m1():
    try:
        for timeframe in ("M5", "M15"):
            response = client.put(
                "/ema-flow-settings",
                json={"entry_timeframe": timeframe},
            )
            assert response.status_code == 200
            assert response.json()["config"]["entry_timeframe"] == timeframe

        response = client.put(
            "/ema-flow-settings",
            json={"entry_timeframe": "M1"},
        )
        assert response.status_code == 422
    finally:
        client.put("/ema-flow-settings", json={"entry_timeframe": "M5"})


def test_ema_flow_entry_context_excludes_forming_candle():
    candles = make_candles(52)
    candles[-1]["close"] = 10000
    candles[-1]["timestamp"] = "FORMING_CANDLE"
    market_candles["Volatility 25 Index:M5"] = {
        "symbol": "Volatility 25 Index",
        "timeframe": "M5",
        "candles": candles,
    }

    try:
        client.put("/ema-flow-settings", json={"entry_timeframe": "M5"})
        response = client.get(
            "/ema-flow/Volatility 25 Index/entry-context"
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["status"] == "READY"
        assert data["timeframe"] == "M5"
        assert data["candles_received"] == 52
        assert data["closed_candles_used"] == 51
        assert data["last_closed_candle_timestamp"] == candles[-2]["timestamp"]
        assert data["last_closed_candle_timestamp"] != "FORMING_CANDLE"
        assert set(data["indicators"]) == {"ema9", "ema20", "ema50"}
    finally:
        client.put("/ema-flow-settings", json={"entry_timeframe": "M5"})


def test_ema_flow_entry_context_reports_insufficient_history():
    candles = make_candles(50)
    market_candles["Volatility 25 Index:M5"] = {
        "symbol": "Volatility 25 Index",
        "timeframe": "M5",
        "candles": candles,
    }

    try:
        client.put("/ema-flow-settings", json={"entry_timeframe": "M5"})
        response = client.get(
            "/ema-flow/Volatility 25 Index/entry-context"
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is False
        assert data["status"] == "INSUFFICIENT_DATA"
        assert data["candles_received"] == 50
        assert data["closed_candles_used"] == 49
        assert data["minimum_candles_required"] == 50
    finally:
        client.put("/ema-flow-settings", json={"entry_timeframe": "M5"})


def test_ema_flow_entry_context_uses_selected_m15_timeframe():
    candles = make_candles(52)
    market_candles["Volatility 25 Index:M15"] = {
        "symbol": "Volatility 25 Index",
        "timeframe": "M15",
        "candles": candles,
    }

    try:
        client.put("/ema-flow-settings", json={"entry_timeframe": "M15"})
        response = client.get(
            "/ema-flow/Volatility 25 Index/entry-context"
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["timeframe"] == "M15"
        assert data["candles_received"] == 52
        assert data["closed_candles_used"] == 51
        assert set(data["indicators"]) == {"ema9", "ema20", "ema50"}
    finally:
        client.put("/ema-flow-settings", json={"entry_timeframe": "M5"})
