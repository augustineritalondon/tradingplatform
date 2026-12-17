from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services.risk_manager import DEFAULT_RISK_CONFIG, validate_risk_config

DB_PATH = Path(
    os.getenv(
        "TRADING_DB_PATH",
        str(Path(__file__).resolve().parents[2] / "data" / "execution.db"),
    )
)


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def initialize_risk_config_table() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS risk_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                config_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


initialize_risk_config_table()


def _normalize_config(raw: dict[str, Any]) -> dict[str, Any]:
    sizing_mode = raw.get("sizing_mode", "RISK_BASED")
    fixed_lot = raw.get("fixed_lot_size")
    return {
        "risk_per_trade": float(raw["risk_per_trade"]),
        "risk_reward_ratio": float(raw["risk_reward_ratio"]),
        "max_daily_loss": float(raw["max_daily_loss"]),
        "max_open_trades": int(raw["max_open_trades"]),
        "max_trades_per_day": int(raw["max_trades_per_day"]),
        "sizing_mode": str(sizing_mode),
        "fixed_lot_size": float(fixed_lot) if fixed_lot is not None else None,
    }


def _is_default_config(config: dict[str, Any]) -> bool:
    return (
        config["risk_per_trade"] == DEFAULT_RISK_CONFIG["risk_per_trade"]
        and config["risk_reward_ratio"] == DEFAULT_RISK_CONFIG["risk_reward_ratio"]
        and config["max_daily_loss"] == DEFAULT_RISK_CONFIG["max_daily_loss"]
        and config["max_open_trades"] == DEFAULT_RISK_CONFIG["max_open_trades"]
        and config["max_trades_per_day"] == DEFAULT_RISK_CONFIG["max_trades_per_day"]
        and config["sizing_mode"] == DEFAULT_RISK_CONFIG["sizing_mode"]
        and config["fixed_lot_size"] == DEFAULT_RISK_CONFIG["fixed_lot_size"]
    )


def get_risk_config_record() -> dict[str, Any]:
    initialize_risk_config_table()
    with get_connection() as connection:
        row = connection.execute(
            "SELECT config_json, updated_at FROM risk_config WHERE id = 1"
        ).fetchone()

    if not row:
        config = dict(DEFAULT_RISK_CONFIG)
        return {
            "config": config,
            "defaults": dict(DEFAULT_RISK_CONFIG),
            "is_default": True,
            "updated_at": None,
        }

    loaded = json.loads(row["config_json"])
    validation = validate_risk_config(loaded)
    if not validation["valid"]:
        raise ValueError(f"Stored risk configuration is invalid: {validation['message']}")

    config = _normalize_config(loaded)
    return {
        "config": config,
        "defaults": dict(DEFAULT_RISK_CONFIG),
        "is_default": _is_default_config(config),
        "updated_at": row["updated_at"],
    }


def get_effective_risk_config() -> dict[str, Any]:
    return get_risk_config_record()["config"]


def save_risk_config(config: dict[str, Any]) -> dict[str, Any]:
    validation = validate_risk_config(config)
    if not validation["valid"]:
        raise ValueError(validation["message"])

    normalized = _normalize_config(config)
    now_iso = datetime.now(timezone.utc).isoformat()
    initialize_risk_config_table()

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO risk_config (id, config_json, updated_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                config_json = excluded.config_json,
                updated_at = excluded.updated_at
            """,
            (json.dumps(normalized), now_iso),
        )

    return {
        "config": normalized,
        "defaults": dict(DEFAULT_RISK_CONFIG),
        "is_default": _is_default_config(normalized),
        "updated_at": now_iso,
    }


def reset_risk_config() -> dict[str, Any]:
    return save_risk_config(dict(DEFAULT_RISK_CONFIG))
