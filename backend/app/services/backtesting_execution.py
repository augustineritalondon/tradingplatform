"""Generic, strategy-independent historical trade execution simulator.

Timestamp convention:
    - ``signal_timestamp``: the ``decision_time`` at which the strategy
      emitted a signal (after its decision-timeframe candle closed).
    - ``entry_timestamp``: the opening ``timestamp`` of the next available M1
      candle on which the pending signal was filled.
    - ``exit_timestamp``: the opening ``timestamp`` of the M1 candle during
      which stop-loss or take-profit was triggered.
"""

import copy
from datetime import datetime
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import math
from typing import Any

from app.services.backtesting_account import (
    BacktestAccountConfig,
    BacktestingAccountSimulator,
)
from app.services.backtesting_strategy import (
    BacktestExecutionConfig,
    BacktestingStrategy,
)


def _is_finite_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )


def _validate_m1_candle(candle: dict[str, Any]) -> tuple[float, float, float, float, float]:
    required = ("open", "high", "low", "close", "spread")
    for field in required:
        if field not in candle:
            raise ValueError(f"M1 candle is missing required field: {field}")

    for field in required:
        if not _is_finite_number(candle[field]):
            raise ValueError(f"M1 candle field '{field}' must be a finite number")

    open_price = float(candle["open"])
    high_price = float(candle["high"])
    low_price = float(candle["low"])
    close_price = float(candle["close"])
    spread_points = float(candle["spread"])

    if min(open_price, high_price, low_price, close_price) <= 0:
        raise ValueError("M1 candle OHLC prices must be positive")

    if high_price < max(open_price, close_price, low_price):
        raise ValueError("M1 candle high cannot be less than open, close, or low")

    if low_price > min(open_price, close_price, high_price):
        raise ValueError("M1 candle low cannot be greater than open, close, or high")

    if spread_points < 0:
        raise ValueError("M1 candle spread cannot be negative")

    return open_price, high_price, low_price, close_price, spread_points


def _align_price_to_point_size(
    price: float,
    point_size: float,
    rounding: str,
) -> float:
    price_dec = Decimal(str(price))
    step_dec = Decimal(str(point_size))
    steps = (price_dec / step_dec).to_integral_value(rounding=rounding)
    return float(steps * step_dec)


def _validate_trade_parameters(
    params: Any,
    expected_direction: str,
    entry_price: float,
    point_size: float,
) -> tuple[bool, float | None, float | None, str]:
    if not isinstance(params, dict):
        return False, None, None, "Strategy trade parameters must be a dict"

    if params.get("success") is not True:
        return (
            False,
            None,
            None,
            str(params.get("message") or "Strategy rejected trade parameters"),
        )

    direction = params.get("direction")
    if direction != expected_direction or direction not in ("BUY", "SELL"):
        return False, None, None, "Invalid or mismatched trade direction"

    raw_stop_loss = params.get("stop_loss")
    raw_take_profit = params.get("take_profit")

    if not _is_finite_number(raw_stop_loss) or not _is_finite_number(raw_take_profit):
        return False, None, None, "Stop-loss and take-profit must be finite numbers"

    raw_stop_loss = float(raw_stop_loss)
    raw_take_profit = float(raw_take_profit)

    if min(entry_price, raw_stop_loss, raw_take_profit) <= 0:
        return False, None, None, "Entry, stop-loss, and take-profit must be positive"

    if direction == "BUY":
        stop_loss = _align_price_to_point_size(raw_stop_loss, point_size, ROUND_FLOOR)
        take_profit = _align_price_to_point_size(raw_take_profit, point_size, ROUND_CEILING)
    else:
        stop_loss = _align_price_to_point_size(raw_stop_loss, point_size, ROUND_CEILING)
        take_profit = _align_price_to_point_size(raw_take_profit, point_size, ROUND_FLOOR)

    if min(entry_price, stop_loss, take_profit) <= 0:
        return False, None, None, "Entry, stop-loss, and take-profit must be positive"

    if direction == "BUY" and not (stop_loss < entry_price < take_profit):
        return (
            False,
            None,
            None,
            "BUY trade requires stop_loss < entry_price < take_profit",
        )

    if direction == "SELL" and not (take_profit < entry_price < stop_loss):
        return (
            False,
            None,
            None,
            "SELL trade requires take_profit < entry_price < stop_loss",
        )

    return True, stop_loss, take_profit, ""


class BacktestingExecutionSimulator:
    """Deterministic historical trade execution simulator."""

    def __init__(
        self,
        config: BacktestExecutionConfig,
        account_config: BacktestAccountConfig | None = None,
    ) -> None:
        if not isinstance(config, BacktestExecutionConfig):
            raise TypeError("config must be a BacktestExecutionConfig instance")

        self.account: BacktestingAccountSimulator | None = None
        if account_config is not None:
            if not isinstance(account_config, BacktestAccountConfig):
                raise TypeError(
                    "account_config must be a BacktestAccountConfig instance or None"
                )
            if not math.isclose(
                config.risk_reward_ratio,
                account_config.risk_config["risk_reward_ratio"],
                rel_tol=0.0,
                abs_tol=1e-9,
            ):
                raise ValueError(
                    "execution_config.risk_reward_ratio must match "
                    "risk_config['risk_reward_ratio']"
                )
            self.account = BacktestingAccountSimulator(account_config)

        self.config = config
        self._trade_counter = 0
        self._queued_timestamps: set[datetime] = set()
        self.pending_entries: list[dict[str, Any]] = []
        self.open_trades: list[dict[str, Any]] = []
        self.closed_trades: list[dict[str, Any]] = []
        self.rejected_trades: list[dict[str, Any]] = []
        self.trade_history: list[dict[str, Any]] = []

    def _next_trade_id(self) -> str:
        self._trade_counter += 1
        return f"TRD-{self._trade_counter:04d}"

    def queue_signal(
        self,
        *,
        strategy_id: str,
        symbol: str,
        signal_timestamp: datetime,
        signal: dict[str, Any],
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
        pre_captured: bool = False,
    ) -> dict[str, Any] | None:
        if not isinstance(signal, dict):
            return None

        direction = signal.get("trade_signal")
        if direction not in ("BUY", "SELL"):
            return None

        if signal_timestamp in self._queued_timestamps:
            return None

        self._queued_timestamps.add(signal_timestamp)
        pending = {
            "trade_id": self._next_trade_id(),
            "strategy_id": strategy_id,
            "symbol": symbol,
            "direction": direction,
            "signal_timestamp": signal_timestamp,
            "entry_timestamp": None,
            "entry_price": None,
            "stop_loss": None,
            "take_profit": None,
            "exit_timestamp": None,
            "exit_price": None,
            "exit_reason": None,
            "spread_points": None,
            "status": "PENDING",
            "rejection_reason": None,
            "_context": {
                "signal": signal if pre_captured else copy.deepcopy(signal),
                "indicator_snapshots": (
                    indicator_snapshots
                    if pre_captured
                    else copy.deepcopy(indicator_snapshots)
                ),
                "strategy_snapshot": (
                    strategy_snapshot
                    if pre_captured
                    else copy.deepcopy(strategy_snapshot)
                ),
            },
        }
        if self.account is not None:
            pending.update(
                {
                    "volume": None,
                    "risk_amount": None,
                    "estimated_sl_loss": None,
                    "estimated_commission": None,
                    "estimated_risk": None,
                    "gross_pnl": None,
                    "commission": None,
                    "realized_pnl": None,
                }
            )
        self.pending_entries.append(pending)
        return self._public_trade(pending)

    @staticmethod
    def _public_trade(trade: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in trade.items() if k != "_context"}

    @staticmethod
    def _close_trade(
        trade: dict[str, Any],
        candle_timestamp: Any,
        exit_price: float,
        exit_reason: str,
    ) -> None:
        trade["status"] = "CLOSED"
        trade["exit_timestamp"] = candle_timestamp
        trade["exit_price"] = exit_price
        trade["exit_reason"] = exit_reason

    def _evaluate_opening_gap_exit(
        self,
        trade: dict[str, Any],
        candle_timestamp: Any,
        exec_open: float,
    ) -> bool:
        direction = trade["direction"]
        stop_loss = trade["stop_loss"]
        take_profit = trade["take_profit"]

        if direction == "BUY":
            if exec_open <= stop_loss:
                self._close_trade(trade, candle_timestamp, exec_open, "STOP_LOSS")
                return True
            if exec_open >= take_profit:
                self._close_trade(trade, candle_timestamp, exec_open, "TAKE_PROFIT")
                return True
        else:
            if exec_open >= stop_loss:
                self._close_trade(trade, candle_timestamp, exec_open, "STOP_LOSS")
                return True
            if exec_open <= take_profit:
                self._close_trade(trade, candle_timestamp, exec_open, "TAKE_PROFIT")
                return True

        return False

    def _evaluate_exit_on_candle(
        self,
        trade: dict[str, Any],
        candle_timestamp: Any,
        exec_open: float,
        exec_high: float,
        exec_low: float,
    ) -> bool:
        if self._evaluate_opening_gap_exit(trade, candle_timestamp, exec_open):
            return True

        direction = trade["direction"]
        stop_loss = trade["stop_loss"]
        take_profit = trade["take_profit"]

        exit_price: float | None = None
        exit_reason: str | None = None

        if direction == "BUY":
            sl_hit = exec_low <= stop_loss
            tp_hit = exec_high >= take_profit
            if sl_hit:
                # Conservative ambiguity rule: SL wins if both are touched.
                exit_price = stop_loss
                exit_reason = "STOP_LOSS"
            elif tp_hit:
                exit_price = take_profit
                exit_reason = "TAKE_PROFIT"
        else:
            sl_hit = exec_high >= stop_loss
            tp_hit = exec_low <= take_profit
            if sl_hit:
                # Conservative ambiguity rule: SL wins if both are touched.
                exit_price = stop_loss
                exit_reason = "STOP_LOSS"
            elif tp_hit:
                exit_price = take_profit
                exit_reason = "TAKE_PROFIT"

        if exit_reason is None or exit_price is None:
            return False

        self._close_trade(trade, candle_timestamp, exit_price, exit_reason)
        return True

    def process_m1_candle(
        self,
        candle: dict[str, Any],
        strategy: BacktestingStrategy,
    ) -> dict[str, list[dict[str, Any]]]:
        bid_open, bid_high, bid_low, bid_close, spread_points = (
            _validate_m1_candle(candle)
        )
        bid_open_dec = Decimal(str(bid_open))
        spread_price_dec = Decimal(str(spread_points)) * Decimal(
            str(self.config.point_size)
        )
        spread_price = spread_points * self.config.point_size
        candle_ts = candle.get("timestamp")

        ask_open = bid_open + spread_price
        ask_high = bid_high + spread_price
        ask_low = bid_low + spread_price

        if self.account is not None:
            self.account.on_new_candle(candle_ts)

        newly_opened: list[dict[str, Any]] = []
        newly_rejected: list[dict[str, Any]] = []
        newly_closed: list[dict[str, Any]] = []

        # 1. Process opening-price gap exits for already-open positions.
        remaining_after_open_gaps: list[dict[str, Any]] = []
        for trade in self.open_trades:
            exec_open = bid_open if trade["direction"] == "BUY" else ask_open
            if self._evaluate_opening_gap_exit(trade, candle_ts, exec_open):
                if self.account is not None:
                    self.account.record_trade_close(trade)
                public_closed = self._public_trade(trade)
                self.closed_trades.append(public_closed)
                newly_closed.append(public_closed)
            else:
                remaining_after_open_gaps.append(trade)
        self.open_trades = remaining_after_open_gaps

        if self.account is not None:
            self.account.mark_to_market(
                self.open_trades,
                bid_open,
                spread_price_dec,
            )

        # 2. Fill pending entries at the opening of this next M1 candle.
        pending_batch = self.pending_entries
        self.pending_entries = []
        deferred_pending: list[dict[str, Any]] = []

        for pending in pending_batch:
            signal_ts = pending.get("signal_timestamp")
            if (
                isinstance(candle_ts, datetime)
                and isinstance(signal_ts, datetime)
                and candle_ts < signal_ts
            ):
                deferred_pending.append(pending)
                continue

            direction = pending["direction"]
            entry_price_dec = (
                bid_open_dec + spread_price_dec
                if direction == "BUY"
                else bid_open_dec
            )
            entry_price = float(entry_price_dec)
            context = pending.pop("_context")

            params = strategy.create_trade_parameters(
                signal=context["signal"],
                entry_price=entry_price,
                indicator_snapshots=context["indicator_snapshots"],
                strategy_snapshot=context["strategy_snapshot"],
                execution_config=self.config,
            )

            valid, stop_loss, take_profit, reason = _validate_trade_parameters(
                params,
                direction,
                entry_price,
                self.config.point_size,
            )

            pending["entry_timestamp"] = candle_ts
            pending["entry_price"] = entry_price
            pending["spread_points"] = spread_points

            if not valid:
                pending["status"] = "REJECTED"
                pending["rejection_reason"] = reason
                public_record = self._public_trade(pending)
                self.rejected_trades.append(public_record)
                self.trade_history.append(public_record)
                newly_rejected.append(public_record)
                continue

            if self.account is not None:
                risk_eval = self.account.evaluate_entry(
                    entry_price=entry_price,
                    stop_loss=stop_loss,
                    direction=direction,
                    open_trades_count=len(self.open_trades),
                )
                if not risk_eval["approved"]:
                    pending["stop_loss"] = stop_loss
                    pending["take_profit"] = take_profit
                    pending["status"] = "REJECTED"
                    pending["rejection_reason"] = risk_eval["message"]
                    public_record = self._public_trade(pending)
                    self.rejected_trades.append(public_record)
                    self.trade_history.append(public_record)
                    newly_rejected.append(public_record)
                    continue

                pending["volume"] = risk_eval["volume"]
                pending["risk_amount"] = risk_eval["risk_amount"]
                pending["estimated_sl_loss"] = risk_eval["estimated_sl_loss"]
                pending["estimated_commission"] = risk_eval[
                    "estimated_commission"
                ]
                pending["estimated_risk"] = risk_eval["estimated_risk"]
                pending["commission"] = risk_eval["estimated_commission"]
                self.account.record_trade_open()

            pending["stop_loss"] = stop_loss
            pending["take_profit"] = take_profit
            pending["status"] = "OPEN"

            self.open_trades.append(pending)
            self.trade_history.append(pending)
            newly_opened.append(self._public_trade(pending))

        if deferred_pending:
            self.pending_entries = deferred_pending + self.pending_entries

        # 3. Evaluate intrabar exits on remaining and newly opened trades.
        remaining_open: list[dict[str, Any]] = []
        for trade in self.open_trades:
            if trade["direction"] == "BUY":
                closed = self._evaluate_exit_on_candle(
                    trade, candle_ts, bid_open, bid_high, bid_low
                )
            else:
                closed = self._evaluate_exit_on_candle(
                    trade, candle_ts, ask_open, ask_high, ask_low
                )

            if closed:
                if self.account is not None:
                    self.account.record_trade_close(trade)
                public_closed = self._public_trade(trade)
                self.closed_trades.append(public_closed)
                newly_closed.append(public_closed)
            else:
                remaining_open.append(trade)

        self.open_trades = remaining_open

        if self.account is not None:
            self.account.mark_to_market(
                self.open_trades,
                bid_close,
                spread_price_dec,
            )

        return {
            "opened": newly_opened,
            "closed": newly_closed,
            "rejected": newly_rejected,
        }

    def snapshot(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "pending": [self._public_trade(t) for t in self.pending_entries],
            "open_trades": [self._public_trade(t) for t in self.open_trades],
            "closed_trades": list(self.closed_trades),
            "rejected_trades": list(self.rejected_trades),
            "history": [self._public_trade(t) for t in self.trade_history],
        }
        if self.account is not None:
            payload["account"] = self.account.snapshot()
        return payload
