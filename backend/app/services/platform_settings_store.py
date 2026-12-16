from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DB_PATH = Path(
    os.getenv(
        "TRADING_DB_PATH",
        str(Path(__file__).resolve().parents[2] / "data" / "execution.db"),
    )
)

ALLOWED_REFRESH_INTERVALS = (2, 5, 10, 15, 30)

DEFAULT_PLATFORM_PREFERENCES: dict[str, Any] = {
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

_NOTIFICATION_KEYS = (
    "trade_opened",
    "trade_closed",
    "risk_alerts",
    "connection_alerts",
    "strategy_alerts",
)


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def initialize_platform_settings_table() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS platform_preferences (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                preferences_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


initialize_platform_settings_table()


def validate_timezone_name(tz_name: Any) -> str:
    if not isinstance(tz_name, str) or not tz_name.strip():
        raise ValueError("timezone must be a non-empty IANA timezone string")
    cleaned = tz_name.strip()
    try:
        ZoneInfo(cleaned)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unsupported IANA timezone: {cleaned}") from exc
    return cleaned


def validate_preferences(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Preferences payload must be a JSON object")

    allowed_top = {"notifications", "refresh_interval_seconds", "timezone"}
    unknown_top = set(raw.keys()) - allowed_top
    if unknown_top:
        raise ValueError(f"Unknown preference fields: {', '.join(sorted(unknown_top))}")

    missing_top = allowed_top - set(raw.keys())
    if missing_top:
        raise ValueError(f"Missing preference fields: {', '.join(sorted(missing_top))}")

    notifications_raw = raw["notifications"]
    if not isinstance(notifications_raw, dict):
        raise ValueError("notifications must be an object")

    unknown_notif = set(notifications_raw.keys()) - set(_NOTIFICATION_KEYS)
    if unknown_notif:
        raise ValueError(f"Unknown notification fields: {', '.join(sorted(unknown_notif))}")

    missing_notif = set(_NOTIFICATION_KEYS) - set(notifications_raw.keys())
    if missing_notif:
        raise ValueError(f"Missing notification fields: {', '.join(sorted(missing_notif))}")

    notifications: dict[str, bool] = {}
    for key in _NOTIFICATION_KEYS:
        val = notifications_raw[key]
        if not isinstance(val, bool):
            raise ValueError(f"notifications.{key} must be a boolean")
        notifications[key] = val

    interval = raw["refresh_interval_seconds"]
    if isinstance(interval, bool) or not isinstance(interval, int):
        raise ValueError("refresh_interval_seconds must be an integer")
    if interval not in ALLOWED_REFRESH_INTERVALS:
        raise ValueError(
            f"refresh_interval_seconds must be one of {list(ALLOWED_REFRESH_INTERVALS)}"
        )

    tz = validate_timezone_name(raw["timezone"])

    return {
        "notifications": notifications,
        "refresh_interval_seconds": interval,
        "timezone": tz,
    }


def _copy_defaults() -> dict[str, Any]:
    return {
        "notifications": dict(DEFAULT_PLATFORM_PREFERENCES["notifications"]),
        "refresh_interval_seconds": DEFAULT_PLATFORM_PREFERENCES["refresh_interval_seconds"],
        "timezone": DEFAULT_PLATFORM_PREFERENCES["timezone"],
    }


def get_preferences_record() -> dict[str, Any]:
    initialize_platform_settings_table()
    with get_connection() as connection:
        row = connection.execute(
            "SELECT preferences_json, updated_at FROM platform_preferences WHERE id = 1"
        ).fetchone()

    defaults = _copy_defaults()
    if not row:
        return {
            "preferences": defaults,
            "defaults": _copy_defaults(),
            "is_default": True,
            "updated_at": None,
        }

    loaded = json.loads(row["preferences_json"])
    validated = validate_preferences(loaded)
    return {
        "preferences": validated,
        "defaults": defaults,
        "is_default": validated == defaults,
        "updated_at": row["updated_at"],
    }


def save_preferences(raw: dict[str, Any]) -> dict[str, Any]:
    validated = validate_preferences(raw)
    now_iso = datetime.now(timezone.utc).isoformat()
    initialize_platform_settings_table()

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO platform_preferences (id, preferences_json, updated_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                preferences_json = excluded.preferences_json,
                updated_at = excluded.updated_at
            """,
            (json.dumps(validated), now_iso),
        )

    defaults = _copy_defaults()
    return {
        "preferences": validated,
        "defaults": defaults,
        "is_default": validated == defaults,
        "updated_at": now_iso,
    }


def reset_preferences() -> dict[str, Any]:
    return save_preferences(_copy_defaults())
