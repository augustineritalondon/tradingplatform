from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, StrictStr

from app.services.ema_flow_config_store import (
    get_ema_flow_config_record,
    save_ema_flow_config,
)
from app.services.ema_flow_engine import analyze_entry_context


router = APIRouter(tags=["EMA Flow"])


class EMAFlowConfigRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_timeframe: StrictStr


@router.get("/ema-flow-settings")
async def get_ema_flow_settings():
    return {
        "success": True,
        **get_ema_flow_config_record(),
    }


@router.put("/ema-flow-settings")
async def update_ema_flow_settings(request: EMAFlowConfigRequest):
    try:
        return {
            "success": True,
            **save_ema_flow_config(request.model_dump()),
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/ema-flow/{symbol}/entry-context")
async def get_ema_flow_entry_context(symbol: str):
    # Import at request time to avoid a circular import during app startup.
    from app.main import market_candles

    config = get_ema_flow_config_record()["config"]
    timeframe = config["entry_timeframe"]
    key = f"{symbol}:{timeframe}"
    candle_data: dict[str, Any] | None = market_candles.get(key)

    if candle_data is None:
        return {
            "success": False,
            "status": "MARKET_DATA_UNAVAILABLE",
            "symbol": symbol,
            "timeframe": timeframe,
            "candles_received": 0,
            "closed_candles_used": 0,
        }

    all_candles = candle_data.get("candles", [])
    # The MT5 bridge sends the currently forming candle last.
    closed_candles = all_candles[:-1] if all_candles else []

    analysis = analyze_entry_context(closed_candles, timeframe)

    return {
        **analysis,
        "symbol": symbol,
        "strategy": "EMA_FLOW",
        "candles_received": len(all_candles),
        "closed_candles_used": len(closed_candles),
    }
