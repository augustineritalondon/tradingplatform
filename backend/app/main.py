from app.services.trade_engine import analyze_trade_opportunity
from app.services.risk_manager import DEFAULT_RISK_CONFIG
from app.services.smc_engine import analyze_smc
from app.services.multi_timeframe_engine import calculate_multi_timeframe_snapshot
from app.services.indicator_engine import calculate_indicator_snapshot
from app.services.market_data import process_candles
from fastapi import FastAPI
from pydantic import BaseModel
from datetime import datetime
from typing import Optional

from app.services.execution_engine import (
    get_pending_instructions,
    update_execution_status,
    get_execution_history,
)

app = FastAPI(
    title="Deriv Trading Platform",
    description="Automated trading platform for Deriv MT5 synthetic indices",
    version="0.3.0",
)


# ==============================
# MARKET DATA MODELS
# ==============================

class MarketTick(BaseModel):
    symbol: str
    bid: float
    ask: float
    last: Optional[float] = None
    timestamp: datetime


class Candle(BaseModel):
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: int
    real_volume: int = 0
    spread: int


class CandleBatch(BaseModel):
    symbol: str
    timeframe: str
    candles: list[Candle]


# ==============================
# TEMPORARY MARKET DATA STORAGE
# ==============================

latest_ticks: dict[str, MarketTick] = {}

market_candles: dict[str, dict] = {}

account_snapshots: dict[str, dict] = {}


# ==============================
# GENERAL ENDPOINTS
# ==============================

@app.get("/")
async def root():
    return {
        "success": True,
        "message": "Deriv Trading Platform API is running",
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "trading-engine",
    }


# ==============================
# TICK DATA ENDPOINTS
# ==============================

@app.post("/market/tick")
async def receive_market_tick(tick: MarketTick):
    latest_ticks[tick.symbol] = tick

    return {
        "success": True,
        "message": "Market tick received",
        "symbol": tick.symbol,
        "timestamp": tick.timestamp,
    }


@app.get("/market/tick/{symbol}")
async def get_market_tick(symbol: str):
    tick = latest_ticks.get(symbol)

    if tick is None:
        return {
            "success": False,
            "message": "No market data available for this symbol",
        }

    return {
        "success": True,
        "data": tick,
    }


@app.get("/market/ticks")
async def get_all_market_ticks():
    return {
        "success": True,
        "count": len(latest_ticks),
        "data": latest_ticks,
    }


# ==============================
# CANDLE DATA ENDPOINTS
# ==============================


@app.post("/market/candles")
async def receive_candles(batch: CandleBatch):
    key = f"{batch.symbol}:{batch.timeframe}"

    # Convert Pydantic candle objects into dictionaries
    candle_data = [
        candle.model_dump(mode="json")
        for candle in batch.candles
    ]

    # Validate and process incoming candles
    processed = process_candles(candle_data)

    # Store only valid candles
    market_candles[key] = {
        "symbol": batch.symbol,
        "timeframe": batch.timeframe,
        "count": processed["valid_count"],
        "total_received": processed["total_received"],
        "rejected_count": processed["rejected_count"],
        "candles": processed["candles"],
    }

    return {
        "success": True,
        "message": "Candles processed successfully",
        "symbol": batch.symbol,
        "timeframe": batch.timeframe,
        "total_received": processed["total_received"],
        "valid_count": processed["valid_count"],
        "rejected_count": processed["rejected_count"],
    }

class ExecutionStatusUpdate(BaseModel):
    status: str
    execution_result: Optional[dict] = None



@app.get("/market/candles")
async def get_all_candles():
    return {
        "success": True,
        "count": len(market_candles),
        "data": market_candles,
    }


@app.get("/market/candles/{symbol}/{timeframe}")
async def get_candles(symbol: str, timeframe: str):
    key = f"{symbol}:{timeframe}"

    candles = market_candles.get(key)

    if candles is None:
        return {
            "success": False,
            "message": "No candle data available",
        }

    return {
        "success": True,
        "data": candles,
    }


@app.get("/indicators/{symbol}/{timeframe}")
async def get_indicators(symbol: str, timeframe: str):
    key = f"{symbol}:{timeframe}"

    # Retrieve stored candle data
    candle_data = market_candles.get(key)

    if candle_data is None:
        return {
            "success": False,
            "message": "No candle data available for this symbol and timeframe",
            "symbol": symbol,
            "timeframe": timeframe,
        }

    candles = candle_data["candles"]

    if not candles:
        return {
            "success": False,
            "message": "No valid candles available for indicator calculation",
            "symbol": symbol,
            "timeframe": timeframe,
        }

    # Calculate all indicators
    indicators = calculate_indicator_snapshot(candles)

    return {
        "success": True,
        "symbol": symbol,
        "timeframe": timeframe,
        "candles_used": len(candles),
        "indicators": indicators,
    }


@app.get("/indicators/{symbol}")
async def get_multi_timeframe_indicators(symbol: str):
    timeframes = ["M1", "M5", "M15", "H1", "H4"]

    timeframe_candles = {}

    for timeframe in timeframes:
        key = f"{symbol}:{timeframe}"

        candle_data = market_candles.get(key)

        if candle_data is not None:
            timeframe_candles[timeframe] = candle_data["candles"]
        else:
            timeframe_candles[timeframe] = []

    if not any(timeframe_candles.values()):
        return {
            "success": False,
            "message": "No candle data available for this symbol",
            "symbol": symbol,
        }

    analysis = calculate_multi_timeframe_snapshot(
        timeframe_candles
    )

    return {
        "success": True,
        "symbol": symbol,
        "timeframes": analysis,
    }

@app.get("/smc/{symbol}/{timeframe}")
async def get_smc_analysis(symbol: str, timeframe: str):
    key = f"{symbol}:{timeframe}"

    candle_data = market_candles.get(key)

    if candle_data is None:
        return {
            "success": False,
            "message": "No candle data available for this symbol and timeframe",
            "symbol": symbol,
            "timeframe": timeframe,
        }

    candles = candle_data["candles"]

    if not candles:
        return {
            "success": False,
            "message": "No valid candles available for SMC analysis",
            "symbol": symbol,
            "timeframe": timeframe,
        }

    analysis = analyze_smc(candles)

    return {
        "success": True,
        "symbol": symbol,
        "timeframe": timeframe,
        "analysis": analysis,
    }

# ==============================
# TRADE EXECUTION ENDPOINTS
# ==============================

@app.get("/execution/pending/{symbol}")
async def fetch_pending_instructions(symbol: str):

    return get_pending_instructions(symbol)


@app.post("/execution/{instruction_id}/status")
async def report_execution_status(
    instruction_id: str,
    update: ExecutionStatusUpdate,
):

    return update_execution_status(
        instruction_id=instruction_id,
        status=update.status,
        execution_result=update.execution_result,
    )


@app.get("/execution/history")
async def fetch_execution_history():

    return get_execution_history()


class AccountSnapshot(BaseModel):
    symbol: str
    account_mode: int
    server: str
    company: str
    balance: float
    equity: float
    free_margin: float
    currency: str
    trade_allowed: bool
    bid: float
    ask: float
    tick_size: float
    tick_value: float
    min_volume: float
    max_volume: float
    volume_step: float
    open_positions: list[dict]
    timestamp: datetime



# ==============================
# MT5 ACCOUNT SNAPSHOT ENDPOINTS
# ==============================

@app.post("/account/snapshot")
async def receive_account_snapshot(
    snapshot: AccountSnapshot,
):
    account_snapshots[snapshot.symbol] = snapshot.model_dump(
        mode="json"
    )

    return {
        "success": True,
        "message": "Account snapshot received",
        "symbol": snapshot.symbol,
        "timestamp": snapshot.timestamp,
    }


@app.get("/account/snapshot/{symbol}")
async def get_account_snapshot(symbol: str):

    snapshot = account_snapshots.get(symbol)

    if snapshot is None:
        return {
            "success": False,
            "message": "No account snapshot available",
            "symbol": symbol,
        }

    return {
        "success": True,
        "data": snapshot,
    }
