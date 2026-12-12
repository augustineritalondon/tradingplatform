import csv

import pytest

from app.services.backtesting_data import load_historical_candles


COLUMNS = [
    "timestamp", "open", "high", "low", "close",
    "tick_volume", "spread", "real_volume",
]


def write_csv(path, rows):
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def candle(timestamp, close="100"):
    return {
        "timestamp": timestamp,
        "open": "99",
        "high": "101",
        "low": "98",
        "close": close,
        "tick_volume": "30",
        "spread": "331",
        "real_volume": "0",
    }


def test_loads_and_sorts_historical_candles(tmp_path):
    path = tmp_path / "Volatility_25_Index_M1.csv"
    write_csv(path, [
        candle("2026.12.10 10:02:00"),
        candle("2026.12.10 10:00:00"),
        candle("2026.12.10 10:01:00"),
    ])

    result = load_historical_candles(
        tmp_path, "Volatility 25 Index", "M1"
    )

    candles = result["candles"]

    assert result["success"] is True
    assert result["valid_count"] == 3
    assert result["rejected_count"] == 0
    assert [item["timestamp"].minute for item in candles] == [0, 1, 2]
    assert candles[0]["open"] == 99.0
    assert candles[0]["spread"] == 331


def test_rejects_invalid_candles(tmp_path):
    path = tmp_path / "Volatility_25_Index_M1.csv"
    invalid = candle("2026.12.10 10:00:00")
    invalid["high"] = "90"

    write_csv(path, [
        candle("2026.12.10 10:01:00"),
        invalid,
    ])

    result = load_historical_candles(
        tmp_path, "Volatility 25 Index", "M1"
    )

    assert result["valid_count"] == 1
    assert result["rejected_count"] == 1


def test_rejects_invalid_timestamp(tmp_path):
    path = tmp_path / "Volatility_25_Index_M1.csv"
    write_csv(path, [candle("invalid timestamp")])

    result = load_historical_candles(
        tmp_path, "Volatility 25 Index", "M1"
    )

    assert result["valid_count"] == 0
    assert result["rejected_count"] == 1
    assert result["start"] is None


def test_rejects_unsupported_timeframe(tmp_path):
    with pytest.raises(ValueError, match="Unsupported timeframe"):
        load_historical_candles(
            tmp_path, "Volatility 25 Index", "M30"
        )


def test_missing_file_raises_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_historical_candles(
            tmp_path, "Volatility 25 Index", "M1"
        )
