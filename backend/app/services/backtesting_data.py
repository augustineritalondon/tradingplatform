import csv
import math
from datetime import datetime
from pathlib import Path
from typing import Any

from app.services.market_data import validate_candle


TIMEFRAMES = ("M1", "M5", "M15", "H1", "H4")

TIMEFRAME_MINUTES = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "H1": 60,
    "H4": 240,
}


def load_historical_candles(
    data_directory: str | Path,
    symbol: str,
    timeframe: str,
) -> dict[str, Any]:
    """Load, validate, deduplicate, and chronologically sort MT5 CSV candles.

    Duplicate timestamp policy:
        The first valid candle for a given timestamp is retained. Subsequent
        rows with the same timestamp are rejected and counted in both
        ``rejected_count`` and ``duplicate_count``.
    """
    if timeframe not in TIMEFRAME_MINUTES:
        raise ValueError(f"Unsupported timeframe: {timeframe}")

    filename = f"{symbol.replace(' ', '_')}_{timeframe}.csv"
    path = Path(data_directory) / filename

    if not path.is_file():
        raise FileNotFoundError(f"Historical data not found: {path}")

    candles = []
    rejected = 0
    duplicates = 0
    out_of_order = 0
    seen_timestamps: set[datetime] = set()
    last_timestamp: datetime | None = None

    with path.open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)

        required = {
            "timestamp", "open", "high", "low", "close",
            "tick_volume", "spread", "real_volume",
        }

        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"Invalid CSV columns in {path}")

        for row in reader:
            try:
                candle = {
                    "timestamp": datetime.strptime(
                        row["timestamp"], "%Y.%m.%d %H:%M:%S"
                    ),
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "tick_volume": int(row["tick_volume"]),
                    "spread": int(row["spread"]),
                    "real_volume": int(row["real_volume"]),
                }
            except (ValueError, TypeError, AttributeError):
                rejected += 1
                continue

            if not all(
                math.isfinite(candle[field])
                for field in ("open", "high", "low", "close")
            ):
                rejected += 1
                continue

            if candle["real_volume"] < 0 or not validate_candle(candle):
                rejected += 1
                continue

            ts = candle["timestamp"]
            if ts in seen_timestamps:
                rejected += 1
                duplicates += 1
                continue

            if last_timestamp is not None and ts < last_timestamp:
                out_of_order += 1

            seen_timestamps.add(ts)
            last_timestamp = ts
            candles.append(candle)

    if out_of_order > 0:
        candles.sort(key=lambda item: item["timestamp"])

    return {
        "success": True,
        "symbol": symbol,
        "timeframe": timeframe,
        "candles": candles,
        "total_received": len(candles) + rejected,
        "valid_count": len(candles),
        "rejected_count": rejected,
        "duplicate_count": duplicates,
        "out_of_order_count": out_of_order,
        "start": candles[0]["timestamp"] if candles else None,
        "end": candles[-1]["timestamp"] if candles else None,
    }
