from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr

from app.services.platform_settings_store import (
    get_preferences_record,
    reset_preferences,
    save_preferences,
)

router = APIRouter(prefix="/settings", tags=["settings"])

FRESHNESS_THRESHOLD_SECONDS = 15.0

_ACCOUNT_MODE_MAP = {
    0: "DEMO",
    1: "CONTEST",
    2: "REAL",
}


class NotificationPreferencesModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trade_opened: StrictBool
    trade_closed: StrictBool
    risk_alerts: StrictBool
    connection_alerts: StrictBool
    strategy_alerts: StrictBool


class PlatformPreferencesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notifications: NotificationPreferencesModel
    refresh_interval_seconds: StrictInt
    timezone: StrictStr


@router.get("/preferences")
async def get_platform_preferences():
    try:
        record = get_preferences_record()
        return {"success": True, **record}
    except (ValueError, sqlite3.Error) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.put("/preferences")
async def update_platform_preferences(payload: PlatformPreferencesRequest):
    try:
        record = save_preferences(payload.model_dump())
        return {"success": True, **record}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc


@router.post("/preferences/reset")
async def reset_platform_preferences():
    try:
        record = reset_preferences()
        return {"success": True, **record}
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc


def _compute_age_seconds(raw_ts: Any, now: datetime) -> Optional[float]:
    if raw_ts is None:
        return None
    if isinstance(raw_ts, datetime):
        dt = raw_ts
    elif isinstance(raw_ts, str):
        text = raw_ts.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (now - dt).total_seconds()


def _format_iso(raw_ts: Any) -> Optional[str]:
    if raw_ts is None:
        return None
    if isinstance(raw_ts, datetime):
        dt = raw_ts if raw_ts.tzinfo else raw_ts.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    if isinstance(raw_ts, str) and raw_ts.strip():
        return raw_ts.strip()
    return None


def _is_fresh(age_seconds: Optional[float]) -> bool:
    return age_seconds is not None and -5.0 <= age_seconds <= FRESHNESS_THRESHOLD_SECONDS


@router.get("/status")
async def get_platform_connection_status():
    from app import main as app_main

    now = datetime.now(timezone.utc)
    latest_ticks = app_main.latest_ticks
    account_snapshots = app_main.account_snapshots

    # Pick most recent tick
    best_symbol: Optional[str] = None
    best_tick = None
    best_tick_age: Optional[float] = None
    for sym, tick in latest_ticks.items():
        age = _compute_age_seconds(getattr(tick, "timestamp", None), now)
        if best_tick is None or (
            age is not None and (best_tick_age is None or age < best_tick_age)
        ):
            best_symbol = sym
            best_tick = tick
            best_tick_age = age

    # Pick matching or most recent account snapshot
    snapshot = account_snapshots.get(best_symbol) if best_symbol else None
    snapshot_symbol = best_symbol if snapshot is not None else None
    snapshot_age: Optional[float] = (
        _compute_age_seconds(snapshot.get("timestamp"), now) if snapshot else None
    )

    if snapshot is None and account_snapshots:
        for sym, snap in account_snapshots.items():
            age = _compute_age_seconds(snap.get("timestamp"), now)
            if snapshot is None or (
                age is not None and (snapshot_age is None or age < snapshot_age)
            ):
                snapshot = snap
                snapshot_symbol = sym
                snapshot_age = age

    tick_fresh = _is_fresh(best_tick_age)
    account_fresh = _is_fresh(snapshot_age)
    mt5_connected = tick_fresh and account_fresh

    if mt5_connected:
        mt5_status = "connected"
    elif best_tick is not None or snapshot is not None:
        mt5_status = "stale"
    else:
        mt5_status = "disconnected"

    last_tick_at = _format_iso(getattr(best_tick, "timestamp", None)) if best_tick else None
    last_snapshot_at = _format_iso(snapshot.get("timestamp")) if snapshot else None

    # Heartbeat uses the latest actual received timestamp
    heartbeat = last_snapshot_at or last_tick_at
    if last_tick_at and last_snapshot_at:
        if best_tick_age is not None and snapshot_age is not None:
            heartbeat = last_tick_at if best_tick_age <= snapshot_age else last_snapshot_at

    if snapshot is not None:
        raw_mode = snapshot.get("account_mode")
        account_mode_code = (
            raw_mode if isinstance(raw_mode, int) and not isinstance(raw_mode, bool) else None
        )
        account_mode = _ACCOUNT_MODE_MAP.get(account_mode_code, "UNAVAILABLE")
        account_status = "connected" if account_fresh else "stale"
        trading_account = {
            "available": True,
            "status": account_status,
            "symbol": snapshot_symbol,
            "account_mode_code": account_mode_code,
            "account_mode": account_mode,
            "server": snapshot.get("account_server") or snapshot.get("server") or None,
            "company": snapshot.get("account_company") or snapshot.get("company") or None,
            "currency": snapshot.get("currency") or None,
            "last_snapshot_at": last_snapshot_at,
            "snapshot_age_seconds": round(snapshot_age, 2) if snapshot_age is not None else None,
            "fresh": account_fresh,
        }
    else:
        trading_account = {
            "available": False,
            "status": "unavailable",
            "symbol": None,
            "account_mode_code": None,
            "account_mode": "UNAVAILABLE",
            "server": None,
            "company": None,
            "currency": None,
            "last_snapshot_at": None,
            "snapshot_age_seconds": None,
            "fresh": False,
        }

    return {
        "success": True,
        "freshness_threshold_seconds": FRESHNESS_THRESHOLD_SECONDS,
        "backend": {
            "healthy": True,
            "service": "trading-engine",
        },
        "mt5_terminal": {
            "connected": mt5_connected,
            "status": mt5_status,
            "symbol": best_symbol or snapshot_symbol,
            "tick_fresh": tick_fresh,
            "account_fresh": account_fresh,
            "last_tick_at": last_tick_at,
            "last_heartbeat": heartbeat,
            "tick_age_seconds": round(best_tick_age, 2) if best_tick_age is not None else None,
            "account_age_seconds": round(snapshot_age, 2) if snapshot_age is not None else None,
        },
        "trading_account": trading_account,
    }
