from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, StrictStr

from app.services.strategy_config_store import (
    get_strategy_config_record,
    reset_strategy_config,
    save_strategy_config,
)

router = APIRouter(prefix="/strategy", tags=["strategy"])


class StrategyConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_timeframe: StrictStr


@router.get("/config")
async def get_smc_strategy_config():
    try:
        record = get_strategy_config_record()
        return {"success": True, **record}
    except (ValueError, sqlite3.Error) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.put("/config")
async def update_smc_strategy_config(payload: StrategyConfigUpdateRequest):
    try:
        record = save_strategy_config(payload.model_dump())
        return {"success": True, **record}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc


@router.post("/config/reset")
async def reset_smc_strategy_config():
    try:
        record = reset_strategy_config()
        return {"success": True, **record}
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc
