from app.services.trade_engine import analyze_trade_opportunity
from app.services.risk_config_store import get_effective_risk_config
from app.services.strategy_config_store import get_effective_strategy_config
from app.services.smc_engine import analyze_smc
from app.services.multi_timeframe_engine import calculate_multi_timeframe_snapshot
from app.services.indicator_engine import calculate_indicator_snapshot
from app.services.market_data import process_candles
from app.services.ema_flow_engine import analyze_h4_flow
from app.services.strategy_engine import analyze_strategy
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from datetime import datetime
from math import isfinite
from typing import Optional

from app.api.backtesting import (
    router as backtesting_router,
    shutdown_backtest_runner,
)
from app.api.trade_history import router as trade_history_router
from app.api.risk import router as risk_router
from app.api.settings import router as settings_router
from app.api.strategy import router as strategy_router
from app.services.execution_engine import (
    create_instruction_from_approved_trade,
    get_pending_instructions,
    claim_pending_instruction,
    update_execution_status,
    get_execution_history,
)


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    try:
        yield
    finally:
        shutdown_backtest_runner()


app = FastAPI(
    title="Deriv Trading Platform",
    description="Automated trading platform for Deriv MT5 synthetic indices",
    version="0.3.0",
    lifespan=lifespan,
)
app.include_router(backtesting_router)
app.include_router(trade_history_router)
app.include_router(risk_router)
app.include_router(settings_router)
app.include_router(strategy_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=[chr(42)],
    allow_headers=[chr(42)],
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

class ExecutionClaimRequest(BaseModel):
    bridge_id: str


class ExecutionStatusUpdate(BaseModel):
    status: str
    execution_result: Optional[dict] = None
    bridge_id: str
    claim_token: str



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



@app.get("/ema-flow/{symbol}")
async def get_ema_flow(symbol: str):
    key = f"{symbol}:H4"
    candle_data = market_candles.get(key)

    if candle_data is None:
        return {
            "success": False,
            "stage": "MARKET_DATA",
            "message": "No H4 candle data available",
            "symbol": symbol,
            "timeframe": "H4",
        }

    all_candles = candle_data["candles"]

    # MT5 sends the currently forming candle last.
    # EMA Flow must use closed H4 candles only.
    closed_candles = all_candles[:-1]

    analysis = analyze_h4_flow(closed_candles)

    market_direction = analysis["market_direction"]
    is_consolidating = analysis["is_consolidating"]

    if (
        is_consolidating
        or market_direction not in ("BULLISH", "BEARISH")
    ):
        allowed_direction = "NO_NEW_ENTRIES"
    elif market_direction == "BULLISH":
        allowed_direction = "BUY_ONLY"
    else:
        allowed_direction = "SELL_ONLY"

    return {
        "success": True,
        "symbol": symbol,
        "timeframe": "H4",
        "strategy": "EMA_FLOW",
        "market_direction": market_direction,
        "is_consolidating": is_consolidating,
        "allowed_direction": allowed_direction,
        "candles_received": len(all_candles),
        "closed_candles_used": len(closed_candles),
        "analysis": analysis,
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


@app.post("/execution/claim/{symbol}")
async def claim_execution_instruction(
    symbol: str,
    request: ExecutionClaimRequest,
):
    return claim_pending_instruction(
        symbol=symbol,
        bridge_id=request.bridge_id,
    )


@app.post("/execution/{instruction_id}/status")
async def report_execution_status(
    instruction_id: str,
    update: ExecutionStatusUpdate,
):

    return update_execution_status(
        instruction_id=instruction_id,
        status=update.status,
        execution_result=update.execution_result,
        bridge_id=update.bridge_id,
        claim_token=update.claim_token,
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
    day_start_equity: float = Field(gt=0, allow_inf_nan=False)
    daily_pnl: float = Field(allow_inf_nan=False)
    trades_today: int = Field(ge=0)
    history_timestamp: datetime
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


def get_data_age_seconds(timestamp):
    if isinstance(timestamp, str):
        timestamp = datetime.fromisoformat(
            timestamp.replace("Z", "+00:00")
        )

    now = (
        datetime.now(timestamp.tzinfo)
        if timestamp.tzinfo
        else datetime.utcnow()
    )

    return (now - timestamp).total_seconds()


@app.post("/trade/analyze/{symbol}")
async def analyze_live_market(symbol: str):
    # 1. Retrieve MT5 tick
    tick = latest_ticks.get(symbol)

    if tick is None:
        return {
            "success": False,
            "stage": "MARKET_DATA",
            "message": "No market tick available",
        }

    # 2. Retrieve account snapshot
    snapshot = account_snapshots.get(symbol)

    if snapshot is None:
        return {
            "success": False,
            "stage": "ACCOUNT",
            "message": "No account snapshot available",
        }

    # 3. Enforce demo-only operation
    if snapshot["account_mode"] != 0:
        return {
            "success": False,
            "stage": "SAFETY",
            "message": "Trade analysis is restricted to demo accounts",
        }

    if not snapshot["trade_allowed"]:
        return {
            "success": False,
            "stage": "SAFETY",
            "message": "Trading is not allowed on this account",
        }

    # 4. Validate market and account data freshness
    tick_age = get_data_age_seconds(tick.timestamp)
    account_age = get_data_age_seconds(snapshot["timestamp"])

    if tick_age < -5 or tick_age > 15:
        return {
            "success": False,
            "stage": "MARKET_DATA",
            "message": "Market tick is stale or has an invalid timestamp",
            "tick_age_seconds": tick_age,
        }

    if account_age < -5 or account_age > 15:
        return {
            "success": False,
            "stage": "ACCOUNT",
            "message": "Account snapshot is stale or has an invalid timestamp",
            "account_age_seconds": account_age,
        }

    history_age = get_data_age_seconds(snapshot["history_timestamp"])
    if history_age < -5 or history_age > 15:
        return {
            "success": False,
            "stage": "ACCOUNT",
            "message": "Daily account history is stale or has an invalid timestamp",
            "history_age_seconds": history_age,
        }

    if (
        not isfinite(snapshot["day_start_equity"])
        or snapshot["day_start_equity"] <= 0
        or not isfinite(snapshot["daily_pnl"])
        or not isinstance(snapshot["trades_today"], int)
        or isinstance(snapshot["trades_today"], bool)
        or snapshot["trades_today"] < 0
    ):
        return {
            "success": False,
            "stage": "ACCOUNT",
            "message": "Invalid daily account history metrics",
        }

    if tick.bid <= 0 or tick.ask <= 0 or tick.ask < tick.bid:
        return {
            "success": False,
            "stage": "MARKET_DATA",
            "message": "Invalid bid or ask prices",
        }

    # 5. Retrieve required timeframe candles for the configured SMC entry mode
    effective_strategy_config = get_effective_strategy_config()
    entry_timeframe = effective_strategy_config["entry_timeframe"]
    required_timeframes = (
        ["H4", "M15"] if entry_timeframe == "M15" else ["H4", "M15", "M5"]
    )

    indicator_data = {}
    smc_data = {}

    for timeframe in required_timeframes:
        key = f"{symbol}:{timeframe}"
        candle_data = market_candles.get(key)

        if candle_data is None:
            return {
                "success": False,
                "stage": "MARKET_DATA",
                "message": f"Missing {timeframe} candle data",
            }

        # Exclude the currently forming MT5 candle from strategy analysis.
        # Keep the original market_candles data unchanged for charts and feeds.
        candles = candle_data["candles"][:-1]

        if len(candles) < 50:
            return {
                "success": False,
                "stage": "MARKET_DATA",
                "message": f"Insufficient {timeframe} candles",
                "candles_available": len(candles),
                "candles_required": 50,
            }

        # Calculate indicators
        indicators = calculate_indicator_snapshot(candles)

        indicator_data[timeframe] = {
            "ema20": indicators["ema"]["ema_20"],
            "ema50": indicators["ema"]["ema_50"],
            "rsi": indicators["rsi"],
            "atr": indicators["atr"],
        }

        # Calculate SMC analysis
        smc_data[timeframe] = analyze_smc(candles)

    # 6. Determine trading direction
    strategy_result = analyze_strategy(
        symbol=symbol,
        indicator_data=indicator_data,
        smc_data=smc_data,
        entry_timeframe=entry_timeframe,
    )

    if not strategy_result["success"]:
        return {
            "success": False,
            "stage": "STRATEGY",
            "message": strategy_result["message"],
        }

    direction = strategy_result["trade_signal"]

    if direction not in ["BUY", "SELL"]:
        return {
            "success": True,
            "status": "NO_TRADE",
            "symbol": symbol,
            "strategy": strategy_result,
            "message": "No valid trading opportunity identified",
        }

    # 7. Build market data using actual MT5 specifications
    entry_price = tick.ask if direction == "BUY" else tick.bid

    market_data = {
        "entry_price": entry_price,
        "tick_size": snapshot["tick_size"],
        "tick_value": snapshot["tick_value"],
        "min_volume": snapshot["min_volume"],
        "max_volume": snapshot["max_volume"],
        "volume_step": snapshot["volume_step"],
    }

    # 8. Build account data
    account_data = {
        "balance": snapshot["balance"],
    }

    # 9. Build trading state
    open_positions = snapshot["open_positions"]

    if not isinstance(open_positions, list):
        return {
            "success": False,
            "stage": "ACCOUNT",
            "message": "Invalid open positions data",
        }

    daily_loss_percentage = max(
        0.0,
        -snapshot["daily_pnl"] / snapshot["day_start_equity"] * 100,
    )

    current_trading_state = {
        "open_trades": len(open_positions),
        "trades_today": snapshot["trades_today"],
        "daily_loss_percentage": daily_loss_percentage,
    }

    # 10. Run complete strategy and risk assessment
    effective_risk_config = get_effective_risk_config()
    result = analyze_trade_opportunity(
        symbol=symbol,
        indicator_data=indicator_data,
        smc_data=smc_data,
        account_data=account_data,
        risk_config=effective_risk_config,
        market_data=market_data,
        trading_state=current_trading_state,
        strategy_result=strategy_result,
        entry_timeframe=entry_timeframe,
    )

    response = {
    "success": result["success"],
    "status": result["status"],
    "symbol": symbol,
    "account_mode": "DEMO",
    "risk_config": effective_risk_config,
    "strategy_config": effective_strategy_config,
    "strategy": result.get("strategy"),
    "risk_assessment": result.get("risk_assessment"),
    "message": result["message"],
}

    # Create an execution instruction only for approved trades
    if result["status"] == "APPROVED":
        instruction_result = create_instruction_from_approved_trade(
            result
        )

        response["execution_instruction"] = instruction_result

    return response


# EMA Flow routes
from app.api.ema_flow import router as ema_flow_router
app.include_router(ema_flow_router)

# Independent EMA Flow historical analysis replay (no trade simulation)
from app.api.backtesting_ema_flow import router as backtesting_ema_flow_router
app.include_router(backtesting_ema_flow_router)
