import json
import math
import os
import secrets
import sqlite3

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


DB_PATH = Path(
    os.getenv(
        "TRADING_DB_PATH",
        str(Path(__file__).resolve().parents[2] / "data" / "execution.db"),
    )
)


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def initialize_database():
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS trade_instructions (
                instruction_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                direction TEXT NOT NULL,
                volume REAL NOT NULL,
                entry_price REAL NOT NULL,
                stop_loss REAL NOT NULL,
                take_profit REAL NOT NULL,
                risk_amount REAL NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                execution_result TEXT,
                claimed_by TEXT,
                claim_token TEXT,
                claimed_at TEXT
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_execution_status_symbol
            ON trade_instructions(status, symbol, created_at)
        """)


def instruction_to_dict(row, include_claim_token=False):
    instruction = dict(row)

    if instruction["execution_result"]:
        instruction["execution_result"] = json.loads(
            instruction["execution_result"]
        )
    else:
        instruction["execution_result"] = None

    if not include_claim_token:
        instruction.pop("claim_token", None)

    return instruction


initialize_database()


def create_trade_instruction(
    symbol,
    direction,
    volume,
    entry_price,
    stop_loss,
    take_profit,
    risk_amount,
):
    if not symbol or direction not in ("BUY", "SELL"):
        return {"success": False, "message": "Invalid symbol or direction"}

    values = [volume, entry_price, stop_loss, take_profit, risk_amount]

    if not all(
        isinstance(value, (int, float))
        and math.isfinite(value)
        for value in values
    ):
        return {"success": False, "message": "Invalid numeric trade values"}

    if volume <= 0:
        return {"success": False, "message": "Trade volume must be positive"}

    if min(entry_price, stop_loss, take_profit, risk_amount) <= 0:
        return {"success": False, "message": "Trade prices and risk must be positive"}

    if direction == "BUY" and not stop_loss < entry_price < take_profit:
        return {"success": False, "message": "Invalid BUY price configuration"}

    if direction == "SELL" and not take_profit < entry_price < stop_loss:
        return {"success": False, "message": "Invalid SELL price configuration"}

    instruction_id = str(uuid4())

    instruction = {
        "instruction_id": instruction_id,
        "symbol": symbol,
        "direction": direction,
        "volume": volume,
        "entry_price": entry_price,
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "risk_amount": risk_amount,
        "status": "PENDING",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "execution_result": None,
        "claimed_by": None,
        "claim_token": None,
        "claimed_at": None,
    }

    try:
        with get_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")

            existing = connection.execute(
                """
                SELECT instruction_id
                FROM trade_instructions
                WHERE symbol = ?
                AND status IN ('PENDING', 'EXECUTING', 'UNCERTAIN')
                LIMIT 1
                """,
                (symbol,),
            ).fetchone()

            if existing:
                return {
                    "success": False,
                    "message": "An active instruction already exists for this symbol",
                    "existing_instruction_id": existing["instruction_id"],
                }

            connection.execute(
                """
                INSERT INTO trade_instructions (
                    instruction_id, symbol, direction, volume,
                    entry_price, stop_loss, take_profit, risk_amount,
                    status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
                """,
                (
                    instruction_id,
                    symbol,
                    direction,
                    volume,
                    entry_price,
                    stop_loss,
                    take_profit,
                    risk_amount,
                    instruction["created_at"],
                ),
            )

    except sqlite3.Error as error:
        return {"success": False, "message": f"Database error: {error}"}

    return {
        "success": True,
        "message": "Trade instruction created",
        "instruction": instruction,
    }


def get_pending_instructions(symbol=None):
    with get_connection() as connection:
        if symbol:
            rows = connection.execute(
                """
                SELECT * FROM trade_instructions
                WHERE status = 'PENDING' AND symbol = ?
                ORDER BY created_at ASC
                """,
                (symbol,),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT * FROM trade_instructions
                WHERE status = 'PENDING'
                ORDER BY created_at ASC
                """
            ).fetchall()

    instructions = [instruction_to_dict(row) for row in rows]

    return {
        "success": True,
        "count": len(instructions),
        "instructions": instructions,
    }

def mark_stale_executions_uncertain(timeout_seconds=120):
    if timeout_seconds <= 0:
        raise ValueError("Timeout must be positive")

    now = datetime.now(timezone.utc)
    cutoff = now.timestamp() - timeout_seconds

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        rows = connection.execute(
            """
            SELECT instruction_id, claimed_at
            FROM trade_instructions
            WHERE status = 'EXECUTING'
            AND claimed_at IS NOT NULL
            """
        ).fetchall()

        recovered = 0

        for row in rows:
            try:
                claimed_at = datetime.fromisoformat(
                    row["claimed_at"]
                )

                if claimed_at.tzinfo is None:
                    claimed_at = claimed_at.replace(
                        tzinfo=timezone.utc
                    )

                if claimed_at.timestamp() >= cutoff:
                    continue

                result = {
                    "reason": "Execution claim timed out",
                    "recovery": "STALE_EXECUTION_CLAIM",
                    "message": (
                        "Broker execution outcome must be reconciled "
                        "before any retry."
                    ),
                }

                connection.execute(
                    """
                    UPDATE trade_instructions
                    SET status = 'UNCERTAIN',
                        execution_result = ?
                    WHERE instruction_id = ?
                    AND status = 'EXECUTING'
                    """,
                    (
                        json.dumps(result),
                        row["instruction_id"],
                    ),
                )

                recovered += 1

            except (ValueError, TypeError):
                continue

    return {
        "success": True,
        "recovered": recovered,
        "message": "Stale execution recovery completed",
    }


def claim_pending_instruction(symbol, bridge_id):
    if not symbol or not bridge_id:
        return {"success": False, "message": "Symbol and bridge ID are required"}

    mark_stale_executions_uncertain()
    claim_token = secrets.token_urlsafe(32)

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute(
            """
            SELECT instruction_id
            FROM trade_instructions
            WHERE symbol = ? AND status = 'PENDING'
            ORDER BY created_at ASC
            LIMIT 1
            """,
            (symbol,),
        ).fetchone()

        if row is None:
            return {
                "success": True,
                "claimed": False,
                "message": "No pending instruction available",
            }

        claimed_at = datetime.now(timezone.utc).isoformat()

        result = connection.execute(
            """
            UPDATE trade_instructions
            SET status = 'EXECUTING',
                claimed_by = ?,
                claim_token = ?,
                claimed_at = ?
            WHERE instruction_id = ? AND status = 'PENDING'
            """,
            (bridge_id, claim_token, claimed_at, row["instruction_id"]),
        )

        if result.rowcount != 1:
            return {
                "success": False,
                "message": "Instruction could not be claimed",
            }

        claimed = connection.execute(
            """
            SELECT * FROM trade_instructions
            WHERE instruction_id = ?
            """,
            (row["instruction_id"],),
        ).fetchone()

    return {
        "success": True,
        "claimed": True,
        "instruction": instruction_to_dict(claimed, include_claim_token=True),
    }


def update_execution_status(
    instruction_id,
    status,
    execution_result=None,
    bridge_id=None,
    claim_token=None,
):
    if status not in {"EXECUTED", "FAILED", "REJECTED", "DRY_RUN", "UNCERTAIN"}:
        return {"success": False, "message": "Invalid execution status"}

    if not bridge_id or not claim_token:
        return {
            "success": False,
            "message": "Bridge ID and claim token are required",
        }

    serialized_result = json.dumps(execution_result) if execution_result is not None else None

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        instruction = connection.execute(
            """
            SELECT * FROM trade_instructions
            WHERE instruction_id = ?
            """,
            (instruction_id,),
        ).fetchone()

        if instruction is None:
            return {"success": False, "message": "Trade instruction not found"}

        if instruction["status"] != "EXECUTING":
            return {
                "success": False,
                "message": "Instruction is not currently executing",
            }

        if instruction["claimed_by"] != bridge_id or not secrets.compare_digest(
            instruction["claim_token"] or "",
            claim_token,
        ):
            return {
                "success": False,
                "message": "Invalid bridge identity or claim token",
            }

        connection.execute(
            """
            UPDATE trade_instructions
            SET status = ?, execution_result = ?
            WHERE instruction_id = ?
            """,
            (status, serialized_result, instruction_id),
        )

    return {
        "success": True,
        "message": "Execution result saved",
        "instruction_id": instruction_id,
        "status": status,
    }


def get_execution_history():
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT * FROM trade_instructions
            WHERE status IN ('EXECUTED', 'FAILED', 'REJECTED', 'DRY_RUN', 'UNCERTAIN')
            ORDER BY created_at DESC
            """
        ).fetchall()

    history = [instruction_to_dict(row) for row in rows]

    return {
        "success": True,
        "count": len(history),
        "history": history,
    }


def create_instruction_from_approved_trade(trade_result):
    if not isinstance(trade_result, dict):
        return {"success": False, "message": "Invalid trade result"}

    if (
        trade_result.get("success") is not True
        or trade_result.get("status") != "APPROVED"
    ):
        return {
            "success": False,
            "message": "Trade has not passed strategy and risk approval",
        }

    risk_assessment = trade_result.get("risk_assessment")

    if not isinstance(risk_assessment, dict):
        return {"success": False, "message": "Missing risk assessment"}

    if risk_assessment.get("approved") is not True:
        return {"success": False, "message": "Risk assessment is not approved"}

    required_fields = [
        "direction",
        "entry_price",
        "stop_loss",
        "take_profit",
        "volume",
        "risk_amount",
    ]

    for field in required_fields:
        if field not in risk_assessment:
            return {
                "success": False,
                "message": f"Missing approved risk field: {field}",
            }

    return create_trade_instruction(
        symbol=trade_result.get("symbol"),
        direction=risk_assessment["direction"],
        volume=risk_assessment["volume"],
        entry_price=risk_assessment["entry_price"],
        stop_loss=risk_assessment["stop_loss"],
        take_profit=risk_assessment["take_profit"],
        risk_amount=risk_assessment["risk_amount"],
    )
