from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.trade_history_engine import (
    get_sync_watermark,
    ingest_mt5_deals,
    query_closed_trades,
)

router = APIRouter(prefix="/history", tags=["trade-history"])


class MT5DealRecord(BaseModel):
    deal_ticket: int = Field(gt=0)
    position_id: int = Field(ge=0)
    order_ticket: Optional[int] = None
    symbol: str = Field(min_length=1)
    deal_type: str
    entry_type: str
    volume: float = Field(gt=0, allow_inf_nan=False)
    price: float = Field(ge=0, allow_inf_nan=False)
    deal_time: Optional[str] = None
    deal_time_msc: Optional[int] = None
    profit: float = Field(default=0.0, allow_inf_nan=False)
    commission: float = Field(default=0.0, allow_inf_nan=False)
    swap: float = Field(default=0.0, allow_inf_nan=False)
    fee: float = Field(default=0.0, allow_inf_nan=False)
    magic: Optional[int] = None
    comment: Optional[str] = None
    raw_deal_type: Optional[int] = None
    raw_entry_type: Optional[int] = None


class MT5DealSyncRequest(BaseModel):
    account_login: int = Field(gt=0)
    account_server: str = Field(min_length=1)
    deals: list[MT5DealRecord] = Field(default_factory=list)


@router.post("/deals/sync")
async def sync_mt5_deals(payload: MT5DealSyncRequest):
    try:
        return ingest_mt5_deals(
            account_login=payload.account_login,
            account_server=payload.account_server,
            deals=[deal.model_dump() for deal in payload.deals],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/deals/watermark")
async def get_mt5_deal_watermark(
    account_login: Optional[int] = Query(default=None, gt=0),
    account_server: Optional[str] = Query(default=None),
):
    return get_sync_watermark(
        account_login=account_login,
        account_server=account_server,
    )


@router.get("/trades")
async def list_closed_trades(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    symbol: Optional[str] = Query(default=None),
    direction: Optional[str] = Query(default=None),
    outcome: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
):
    try:
        return query_closed_trades(
            start_date=start_date,
            end_date=end_date,
            symbol=symbol,
            direction=direction,
            outcome=outcome,
            search=search,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
