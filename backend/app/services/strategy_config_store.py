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

ALLOWED_ENTRY_TIMEFRAMES = ("M15", "M5")

DEFAULT_STRATEGY_CONFIG: dict[str, Any] = {
    "entry_timeframe": "M5",
}


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def initialize_strategy_config_table() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS strategy_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                config_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


initialize_strategy_config_table()


def validate_strategy_config(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Strategy configuration must be a JSON object")

    allowed_fields = {"entry_timeframe"}
    unknown = set(raw.keys()) - allowed_fields
    if unknown:
        raise ValueError(f"Unknown strategy configuration fields: {', '.join(sorted(unknown))}")

    if "entry_timeframe" not in raw:
        raise ValueError("Missing required field: entry_timeframe")

    entry_tf = raw["entry_timeframe"]
    if not isinstance(entry_tf, str) or entry_tf not in ALLOWED_ENTRY_TIMEFRAMES:
        raise ValueError(
            f"entry_timeframe must be one of {list(ALLOWED_ENTRY_TIMEFRAMES)}"
        )

    return {"entry_timeframe": entry_tf}


def get_strategy_config_record() -> dict[str, Any]:
    initialize_strategy_config_table()
    with get_connection() as connection:
        row = connection.execute(
            "SELECT config_json, updated_at FROM strategy_config WHERE id = 1"
        ).fetchone()

    defaults = dict(DEFAULT_STRATEGY_CONFIG)
    if not row:
        return {
            "config": dict(defaults),
            "defaults": defaults,
            "is_default": True,
            "updated_at": None,
        }

    loaded = json.loads(row["config_json"])
    validated = validate_strategy_config(loaded)
    return {
        "config": validated,
        "defaults": defaults,
        "is_default": validated == defaults,
        "updated_at": row["updated_at"],
    }


def get_effective_strategy_config() -> dict[str, Any]:
    return get_strategy_config_record()["config"]


def save_strategy_config(raw: dict[str, Any]) -> dict[str, Any]:
    validated = validate_strategy_config(raw)
    now_iso = datetime.now(timezone.utc).isoformat()
    initialize_strategy_config_table()

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO strategy_config (id, config_json, updated_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                config_json = excluded.config_json,
                updated_at = excluded.updated_at
            """,
            (json.dumps(validated), now_iso),
        )

    defaults = dict(DEFAULT_STRATEGY_CONFIG)
    return {
        "config": validated,
        "defaults": defaults,
        "is_default": validated == defaults,
        "updated_at": now_iso,
    }


def reset_strategy_config() -> dict[str, Any]:
    return save_strategy_config(dict(DEFAULT_STRATEGY_CONFIG))
