"""FastAPI router for historical backtesting metadata, runs, and results."""

from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from app.services.backtesting_runner import (
    BacktestCapacityError,
    BacktestConflictError,
    BacktestNotFoundError,
    BacktestNotReadyError,
    BacktestRunner,
    get_backtesting_metadata,
)

router = APIRouter(prefix="/backtesting", tags=["backtesting"])

_default_runner: BacktestRunner | None = None


def get_backtest_runner() -> BacktestRunner:
    global _default_runner
    if _default_runner is None:
        _default_runner = BacktestRunner()
    return _default_runner


def shutdown_backtest_runner() -> None:
    global _default_runner
    if _default_runner is not None:
        _default_runner.shutdown(wait=False)
        _default_runner = None


class CreateBacktestRunRequest(BaseModel):
    """Validated request body for creating a historical backtest run.

    ``extra="forbid"`` rejects any client attempt to override broker symbol
    specifications (``tick_size``, ``tick_value``, ``point_size``, volume limits).
    """

    model_config = ConfigDict(extra="forbid")

    strategy_id: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    start_date: date
    end_date: date
    initial_balance: float = Field(gt=0, allow_inf_nan=False)
    risk_per_trade: float = Field(gt=0, le=1.0, allow_inf_nan=False)
    risk_reward_ratio: float = Field(gt=0, allow_inf_nan=False)
    max_daily_loss: float = Field(gt=0, le=3.0, allow_inf_nan=False)
    max_open_trades: int = Field(ge=1)
    max_trades_per_day: int = Field(ge=1)
    commission_per_lot: float = Field(default=0.0, ge=0.0, allow_inf_nan=False)
    entry_timeframe: str | None = None
    range_filter: str | None = None
    sizing_mode: str | None = None
    fixed_lot_size: float | None = Field(default=None, gt=0.0, allow_inf_nan=False)
    no_swing_fixed_lot_size: float | None = Field(
        default=None, gt=0.0, allow_inf_nan=False
    )


@router.get("/metadata")
def read_backtesting_metadata(
    runner: BacktestRunner = Depends(get_backtest_runner),
):
    return get_backtesting_metadata(
        data_directory=runner.data_directory,
        registry=runner.registry,
    )


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED)
def create_backtesting_run(
    payload: CreateBacktestRunRequest,
    runner: BacktestRunner = Depends(get_backtest_runner),
):
    try:
        return runner.submit_run(
            strategy_id=payload.strategy_id,
            symbol=payload.symbol,
            start_date=payload.start_date,
            end_date=payload.end_date,
            initial_balance=payload.initial_balance,
            risk_per_trade=payload.risk_per_trade,
            risk_reward_ratio=payload.risk_reward_ratio,
            max_daily_loss=payload.max_daily_loss,
            max_open_trades=payload.max_open_trades,
            max_trades_per_day=payload.max_trades_per_day,
            commission_per_lot=payload.commission_per_lot,
            entry_timeframe=payload.entry_timeframe,
            range_filter=payload.range_filter,
            sizing_mode=payload.sizing_mode,
            fixed_lot_size=payload.fixed_lot_size,
            no_swing_fixed_lot_size=payload.no_swing_fixed_lot_size,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except BacktestCapacityError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc


@router.get("/runs/{run_id}")
def read_backtesting_run_status(
    run_id: str,
    runner: BacktestRunner = Depends(get_backtest_runner),
):
    try:
        return runner.get_run_status(run_id)
    except BacktestNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.get("/runs/{run_id}/progress")
def read_backtesting_run_progress(
    run_id: str,
    runner: BacktestRunner = Depends(get_backtest_runner),
):
    try:
        return runner.get_run_progress(run_id)
    except BacktestNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.post("/runs/{run_id}/cancel")
def cancel_backtesting_run(
    run_id: str,
    runner: BacktestRunner = Depends(get_backtest_runner),
):
    try:
        return runner.cancel_run(run_id)
    except BacktestNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except BacktestConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get("/runs/{run_id}/results")
def read_backtesting_run_results(
    run_id: str,
    runner: BacktestRunner = Depends(get_backtest_runner),
):
    try:
        return runner.get_run_results(run_id)
    except BacktestNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except BacktestNotReadyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get("/runs/{run_id}/candles")
def read_backtesting_run_candles(
    run_id: str,
    offset: int | None = Query(default=None, ge=0),
    limit: int = Query(default=500, ge=1, le=2000),
    center_timestamp: str | None = Query(default=None),
    runner: BacktestRunner = Depends(get_backtest_runner),
):
    try:
        return runner.get_run_candles(
            run_id,
            offset=offset,
            limit=limit,
            center_timestamp=center_timestamp,
        )
    except BacktestNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
