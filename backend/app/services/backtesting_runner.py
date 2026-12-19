"""Asynchronous background runner and catalog for historical backtesting."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
import threading
from time import perf_counter
from typing import Any
from uuid import uuid4

from app.services.backtesting_account import (
    BacktestAccountConfig,
    BacktestSymbolSpec,
)
from app.services.backtesting_data import TIMEFRAMES, load_historical_candles
from app.services.backtesting_replay import BacktestingReplay
from app.services.backtesting_strategy import (
    BacktestExecutionConfig,
    BacktestingStrategy,
    DEFAULT_STRATEGY_REGISTRY,
    StrategyRegistry,
)
from app.services.risk_config_store import get_effective_risk_config
from app.services.risk_manager import DEFAULT_RISK_CONFIG, validate_fixed_volume
from app.services.strategy_config_store import (
    ALLOWED_ENTRY_TIMEFRAMES,
    get_effective_strategy_config,
)


DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "backtesting"
PROGRESS_PUBLISH_INTERVAL = 250
MAX_RECENT_EVENTS = 50
MAX_REPLAY_CANDLES = 500

# Explicit, broker-verified symbol specifications. Never guess missing specs.
VERIFIED_SYMBOL_SPECS: dict[str, dict[str, float]] = {
    "Volatility 25 Index": {
        "point_size": 0.001,
        "tick_size": 0.001,
        "tick_value": 0.001,
        "min_volume": 0.50,
        "max_volume": 400.0,
        "volume_step": 0.01,
    },
}

STRATEGY_DISPLAY_NAMES: dict[str, str] = {
    "smc": "Multi-Timeframe SMC",
}


class BacktestNotFoundError(KeyError):
    """Raised when a requested backtest run ID does not exist."""


class BacktestCapacityError(RuntimeError):
    """Raised when the maximum number of concurrent backtest runs is reached."""


class BacktestNotReadyError(RuntimeError):
    """Raised when results are requested for an incomplete or failed run."""

    def __init__(self, message: str, *, status: str, error: str | None = None):
        super().__init__(message)
        self.status = status
        self.error = error


class BacktestConflictError(RuntimeError):
    """Raised when a run cannot be cancelled because it is already terminal."""


class _BacktestCancelled(Exception):
    """Internal signal raised when an individual run is cancelled."""


def _serialize_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _serialize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_serialize_value(v) for v in value]
    return value


def get_backtesting_metadata(
    *,
    data_directory: Path | None = None,
    registry: StrategyRegistry | None = None,
) -> dict[str, Any]:
    """Return registered strategies, available datasets, and verified specs."""
    active_dir = data_directory or DEFAULT_DATA_DIR
    active_registry = registry or DEFAULT_STRATEGY_REGISTRY

    strategies = []
    for strategy_id in active_registry.list_ids():
        strategy = active_registry.get(strategy_id)
        entry: dict[str, Any] = {
            "strategy_id": strategy.strategy_id,
            "display_name": STRATEGY_DISPLAY_NAMES.get(
                strategy.strategy_id, strategy.strategy_id
            ),
            "required_timeframes": list(strategy.required_timeframes),
            "decision_timeframe": strategy.decision_timeframe,
        }
        if strategy.strategy_id == "smc":
            entry["supported_entry_timeframes"] = list(ALLOWED_ENTRY_TIMEFRAMES)
            entry["default_entry_timeframe"] = get_effective_strategy_config()["entry_timeframe"]
        strategies.append(entry)

    ema_flow_timeframes = [
        tf for tf in ("M5", "M15")
        if (active_dir / f"Volatility_25_Index_{tf}.csv").is_file()
    ]
    has_ema_flow_data = (
        (active_dir / "Volatility_25_Index_H4.csv").is_file()
        and bool(ema_flow_timeframes)
    )
    if has_ema_flow_data:
        strategies.append({
            "strategy_id": "ema_flow",
            "display_name": "EMA Flow",
            "required_timeframes": ["H4"],
            "decision_timeframe": "M5",
            "supported_entry_timeframes": ema_flow_timeframes,
            "default_entry_timeframe": (
                "M5" if "M5" in ema_flow_timeframes
                else ema_flow_timeframes[0]
            ),
        })
        strategies.append({
            "strategy_id": "indicator_ema_crossover",
            "display_name": "Indicator EMA Crossover",
            "required_timeframes": ["H4", *ema_flow_timeframes],
            "decision_timeframe": (
                "M5" if "M5" in ema_flow_timeframes
                else ema_flow_timeframes[0]
            ),
            "supported_entry_timeframes": ema_flow_timeframes,
            "default_entry_timeframe": (
                "M5" if "M5" in ema_flow_timeframes
                else ema_flow_timeframes[0]
            ),
            "supported_range_filters": ["BASELINE", "A", "B", "C"],
            "default_range_filter": "BASELINE",
        })

    instruments = []
    for symbol, spec in sorted(VERIFIED_SYMBOL_SPECS.items()):
        available_timeframes = []
        timeframe_bounds: dict[str, dict[str, str | int | None]] = {}
        for tf in TIMEFRAMES:
            csv_path = active_dir / f"{symbol.replace(' ', '_')}_{tf}.csv"
            if not csv_path.is_file():
                continue
            loaded = load_historical_candles(active_dir, symbol, tf)
            if loaded["valid_count"] <= 0:
                continue
            available_timeframes.append(tf)
            timeframe_bounds[tf] = {
                "candles": loaded["valid_count"],
                "start": loaded["start"].isoformat() if loaded["start"] else None,
                "end": loaded["end"].isoformat() if loaded["end"] else None,
            }

        if "M1" not in available_timeframes:
            continue

        instruments.append({
            "symbol": symbol,
            "timeframes": available_timeframes,
            "date_bounds": {
                "start": timeframe_bounds["M1"]["start"],
                "end": timeframe_bounds["M1"]["end"],
            },
            "timeframe_bounds": timeframe_bounds,
            "symbol_spec": dict(spec),
        })

    effective_risk = get_effective_risk_config()
    return {
        "strategies": strategies,
        "instruments": instruments,
        "risk_defaults": {
            "initial_balance": 10000.0,
            "commission_per_lot": 0.0,
            **effective_risk,
        },
        "risk_constraints": {
            "risk_per_trade": {"min": 0.01, "max": 1.0},
            "risk_reward_ratio": {"min": 0.1},
            "max_daily_loss": {"min": 0.01, "max": 3.0},
            "max_open_trades": {"min": 1, "type": "int"},
            "max_trades_per_day": {"min": 1, "type": "int"},
            "initial_balance": {"gt": 0},
            "commission_per_lot": {"min": 0.0},
            "sizing_modes": ["RISK_BASED", "FIXED_LOT"],
        },
    }


class BacktestRunner:
    """Manages bounded background execution of historical backtests."""

    def __init__(
        self,
        *,
        data_directory: Path | None = None,
        registry: StrategyRegistry | None = None,
        max_concurrent_runs: int = 2,
        max_retained_runs: int = 20,
    ) -> None:
        if max_concurrent_runs < 1:
            raise ValueError("max_concurrent_runs must be at least 1")
        if max_retained_runs < 1:
            raise ValueError("max_retained_runs must be at least 1")

        self.data_directory = data_directory or DEFAULT_DATA_DIR
        self.registry = registry or DEFAULT_STRATEGY_REGISTRY
        self.max_concurrent_runs = max_concurrent_runs
        self.max_retained_runs = max_retained_runs

        self._lock = threading.Lock()
        self._runs: dict[str, dict[str, Any]] = {}
        self._shutdown_event = threading.Event()
        self._executor = ThreadPoolExecutor(
            max_workers=max_concurrent_runs,
            thread_name_prefix="backtest-worker",
        )

    def submit_run(
        self,
        *,
        strategy_id: str,
        symbol: str,
        start_date: date,
        end_date: date,
        initial_balance: float,
        risk_per_trade: float,
        risk_reward_ratio: float,
        max_daily_loss: float,
        max_open_trades: int,
        max_trades_per_day: int,
        commission_per_lot: float = 0.0,
        entry_timeframe: str | None = None,
        range_filter: str | None = None,
        sizing_mode: str | None = None,
        fixed_lot_size: float | None = None,
        no_swing_fixed_lot_size: float | None = None,
    ) -> dict[str, Any]:
        if self._shutdown_event.is_set():
            raise BacktestCapacityError("Backtesting runner is shutting down")

        if start_date > end_date:
            raise ValueError("start_date must be on or before end_date")

        resolved_entry_tf: str | None = None
        resolved_range_filter: str | None = None
        run_strategy: BacktestingStrategy | str
        strategy_required_timeframes: tuple[str, ...]
        decision_timeframe: str

        if strategy_id == "indicator_ema_crossover":
            from app.services.backtesting_indicator_ema_crossover import (
                ALLOWED_RANGE_FILTERS,
            )

            resolved_entry_tf = entry_timeframe or "M5"
            if resolved_entry_tf not in ("M5", "M15"):
                raise ValueError(
                    "Indicator EMA Crossover entry_timeframe must be M5 or M15"
                )
            resolved_range_filter = (range_filter or "BASELINE").upper().strip()
            if resolved_range_filter not in ALLOWED_RANGE_FILTERS:
                raise ValueError(
                    f"range_filter must be one of {list(ALLOWED_RANGE_FILTERS)}"
                )
            if no_swing_fixed_lot_size is not None:
                raise ValueError(
                    "no_swing_fixed_lot_size is only configurable for EMA Flow"
                )
            run_strategy = "indicator_ema_crossover"
            strategy_required_timeframes = ("H4", resolved_entry_tf)
            decision_timeframe = resolved_entry_tf

        elif strategy_id == "ema_flow":
            resolved_entry_tf = entry_timeframe or "M5"
            if resolved_entry_tf not in ("M5", "M15"):
                raise ValueError("EMA Flow entry_timeframe must be M5 or M15")
            run_strategy = "ema_flow"
            strategy_required_timeframes = ("H4", resolved_entry_tf)
            decision_timeframe = resolved_entry_tf

        else:
            try:
                strategy = self.registry.get(strategy_id)
            except (KeyError, ValueError) as exc:
                raise ValueError(str(exc)) from exc

            run_strategy = strategy.strategy_id
            strategy_required_timeframes = strategy.required_timeframes
            decision_timeframe = strategy.decision_timeframe

            if strategy.strategy_id == "smc":
                from app.services.backtesting_smc_strategy import SMCStrategy

                resolved_entry_tf = (
                    entry_timeframe
                    if entry_timeframe is not None
                    else get_effective_strategy_config()["entry_timeframe"]
                )
                if resolved_entry_tf not in ALLOWED_ENTRY_TIMEFRAMES:
                    raise ValueError(
                        f"entry_timeframe must be one of {list(ALLOWED_ENTRY_TIMEFRAMES)}"
                    )
                strategy = SMCStrategy(entry_timeframe=resolved_entry_tf)
                run_strategy = strategy
                strategy_required_timeframes = strategy.required_timeframes
                decision_timeframe = strategy.decision_timeframe
            elif entry_timeframe is not None:
                raise ValueError(
                    f"entry_timeframe is not configurable for strategy '{strategy.strategy_id}'"
                )

            if no_swing_fixed_lot_size is not None:
                raise ValueError(
                    "no_swing_fixed_lot_size is only configurable for EMA Flow"
                )

        # Validate symbol against verified specifications and available CSVs.
        if symbol not in VERIFIED_SYMBOL_SPECS:
            raise ValueError(
                f"Unsupported or unverified backtesting symbol: '{symbol}'"
            )

        required_tfs = tuple(
            dict.fromkeys(("M1", *strategy_required_timeframes))
        )
        for tf in required_tfs:
            csv_path = self.data_directory / f"{symbol.replace(' ', '_')}_{tf}.csv"
            if not csv_path.is_file():
                raise ValueError(
                    f"Missing historical dataset for {symbol} ({tf})"
                )

        spec_dict = VERIFIED_SYMBOL_SPECS[symbol]

        resolved_no_swing_volume = None
        if strategy_id == "ema_flow":
            resolved_no_swing_volume = (
                spec_dict["min_volume"]
                if no_swing_fixed_lot_size is None
                else no_swing_fixed_lot_size
            )
            no_swing_check = validate_fixed_volume(
                fixed_lot_size=resolved_no_swing_volume,
                min_volume=spec_dict["min_volume"],
                max_volume=spec_dict["max_volume"],
                volume_step=spec_dict["volume_step"],
            )
            if not no_swing_check["valid"]:
                raise ValueError(
                    f"Invalid EMA Flow no-swing fixed lot size: "
                    f"{no_swing_check['message']}"
                )

        symbol_spec = BacktestSymbolSpec(
            tick_size=spec_dict["tick_size"],
            tick_value=spec_dict["tick_value"],
            min_volume=spec_dict["min_volume"],
            max_volume=spec_dict["max_volume"],
            volume_step=spec_dict["volume_step"],
            commission_per_lot=commission_per_lot,
        )
        effective_risk = get_effective_risk_config()
        if strategy_id == "ema_flow":
            # EMA Flow uses risk-based sizing whenever a confirmed swing
            # provides a protective stop. No-swing entries use the separate
            # no_swing_fixed_lot_size execution setting.
            resolved_sizing_mode = "RISK_BASED"
            resolved_fixed_lot = None
        else:
            resolved_sizing_mode = (
                sizing_mode
                if sizing_mode is not None
                else effective_risk["sizing_mode"]
            )
            resolved_fixed_lot = (
                fixed_lot_size
                if sizing_mode is not None
                else effective_risk["fixed_lot_size"]
            )
        if resolved_sizing_mode == "FIXED_LOT":
            fixed_check = validate_fixed_volume(
                fixed_lot_size=resolved_fixed_lot,
                min_volume=spec_dict["min_volume"],
                max_volume=spec_dict["max_volume"],
                volume_step=spec_dict["volume_step"],
            )
            if not fixed_check["valid"]:
                raise ValueError(fixed_check["message"])

        risk_config = {
            "risk_per_trade": risk_per_trade,
            "risk_reward_ratio": risk_reward_ratio,
            "max_daily_loss": max_daily_loss,
            "max_open_trades": max_open_trades,
            "max_trades_per_day": max_trades_per_day,
            "sizing_mode": resolved_sizing_mode,
            "fixed_lot_size": resolved_fixed_lot,
        }
        account_config = BacktestAccountConfig(
            initial_balance=initial_balance,
            symbol_spec=symbol_spec,
            risk_config=risk_config,
        )
        execution_config = BacktestExecutionConfig(
            point_size=spec_dict["point_size"],
            risk_reward_ratio=risk_reward_ratio,
        )

        run_id = uuid4().hex[:12]
        config_payload = {
            "strategy_id": strategy_id,
            "entry_timeframe": resolved_entry_tf,
            "range_filter": resolved_range_filter,
            "decision_timeframe": decision_timeframe,
            "no_swing_fixed_lot_size": resolved_no_swing_volume,
            "symbol": symbol,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "initial_balance": float(initial_balance),
            "commission_per_lot": float(commission_per_lot),
            "risk_config": dict(risk_config),
            "symbol_spec": dict(spec_dict),
        }

        with self._lock:
            if self._shutdown_event.is_set():
                raise BacktestCapacityError("Backtesting runner is shutting down")

            active_count = sum(
                1
                for r in self._runs.values()
                if r["status"] in ("PENDING", "RUNNING")
            )
            if active_count >= self.max_concurrent_runs:
                raise BacktestCapacityError(
                    f"Maximum concurrent backtest runs ({self.max_concurrent_runs}) reached"
                )

            while len(self._runs) >= self.max_retained_runs:
                evict_id = next(
                    (
                        rid
                        for rid, r in self._runs.items()
                        if r["status"] in ("COMPLETED", "FAILED", "CANCELLED")
                    ),
                    None,
                )
                if evict_id is None:
                    raise BacktestCapacityError(
                        f"Maximum retained backtest runs ({self.max_retained_runs}) reached"
                    )
                del self._runs[evict_id]

            self._runs[run_id] = {
                "run_id": run_id,
                "status": "PENDING",
                "config": config_payload,
                "processed_candles": 0,
                "total_candles": 0,
                "progress_pct": 0.0,
                "elapsed_seconds": 0.0,
                "started_perf": None,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": None,
                "error": None,
                "results": None,
                "progress_snapshot": None,
                "cancel_event": threading.Event(),
                "future": None,
            }

            try:
                future = self._executor.submit(
                    self._execute_run,
                    run_id,
                    strategy_or_id=run_strategy,
                    required_tfs=required_tfs,
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    execution_config=execution_config,
                    account_config=account_config,
                    config_payload=config_payload,
                )
                self._runs[run_id]["future"] = future
            except Exception as exc:
                self._runs.pop(run_id, None)
                raise BacktestCapacityError("Failed to schedule backtest run") from exc

        return self.get_run_status(run_id)

    def _execute_run(
        self,
        run_id: str,
        *,
        strategy_or_id: BacktestingStrategy | str,
        required_tfs: tuple[str, ...],
        symbol: str,
        start_date: date,
        end_date: date,
        execution_config: BacktestExecutionConfig,
        account_config: BacktestAccountConfig,
        config_payload: dict[str, Any],
    ) -> None:
        started_perf = perf_counter()
        with self._lock:
            run = self._runs[run_id]
            cancel_event: threading.Event = run["cancel_event"]
            if cancel_event.is_set() or run["status"] == "CANCELLED":
                run["status"] = "CANCELLED"
                run["finished_at"] = datetime.now(timezone.utc).isoformat()
                run["error"] = None
                return
            run["status"] = "RUNNING"
            run["started_perf"] = started_perf

        try:
            if self._shutdown_event.is_set():
                raise RuntimeError("Backtest cancelled during shutdown")
            if cancel_event.is_set():
                raise _BacktestCancelled()

            start_dt = datetime.combine(start_date, time.min)
            end_exclusive = datetime.combine(
                end_date + timedelta(days=1), time.min
            )

            bounded_data: dict[str, list[dict[str, Any]]] = {}
            for tf in required_tfs:
                loaded = load_historical_candles(self.data_directory, symbol, tf)
                bounded_data[tf] = [
                    c
                    for c in loaded["candles"]
                    if c["timestamp"] < end_exclusive
                ]

            tradable_m1 = [
                c
                for c in bounded_data["M1"]
                if start_dt <= c["timestamp"] < end_exclusive
            ]
            if not tradable_m1:
                raise ValueError(
                    f"No M1 candles found for {symbol} between "
                    f"{start_date.isoformat()} and {end_date.isoformat()}"
                )

            total_candles = len(tradable_m1)
            with self._lock:
                self._runs[run_id]["total_candles"] = total_candles

            if config_payload["strategy_id"] == "indicator_ema_crossover":
                from app.services.backtesting_indicator_ema_crossover import (
                    IndicatorEMACrossoverReplay,
                )

                iec_replay = IndicatorEMACrossoverReplay(
                    timeframe_data=bounded_data,
                    entry_timeframe=config_payload["entry_timeframe"],
                    range_filter=config_payload["range_filter"] or "BASELINE",
                    symbol=symbol,
                    execution_config=execution_config,
                    account_config=account_config,
                    start_time=start_dt,
                    end_exclusive=end_exclusive,
                )
                iec_replay.warm_up(start_dt)

                all_candles = []
                replay_candles = deque(maxlen=MAX_REPLAY_CANDLES)
                recent_events = deque(maxlen=MAX_RECENT_EVENTS)

                for idx, candle in enumerate(tradable_m1, start=1):
                    if self._shutdown_event.is_set():
                        raise RuntimeError("Backtest cancelled during shutdown")
                    if cancel_event.is_set():
                        raise _BacktestCancelled()

                    decision_time = candle["timestamp"] + timedelta(minutes=1)
                    step_events = iec_replay.process_m1_candle(candle)
                    candle_payload = {
                        "timestamp": candle["timestamp"].isoformat(),
                        "open": float(candle["open"]),
                        "high": float(candle["high"]),
                        "low": float(candle["low"]),
                        "close": float(candle["close"]),
                    }
                    all_candles.append(candle_payload)
                    replay_candles.append(candle_payload)

                    for opened in step_events["opened"]:
                        recent_events.append({
                            "event_type": "ENTRY",
                            "trade_id": opened["trade_id"],
                            "symbol": opened["symbol"],
                            "direction": opened["direction"],
                            "price": opened["entry_price"],
                            "stop_loss": opened["stop_loss"],
                            "take_profit": opened["take_profit"],
                            "volume": opened.get("volume"),
                            "timestamp": opened["entry_timestamp"],
                            "exit_reason": None,
                            "realized_pnl": None,
                        })
                    for closed in step_events["closed"]:
                        recent_events.append({
                            "event_type": "EXIT",
                            "trade_id": closed["trade_id"],
                            "symbol": closed["symbol"],
                            "direction": closed["direction"],
                            "price": closed["exit_price"],
                            "stop_loss": closed["stop_loss"],
                            "take_profit": closed["take_profit"],
                            "volume": closed.get("volume"),
                            "timestamp": closed["exit_timestamp"],
                            "exit_reason": closed["exit_reason"],
                            "realized_pnl": closed.get("realized_pnl"),
                        })

                    if idx % PROGRESS_PUBLISH_INTERVAL == 0 or idx == total_candles:
                        summary_so_far = iec_replay.build_summary()
                        perf = summary_so_far["performance"]
                        acct = summary_so_far["account"]
                        snapshot_payload = {
                            "current_timestamp": decision_time.isoformat(),
                            "balance": acct["balance"],
                            "equity": acct["equity"],
                            "unrealized_pnl": acct["unrealized_pnl"],
                            "current_drawdown": acct["max_drawdown"],
                            "current_drawdown_pct": acct["max_drawdown_pct"],
                            "max_drawdown": acct["max_drawdown"],
                            "max_drawdown_pct": acct["max_drawdown_pct"],
                            "closed_trades": perf["total_trades"],
                            "winning_trades": perf["winning_trades"],
                            "losing_trades": perf["losing_trades"],
                            "win_rate": perf["win_rate"],
                            "open_trades_count": 1 if iec_replay.open_trade else 0,
                            "active_positions": (
                                [
                                    {
                                        "trade_id": iec_replay.open_trade["trade_id"],
                                        "direction": iec_replay.open_trade["direction"],
                                        "entry_price": iec_replay.open_trade["entry_price"],
                                        "stop_loss": iec_replay.open_trade["stop_loss"],
                                        "take_profit": iec_replay.open_trade["take_profit"],
                                        "entry_timestamp": iec_replay.open_trade["entry_timestamp"],
                                        "volume": iec_replay.open_trade["volume"],
                                    }
                                ]
                                if iec_replay.open_trade is not None
                                else []
                            ),
                            "candles": list(replay_candles),
                            "equity_curve": list(summary_so_far["equity_curve"]),
                            "recent_events": list(recent_events),
                        }
                        with self._lock:
                            run = self._runs[run_id]
                            run["processed_candles"] = idx
                            run["progress_pct"] = round((idx / total_candles) * 100.0, 2)
                            run["elapsed_seconds"] = round(perf_counter() - started_perf, 3)
                            run["progress_snapshot"] = snapshot_payload

                final_summary = iec_replay.build_summary()
                elapsed_total = round(perf_counter() - started_perf, 3)
                results_payload = {
                    "mode": "HISTORICAL_SIMULATION",
                    "run_id": run_id,
                    "config": config_payload,
                    "decision_count": iec_replay.decision_count,
                    "processed_candles": total_candles,
                    "elapsed_seconds": elapsed_total,
                    "performance": final_summary["performance"],
                    "account": final_summary["account"],
                    "signal_stats": final_summary["signal_stats"],
                    "swing_stats": final_summary["swing_stats"],
                    "no_swing_stats": final_summary["no_swing_stats"],
                    "data_validation": final_summary["data_validation"],
                    "counts": {
                        "closed_trades": len(final_summary["closed_trades"]),
                        "open_trades": len(final_summary["open_trades"]),
                        "pending_signals": 0,
                        "rejected_trades": len(final_summary["rejected_trades"]),
                        "filtered_signals": len(final_summary["filtered_signals"]),
                        "skipped_signals": len(final_summary["skipped_signals"]),
                    },
                    "closed_trades": final_summary["closed_trades"],
                    "open_trades": final_summary["open_trades"],
                    "pending_signals": [],
                    "rejected_trades": final_summary["rejected_trades"],
                    "filtered_signals": final_summary["filtered_signals"],
                    "skipped_signals": final_summary["skipped_signals"],
                    "candles": list(replay_candles),
                    "equity_curve": final_summary["equity_curve"],
                }
                with self._lock:
                    run = self._runs[run_id]
                    run["status"] = "COMPLETED"
                    run["processed_candles"] = total_candles
                    run["progress_pct"] = 100.0
                    run["elapsed_seconds"] = elapsed_total
                    run["finished_at"] = datetime.now(timezone.utc).isoformat()
                    run["all_candles"] = all_candles
                    run["results"] = results_payload
                return

            if config_payload["strategy_id"] == "ema_flow":
                from app.services.backtesting_ema_flow_trade_replay import (
                    EMAFlowTradeBacktestingReplay,
                )

                replay = EMAFlowTradeBacktestingReplay(
                    timeframe_data=bounded_data,
                    entry_timeframe=config_payload["entry_timeframe"],
                    symbol=symbol,
                    execution_config=execution_config,
                    account_config=account_config,
                    no_swing_fixed_volume=config_payload[
                        "no_swing_fixed_lot_size"
                    ],
                )
                replay.warm_up(start_dt)
            else:
                replay = BacktestingReplay(
                    timeframe_data=bounded_data,
                    symbol=symbol,
                    strategy=strategy_or_id,
                    registry=self.registry,
                    execution_config=execution_config,
                    account_config=account_config,
                )

                # Preserve the existing generic and SMC warm-up path.
                replay.advance(start_dt, allow_trading=False)

            equity_curve: list[dict[str, Any]] = []
            all_candles: list[dict[str, Any]] = []
            replay_candles: deque[dict[str, Any]] = deque(
                maxlen=MAX_REPLAY_CANDLES
            )
            recent_events: deque[dict[str, Any]] = deque(
                maxlen=MAX_RECENT_EVENTS
            )
            sample_interval = max(1, total_candles // 500)

            for idx, candle in enumerate(tradable_m1, start=1):
                if self._shutdown_event.is_set():
                    raise RuntimeError("Backtest cancelled during shutdown")
                if cancel_event.is_set():
                    raise _BacktestCancelled()

                decision_time = candle["timestamp"] + timedelta(minutes=1)
                step = replay.advance(decision_time)
                candle_payload = {
                    "timestamp": candle["timestamp"].isoformat(),
                    "open": float(candle["open"]),
                    "high": float(candle["high"]),
                    "low": float(candle["low"]),
                    "close": float(candle["close"]),
                }
                all_candles.append(candle_payload)
                replay_candles.append(candle_payload)
                exec_info = step.get("execution") or {}
                acct = step.get("account")

                for opened in exec_info.get("opened", ()):
                    recent_events.append({
                        "event_type": "ENTRY",
                        "trade_id": opened["trade_id"],
                        "symbol": opened["symbol"],
                        "direction": opened["direction"],
                        "price": opened["entry_price"],
                        "stop_loss": opened["stop_loss"],
                        "take_profit": opened["take_profit"],
                        "volume": opened.get("volume"),
                        "timestamp": _serialize_value(opened["entry_timestamp"]),
                        "exit_reason": None,
                        "realized_pnl": None,
                    })

                for closed in exec_info.get("closed", ()):
                    recent_events.append({
                        "event_type": "EXIT",
                        "trade_id": closed["trade_id"],
                        "symbol": closed["symbol"],
                        "direction": closed["direction"],
                        "price": closed["exit_price"],
                        "stop_loss": closed["stop_loss"],
                        "take_profit": closed["take_profit"],
                        "volume": closed.get("volume"),
                        "timestamp": _serialize_value(closed["exit_timestamp"]),
                        "exit_reason": closed["exit_reason"],
                        "realized_pnl": closed.get("realized_pnl"),
                    })

                has_trade_event = bool(
                    exec_info.get("opened") or exec_info.get("closed")
                )
                if acct is not None and (
                    idx == 1
                    or idx == total_candles
                    or idx % sample_interval == 0
                    or has_trade_event
                ):
                    equity_curve.append({
                        "timestamp": decision_time.isoformat(),
                        "balance": acct["balance"],
                        "equity": acct["equity"],
                        "unrealized_pnl": acct["unrealized_pnl"],
                        "drawdown_pct": acct["current_drawdown_pct"],
                    })

                if idx % PROGRESS_PUBLISH_INTERVAL == 0 or idx == total_candles:
                    perf = (acct or {}).get("performance") or {}
                    snapshot_payload = {
                        "current_timestamp": decision_time.isoformat(),
                        "balance": (acct or {}).get("balance"),
                        "equity": (acct or {}).get("equity"),
                        "unrealized_pnl": (acct or {}).get("unrealized_pnl"),
                        "current_drawdown": (acct or {}).get(
                            "current_drawdown"
                        ),
                        "current_drawdown_pct": (acct or {}).get(
                            "current_drawdown_pct"
                        ),
                        "max_drawdown": (acct or {}).get("max_drawdown"),
                        "max_drawdown_pct": (acct or {}).get(
                            "max_drawdown_pct"
                        ),
                        "closed_trades": perf.get("total_trades", 0),
                        "winning_trades": perf.get("winning_trades", 0),
                        "losing_trades": perf.get("losing_trades", 0),
                        "win_rate": perf.get("win_rate", 0.0),
                        "open_trades_count": (
                            len(replay.execution.open_trades)
                            if replay.execution is not None
                            else 0
                        ),
                        "active_positions": [
                            {
                                "trade_id": t["trade_id"],
                                "direction": t["direction"],
                                "entry_price": t["entry_price"],
                                "stop_loss": t["stop_loss"],
                                "take_profit": t["take_profit"],
                                "entry_timestamp": _serialize_value(
                                    t["entry_timestamp"]
                                ),
                                "volume": t.get("volume"),
                            }
                            for t in (
                                replay.execution.open_trades
                                if replay.execution is not None
                                else ()
                            )
                        ],
                        "candles": list(replay_candles),
                        "equity_curve": list(equity_curve),
                        "recent_events": list(recent_events),
                    }
                    with self._lock:
                        run = self._runs[run_id]
                        run["processed_candles"] = idx
                        run["progress_pct"] = round(
                            (idx / total_candles) * 100.0, 2
                        )
                        run["elapsed_seconds"] = round(
                            perf_counter() - started_perf, 3
                        )
                        run["progress_snapshot"] = snapshot_payload

            exec_snapshot = (
                replay.execution.snapshot()
                if replay.execution is not None
                else {}
            )
            account_snapshot = exec_snapshot.get("account") or {}
            performance = replay.get_performance_summary() or {}

            closed_trades = _serialize_value(
                exec_snapshot.get("closed_trades", [])
            )
            open_trades = _serialize_value(
                exec_snapshot.get("open_trades", [])
            )
            pending_signals = _serialize_value(
                exec_snapshot.get("pending", [])
            )
            rejected_trades = _serialize_value(
                exec_snapshot.get("rejected_trades", [])
            )

            elapsed_total = round(perf_counter() - started_perf, 3)
            results_payload = {
                "mode": "HISTORICAL_SIMULATION",
                "run_id": run_id,
                "config": config_payload,
                "decision_count": replay.decision_count,
                "processed_candles": total_candles,
                "elapsed_seconds": elapsed_total,
                "performance": _serialize_value(performance),
                "account": {
                    "initial_balance": account_snapshot.get("initial_balance"),
                    "balance": account_snapshot.get("balance"),
                    "equity": account_snapshot.get("equity"),
                    "unrealized_pnl": account_snapshot.get("unrealized_pnl"),
                    "peak_equity": account_snapshot.get("peak_equity"),
                    "max_drawdown": account_snapshot.get("max_drawdown"),
                    "max_drawdown_pct": account_snapshot.get("max_drawdown_pct"),
                },
                "counts": {
                    "closed_trades": len(closed_trades),
                    "open_trades": len(open_trades),
                    "pending_signals": len(pending_signals),
                    "rejected_trades": len(rejected_trades),
                },
                "closed_trades": closed_trades,
                "open_trades": open_trades,
                "pending_signals": pending_signals,
                "rejected_trades": rejected_trades,
                "candles": list(replay_candles),
                "equity_curve": equity_curve,
            }

            with self._lock:
                run = self._runs[run_id]
                run["status"] = "COMPLETED"
                run["processed_candles"] = total_candles
                run["progress_pct"] = 100.0
                run["elapsed_seconds"] = elapsed_total
                run["finished_at"] = datetime.now(timezone.utc).isoformat()
                run["all_candles"] = all_candles
                run["results"] = results_payload

        except _BacktestCancelled:
            elapsed_total = round(perf_counter() - started_perf, 3)
            with self._lock:
                run = self._runs[run_id]
                run["status"] = "CANCELLED"
                run["elapsed_seconds"] = elapsed_total
                run["finished_at"] = datetime.now(timezone.utc).isoformat()
                run["error"] = None

        except Exception as exc:
            elapsed_total = round(perf_counter() - started_perf, 3)
            with self._lock:
                run = self._runs[run_id]
                run["status"] = "FAILED"
                run["elapsed_seconds"] = elapsed_total
                run["finished_at"] = datetime.now(timezone.utc).isoformat()
                run["error"] = str(exc) or exc.__class__.__name__

    def get_run_status(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                raise BacktestNotFoundError(f"Unknown backtest run: {run_id}")

            elapsed = run["elapsed_seconds"]
            if run["status"] == "RUNNING" and run["started_perf"] is not None:
                elapsed = round(perf_counter() - run["started_perf"], 3)

            return {
                "run_id": run["run_id"],
                "status": run["status"],
                "config": dict(run["config"]),
                "processed_candles": run["processed_candles"],
                "total_candles": run["total_candles"],
                "progress_pct": run["progress_pct"],
                "elapsed_seconds": elapsed,
                "created_at": run["created_at"],
                "finished_at": run["finished_at"],
                "error": run["error"],
            }

    def get_run_results(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                raise BacktestNotFoundError(f"Unknown backtest run: {run_id}")

            status = run["status"]
            if status != "COMPLETED":
                raise BacktestNotReadyError(
                    run["error"]
                    or f"Backtest run '{run_id}' is {status}",
                    status=status,
                    error=run["error"],
                )

            return dict(run["results"])

    def get_run_candles(
        self,
        run_id: str,
        *,
        offset: int | None = None,
        limit: int = 500,
        center_timestamp: str | None = None,
    ) -> dict[str, Any]:
        if limit < 1 or limit > 2000:
            raise ValueError("limit must be between 1 and 2000")
        if offset is not None and offset < 0:
            raise ValueError("offset must be >= 0")

        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                raise BacktestNotFoundError(f"Unknown backtest run: {run_id}")

            all_candles = run.get("all_candles")
            if all_candles is None:
                snap = run.get("progress_snapshot") or {}
                all_candles = list(snap.get("candles", ()))
            total = len(all_candles)

        if total == 0:
            return {
                "run_id": run_id,
                "total_candles": 0,
                "offset": 0,
                "limit": limit,
                "candles": [],
                "window_start": None,
                "window_end": None,
            }

        resolved_offset = offset
        if center_timestamp is not None:
            target_ts = center_timestamp.strip()
            if target_ts.endswith("Z"):
                target_ts = target_ts[:-1]
            # Find the closest candle timestamp index
            match_idx = 0
            for idx, c in enumerate(all_candles):
                c_ts = c["timestamp"]
                if c_ts >= target_ts:
                    match_idx = idx
                    break
                match_idx = idx
            resolved_offset = max(0, min(total - limit, match_idx - (limit // 2)))

        if resolved_offset is None:
            resolved_offset = max(0, total - limit)
        else:
            resolved_offset = min(resolved_offset, max(0, total - 1))

        window = all_candles[resolved_offset : resolved_offset + limit]
        return {
            "run_id": run_id,
            "total_candles": total,
            "offset": resolved_offset,
            "limit": limit,
            "candles": window,
            "window_start": window[0]["timestamp"] if window else None,
            "window_end": window[-1]["timestamp"] if window else None,
        }

    def get_run_progress(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                raise BacktestNotFoundError(f"Unknown backtest run: {run_id}")

            elapsed = run["elapsed_seconds"]
            if run["status"] == "RUNNING" and run["started_perf"] is not None:
                elapsed = round(perf_counter() - run["started_perf"], 3)

            initial_balance = run["config"].get("initial_balance")
            snap = run.get("progress_snapshot") or {
                "current_timestamp": None,
                "balance": initial_balance,
                "equity": initial_balance,
                "unrealized_pnl": 0.0,
                "current_drawdown": 0.0,
                "current_drawdown_pct": 0.0,
                "max_drawdown": 0.0,
                "max_drawdown_pct": 0.0,
                "closed_trades": 0,
                "winning_trades": 0,
                "losing_trades": 0,
                "win_rate": 0.0,
                "open_trades_count": 0,
                "active_positions": [],
                "candles": [],
                "equity_curve": [],
                "recent_events": [],
            }

            return {
                "run_id": run["run_id"],
                "status": run["status"],
                "processed_candles": run["processed_candles"],
                "total_candles": run["total_candles"],
                "progress_pct": run["progress_pct"],
                "elapsed_seconds": elapsed,
                "created_at": run["created_at"],
                "finished_at": run["finished_at"],
                "error": run["error"],
                **snap,
                "active_positions": list(snap.get("active_positions", ())),
                "candles": list(snap.get("candles", ())),
                "equity_curve": list(snap["equity_curve"]),
                "recent_events": list(snap["recent_events"]),
            }

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                raise BacktestNotFoundError(f"Unknown backtest run: {run_id}")

            status = run["status"]
            if status in ("COMPLETED", "FAILED", "CANCELLED"):
                raise BacktestConflictError(
                    f"Backtest run '{run_id}' cannot be cancelled because it is already {status}"
                )

            run["cancel_event"].set()
            if status == "PENDING":
                future = run.get("future")
                if future is not None and future.cancel():
                    run["status"] = "CANCELLED"
                    run["finished_at"] = datetime.now(timezone.utc).isoformat()
                    run["error"] = None

        return self.get_run_status(run_id)

    def shutdown(self, wait: bool = False) -> None:
        with self._lock:
            self._shutdown_event.set()
            now_iso = datetime.now(timezone.utc).isoformat()
            for run in self._runs.values():
                if run["status"] == "PENDING":
                    future = run.get("future")
                    if future is not None and future.cancel():
                        run["status"] = "FAILED"
                        run["finished_at"] = now_iso
                        run["error"] = "Backtest cancelled during shutdown"

        self._executor.shutdown(wait=wait, cancel_futures=True)

        with self._lock:
            now_iso = datetime.now(timezone.utc).isoformat()
            for run in self._runs.values():
                if run["status"] == "PENDING":
                    run["status"] = "FAILED"
                    run["finished_at"] = now_iso
                    run["error"] = "Backtest cancelled during shutdown"
