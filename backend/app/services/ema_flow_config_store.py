from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DB_PATH = Path(
    os.getenv(
        "TRADING_DB_PATH",
        str(Path(__file__).resolve().parents[2] / "data" / "execution.db"),
    )
)

ALLOWED_ENTRY_TIMEFRAMES = ("M5", "M15")
DEFAULT_EMA_FLOW_CONFIG: dict[str, Any] = {
    "entry_timeframe": "M5",
}


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def initialize_ema_flow_config_table() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS ema_flow_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                config_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


def validate_ema_flow_config(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise ValueError("EMA Flow configuration must be a JSON object")

    unknown = set(raw) - {"entry_timeframe"}
    if unknown:
        raise ValueError(
            f"Unknown EMA Flow configuration fields: {', '.join(sorted(unknown))}"
        )

    timeframe = raw.get("entry_timeframe")
    if not isinstance(timeframe, str) or timeframe not in ALLOWED_ENTRY_TIMEFRAMES:
        raise ValueError(
            f"entry_timeframe must be one of {list(ALLOWED_ENTRY_TIMEFRAMES)}"
        )

    return {"entry_timeframe": timeframe}


def get_ema_flow_config_record() -> dict[str, Any]:
    initialize_ema_flow_config_table()

    with get_connection() as connection:
        row = connection.execute(
            "SELECT config_json, updated_at FROM ema_flow_config WHERE id = 1"
        ).fetchone()

    defaults = dict(DEFAULT_EMA_FLOW_CONFIG)
    if row is None:
        return {
            "config": defaults,
            "defaults": defaults,
            "is_default": True,
            "updated_at": None,
        }

    config = validate_ema_flow_config(json.loads(row["config_json"]))
    return {
        "config": config,
        "defaults": defaults,
        "is_default": config == defaults,
        "updated_at": row["updated_at"],
    }


def get_effective_ema_flow_config() -> dict[str, str]:
    return get_ema_flow_config_record()["config"]


def save_ema_flow_config(raw: dict[str, Any]) -> dict[str, Any]:
    config = validate_ema_flow_config(raw)
    now = datetime.now(timezone.utc).isoformat()
    initialize_ema_flow_config_table()

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO ema_flow_config (id, config_json, updated_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                config_json = excluded.config_json,
                updated_at = excluded.updated_at
            """,
            (json.dumps(config), now),
        )

    defaults = dict(DEFAULT_EMA_FLOW_CONFIG)
    return {
        "config": config,
        "defaults": defaults,
        "is_default": config == defaults,
        "updated_at": now,
    }
