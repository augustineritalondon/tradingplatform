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
    assert data["flow_state"] == "BULLISH_FLOW"
    assert data["allowed_direction"] == "BUY_ONLY"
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
    assert data["flow_state"] == "NO_FLOW"
    assert data["allowed_direction"] == "NO_NEW_ENTRIES"


def test_ema_flow_endpoint_reports_missing_h4_data():
    response = client.get("/ema-flow/Volatility 25 Index")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert data["stage"] == "MARKET_DATA"
