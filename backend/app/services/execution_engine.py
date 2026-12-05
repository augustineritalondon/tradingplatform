
from datetime import datetime, timezone
from uuid import uuid4
from threading import Lock


# ==============================
# EXECUTION STORAGE
# ==============================

pending_orders = {}
execution_history = {}

execution_lock = Lock()


# ==============================
# CREATE TRADE INSTRUCTION
# ==============================

def create_trade_instruction(
    symbol,
    direction,
    volume,
    entry_price,
    stop_loss,
    take_profit,
    risk_amount,
):
    if direction not in ("BUY", "SELL"):
        return {
            "success": False,
            "message": "Invalid trade direction",
        }

    if volume <= 0:
        return {
            "success": False,
            "message": "Trade volume must be positive",
        }

    if entry_price <= 0 or stop_loss <= 0 or take_profit <= 0:
        return {
            "success": False,
            "message": "Trade prices must be positive",
        }

    if direction == "BUY":
        if not stop_loss < entry_price < take_profit:
            return {
                "success": False,
                "message": "Invalid BUY price configuration",
            }

    if direction == "SELL":
        if not take_profit < entry_price < stop_loss:
            return {
                "success": False,
                "message": "Invalid SELL price configuration",
            }

    if risk_amount <= 0:
        return {
            "success": False,
            "message": "Risk amount must be positive",
        }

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
    }

    with execution_lock:
        for existing in pending_orders.values():
            if (
                existing["symbol"] == symbol
                and existing["status"] in {"PENDING", "EXECUTING"}
            ):
                return {
                    "success": False,
                    "message": (
                        "An active instruction already exists "
                        "for this symbol"
                    ),
                    "existing_instruction_id": existing["instruction_id"],
                }

        pending_orders[instruction_id] = instruction

    return {
        "success": True,
        "message": "Trade instruction created",
        "instruction": instruction,
    }


# ==============================
# GET PENDING INSTRUCTIONS
# ==============================

def get_pending_instructions(symbol=None):
    with execution_lock:
        instructions = []

        for instruction in pending_orders.values():
            if instruction["status"] != "PENDING":
                continue

            if symbol and instruction["symbol"] != symbol:
                continue

            instructions.append(instruction.copy())

        return {
            "success": True,
            "count": len(instructions),
            "instructions": instructions,
        }


# ==============================
# UPDATE EXECUTION STATUS
# ==============================

def update_execution_status(
    instruction_id,
    status,
    execution_result=None,
):
    allowed_statuses = {
        "EXECUTING",
        "EXECUTED",
        "FAILED",
        "REJECTED",
    }

    if status not in allowed_statuses:
        return {
            "success": False,
            "message": "Invalid execution status",
        }

    with execution_lock:
        instruction = pending_orders.get(instruction_id)

        if instruction is None:
            return {
                "success": False,
                "message": "Trade instruction not found",
            }

        current_status = instruction["status"]

        if current_status != "PENDING" and not (
            current_status == "EXECUTING"
            and status in {"EXECUTED", "FAILED", "REJECTED"}
        ):
            return {
                "success": False,
                "message": "Invalid execution status transition",
            }

        instruction["status"] = status
        instruction["execution_result"] = execution_result

        if status in {"EXECUTED", "FAILED", "REJECTED"}:
            execution_history[instruction_id] = instruction.copy()
            pending_orders.pop(instruction_id)

    return {
        "success": True,
        "message": "Execution status updated",
        "instruction_id": instruction_id,
        "status": status,
    }


# ==============================
# GET EXECUTION HISTORY
# ==============================

def get_execution_history():
    with execution_lock:
        return {
            "success": True,
            "count": len(execution_history),
            "history": list(execution_history.values()),
        }



# ==============================
# CREATE INSTRUCTION FROM APPROVED TRADE
# ==============================

def create_instruction_from_approved_trade(trade_result):

    if not isinstance(trade_result, dict):
        return {
            "success": False,
            "message": "Invalid trade result",
        }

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
        return {
            "success": False,
            "message": "Missing risk assessment",
        }

    if risk_assessment.get("approved") is not True:
        return {
            "success": False,
            "message": "Risk assessment is not approved",
        }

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
