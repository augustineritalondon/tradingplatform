from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.services.risk_config_store import (
    get_risk_config_record,
    reset_risk_config,
    save_risk_config,
)

router = APIRouter(prefix="/risk", tags=["risk"])


@router.get("/config")
async def get_risk_configuration():
    try:
        record = get_risk_config_record()
        return {"success": True, **record}
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.put("/config")
async def update_risk_configuration(payload: dict[str, Any] = Body(...)):
    try:
        record = save_risk_config(payload)
        return {"success": True, **record}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/config/reset")
async def reset_risk_configuration():
    record = reset_risk_config()
    return {"success": True, **record}
