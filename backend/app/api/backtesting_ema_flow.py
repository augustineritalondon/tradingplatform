from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from app.services.backtesting_ema_flow import run_ema_flow_historical_replay
from app.services.backtesting_runner import DEFAULT_DATA_DIR

router = APIRouter(prefix="/backtesting/ema-flow", tags=["EMA Flow Backtesting"])


class EMAFlowReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: StrictStr = Field(min_length=1)
    start_date: date
    end_date: date
    entry_timeframe: StrictStr = "M5"
    max_points: int = Field(default=2000, ge=1, le=10000)


@router.post("/replay")
def create_ema_flow_analysis_replay(payload: EMAFlowReplayRequest):
    if payload.entry_timeframe not in ("M5", "M15"):
        raise HTTPException(
            status_code=422,
            detail="entry_timeframe must be M5 or M15",
        )

    if payload.start_date > payload.end_date:
        raise HTTPException(
            status_code=422,
            detail="start_date must be on or before end_date",
        )

    try:
        return run_ema_flow_historical_replay(
            data_directory=DEFAULT_DATA_DIR,
            symbol=payload.symbol,
            start_date=payload.start_date,
            end_date=payload.end_date,
            entry_timeframe=payload.entry_timeframe,
            max_points=payload.max_points,
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
