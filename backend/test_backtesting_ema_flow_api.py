import csv
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.api import backtesting_ema_flow
from app.main import app


def write_candles(path: Path, start: datetime, count: int, minutes: int):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "timestamp", "open", "high", "low", "close",
                "tick_volume", "spread", "real_volume",
            ],
        )
        writer.writeheader()

        for i in range(count):
            price = 100 + i * 0.02
            writer.writerow({
                "timestamp": (start + timedelta(minutes=i * minutes)).strftime(
                    "%Y.%m.%d %H:%M:%S"
                ),
                "open": price,
                "high": price + 0.5,
                "low": price - 0.5,
                "close": price + 0.2,
                "tick_volume": 100,
                "spread": 10,
                "real_volume": 100,
            })


def test_ema_flow_replay_api_returns_analysis_only_result(tmp_path, monkeypatch):
    symbol = "Test Index"
    prefix = symbol.replace(" ", "_")
    start = datetime(2026, 12, 1)

    write_candles(tmp_path / f"{prefix}_H4.csv", start, 70, 240)
    write_candles(tmp_path / f"{prefix}_M5.csv", start, 3361, 5)

    monkeypatch.setattr(backtesting_ema_flow, "DEFAULT_DATA_DIR", tmp_path)

    client = TestClient(app)
    response = client.post(
        "/backtesting/ema-flow/replay",
        json={
            "symbol": symbol,
            "start_date": "2026-12-01",
            "end_date": "2026-12-12",
            "entry_timeframe": "M5",
            "max_points": 20,
        },
    )

    assert response.status_code == 200
    result = response.json()

    assert result["success"] is True
    assert result["strategy"] == "EMA_FLOW"
    assert result["mode"] == "ANALYSIS_ONLY"
    assert result["trade_simulation"] is False
    assert result["performance_metrics_available"] is False
    assert result["entry_timeframe"] == "M5"
    assert result["decision_count"] > 0
    assert 0 < result["returned_points"] <= 20
    assert result["points"][-1]["timestamp"] == "2026-12-12T16:05:00"
    assert all(point.get("trade_signal") is None for point in result["points"])


def test_ema_flow_replay_api_rejects_m1(tmp_path, monkeypatch):
    monkeypatch.setattr(backtesting_ema_flow, "DEFAULT_DATA_DIR", tmp_path)

    response = TestClient(app).post(
        "/backtesting/ema-flow/replay",
        json={
            "symbol": "Test Index",
            "start_date": "2026-12-01",
            "end_date": "2026-12-02",
            "entry_timeframe": "M1",
        },
    )

    assert response.status_code == 422


def test_ema_flow_replay_api_rejects_reversed_dates():
    response = TestClient(app).post(
        "/backtesting/ema-flow/replay",
        json={
            "symbol": "Test Index",
            "start_date": "2026-12-03",
            "end_date": "2026-12-01",
            "entry_timeframe": "M5",
        },
    )

    assert response.status_code == 422


def test_ema_flow_replay_api_rejects_unknown_fields():
    response = TestClient(app).post(
        "/backtesting/ema-flow/replay",
        json={
            "symbol": "Test Index",
            "start_date": "2026-12-01",
            "end_date": "2026-12-02",
            "entry_timeframe": "M5",
            "initial_balance": 10000,
        },
    )

    assert response.status_code == 422


def test_ema_flow_replay_api_reports_missing_historical_data(tmp_path, monkeypatch):
    monkeypatch.setattr(backtesting_ema_flow, "DEFAULT_DATA_DIR", tmp_path)

    response = TestClient(app).post(
        "/backtesting/ema-flow/replay",
        json={
            "symbol": "Missing Index",
            "start_date": "2026-12-01",
            "end_date": "2026-12-02",
            "entry_timeframe": "M5",
        },
    )

    assert response.status_code == 422
