"""EMA Flow-specific M1 execution simulator."""

from datetime import datetime
from decimal import Decimal
import math
from typing import Any

from app.services.backtesting_account import (
    BacktestAccountConfig,
    BacktestingAccountSimulator,
)
from app.services.backtesting_strategy import BacktestExecutionConfig


class EMAFlowExecutionSimulator:
    """Executes EMA Flow trades independently of the generic SMC simulator."""

    def __init__(
        self,
        config: BacktestExecutionConfig,
        account_config: BacktestAccountConfig,
        *,
        no_swing_fixed_volume: float | None = None,
    ) -> None:
        if not isinstance(config, BacktestExecutionConfig):
            raise TypeError("config must be a BacktestExecutionConfig instance")
        if not isinstance(account_config, BacktestAccountConfig):
            raise TypeError("account_config must be a BacktestAccountConfig instance")
        if not math.isclose(
            config.risk_reward_ratio,
            account_config.risk_config["risk_reward_ratio"],
            rel_tol=0.0,
            abs_tol=1e-9,
        ):
            raise ValueError("Execution and account risk/reward ratios must match")

        self.config = config
        self.account = BacktestingAccountSimulator(account_config)
        self.no_swing_fixed_volume = no_swing_fixed_volume
        self._counter = 0
        self._queued_timestamps: set[datetime] = set()
        self.pending_entries: list[dict[str, Any]] = []
        self.pending_exits: list[dict[str, Any]] = []
        self.open_trades: list[dict[str, Any]] = []
        self.closed_trades: list[dict[str, Any]] = []
        self.rejected_trades: list[dict[str, Any]] = []
        self.trade_history: list[dict[str, Any]] = []

    @staticmethod
    def _public(trade: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in trade.items() if not k.startswith("_")}

    def queue_entry(
        self, *, symbol: str, signal: dict[str, Any],
        signal_timestamp: datetime,
    ) -> dict[str, Any] | None:
        if not isinstance(signal_timestamp, datetime):
            raise ValueError("signal_timestamp must be a datetime")
        if not isinstance(signal, dict):
            raise ValueError("signal must be a dictionary")

        direction = signal.get("direction")
        exit_mode = signal.get("exit_mode")
        swing = signal.get("swing_reference")

        if direction not in ("BUY", "SELL"):
            raise ValueError("direction must be BUY or SELL")
        if exit_mode not in ("SWING", "OPPOSITE_CROSSOVER"):
            raise ValueError("Invalid EMA Flow exit mode")
        if exit_mode == "SWING":
            price = swing.get("price") if isinstance(swing, dict) else None
            if (
                isinstance(price, bool)
                or not isinstance(price, (int, float))
                or not math.isfinite(price)
                or price <= 0
            ):
                raise ValueError("SWING entry requires a valid confirmed swing price")
        elif swing is not None:
            raise ValueError("No-swing entries cannot contain a swing reference")

        if signal_timestamp in self._queued_timestamps:
            return None
        if self.pending_entries or self.open_trades:
            return None

        self._counter += 1
        self._queued_timestamps.add(signal_timestamp)
        pending = {
            "trade_id": f"EMA-{self._counter:04d}",
            "strategy_id": "ema_flow",
            "symbol": symbol,
            "direction": direction,
            "exit_mode": exit_mode,
            "signal_timestamp": signal_timestamp,
            "entry_timestamp": None,
            "entry_price": None,
            "stop_loss": None,
            "take_profit": None,
            "exit_timestamp": None,
            "exit_price": None,
            "exit_reason": None,
            "spread_points": None,
            "volume": None,
            "risk_amount": None,
            "estimated_sl_loss": None,
            "estimated_commission": None,
            "estimated_risk": None,
            "gross_pnl": None,
            "commission": None,
            "realized_pnl": None,
            "status": "PENDING",
            "rejection_reason": None,
            "_swing": dict(swing) if swing else None,
        }
        self.pending_entries.append(pending)
        return self._public(pending)

    def queue_exit(
        self, *, signal_timestamp: datetime,
        trade_id: str | None = None,
    ) -> bool:
        if not isinstance(signal_timestamp, datetime):
            raise ValueError("signal_timestamp must be a datetime")
        eligible = any(
            t["exit_mode"] == "OPPOSITE_CROSSOVER"
            and (trade_id is None or t["trade_id"] == trade_id)
            for t in self.open_trades
        )
        if not eligible:
            return False
        if any(
            p["signal_timestamp"] == signal_timestamp
            and p["trade_id"] == trade_id
            for p in self.pending_exits
        ):
            return False
        self.pending_exits.append({
            "signal_timestamp": signal_timestamp,
            "trade_id": trade_id,
            "reason": "OPPOSITE_EMA_CROSSOVER",
        })
        return True

    @staticmethod
    def _validate_candle(candle: dict[str, Any]) -> tuple[float, ...]:
        if not isinstance(candle, dict) or not isinstance(
            candle.get("timestamp"), datetime
        ):
            raise ValueError("M1 candle requires a datetime timestamp")
        values = []
        for name in ("open", "high", "low", "close", "spread"):
            value = candle.get(name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ValueError(f"M1 {name} must be finite")
            values.append(float(value))
        o, h, l, c, spread = values
        if min(o, h, l, c) <= 0 or spread < 0:
            raise ValueError("M1 prices must be positive and spread non-negative")
        if h < max(o, c) or l > min(o, c) or h < l:
            raise ValueError("Invalid M1 OHLC values")
        return o, h, l, c, spread

    def _close(
        self, trade: dict[str, Any], timestamp: datetime,
        price: float, reason: str,
    ) -> dict[str, Any]:
        trade.update({
            "status": "CLOSED",
            "exit_timestamp": timestamp,
            "exit_price": price,
            "exit_reason": reason,
        })
        self.account.record_trade_close(trade)
        public = self._public(trade)
        self.closed_trades.append(public)
        return public

    @staticmethod
    def _protective_exit(
        trade: dict[str, Any], opening: float,
        high: float, low: float,
    ) -> tuple[float, str] | None:
        sl, tp = trade["stop_loss"], trade["take_profit"]
        if sl is None or tp is None:
            return None

        if trade["direction"] == "BUY":
            if opening <= sl:
                return opening, "STOP_LOSS"
            if opening >= tp:
                return opening, "TAKE_PROFIT"
            sl_hit, tp_hit = low <= sl, high >= tp
        else:
            if opening >= sl:
                return opening, "STOP_LOSS"
            if opening <= tp:
                return opening, "TAKE_PROFIT"
            sl_hit, tp_hit = high >= sl, low <= tp

        # Conservative rule when M1 data cannot establish which level came first.
        if sl_hit:
            return sl, "STOP_LOSS"
        if tp_hit:
            return tp, "TAKE_PROFIT"
        return None

    def process_m1_candle(
        self, candle: dict[str, Any]
    ) -> dict[str, list[dict[str, Any]]]:
        bid_o, bid_h, bid_l, bid_c, spread_points = self._validate_candle(candle)
        timestamp = candle["timestamp"]
        spread_dec = (
            Decimal(str(spread_points)) * Decimal(str(self.config.point_size))
        )
        spread = float(spread_dec)
        ask_o, ask_h, ask_l = bid_o + spread, bid_h + spread, bid_l + spread
        self.account.on_new_candle(timestamp)

        opened, closed, rejected = [], [], []

        # First process protective gaps and intrabar exits on existing positions.
        for trade in list(self.open_trades):
            if trade["direction"] == "BUY":
                prices = (bid_o, bid_h, bid_l)
            else:
                prices = (ask_o, ask_h, ask_l)
            result = self._protective_exit(trade, *prices)
            if result:
                closed.append(self._close(trade, timestamp, *result))
                self.open_trades.remove(trade)

        # Opposite crossover exits execute at the next M1 open.
        remaining_exits = []
        for pending in self.pending_exits:
            if timestamp < pending["signal_timestamp"]:
                remaining_exits.append(pending)
                continue
            targets = [
                t for t in self.open_trades
                if t["exit_mode"] == "OPPOSITE_CROSSOVER"
                and (pending["trade_id"] is None
                     or t["trade_id"] == pending["trade_id"])
            ]
            for trade in targets:
                price = bid_o if trade["direction"] == "BUY" else ask_o
                closed.append(self._close(
                    trade, timestamp, price, pending["reason"]
                ))
                self.open_trades.remove(trade)
        self.pending_exits = remaining_exits

        # Entry signals fill at this M1 open, after their signal candle closed.
        deferred = []
        for pending in self.pending_entries:
            if timestamp < pending["signal_timestamp"]:
                deferred.append(pending)
                continue
            if self.open_trades:
                pending["status"] = "REJECTED"
                pending["rejection_reason"] = "Another EMA Flow position is open"
                public = self._public(pending)
                self.rejected_trades.append(public)
                rejected.append(public)
                continue

            direction = pending["direction"]
            entry = ask_o if direction == "BUY" else bid_o
            sl = tp = None

            if pending["exit_mode"] == "SWING":
                sl = float(pending["_swing"]["price"])
                if (direction == "BUY" and sl >= entry) or (
                    direction == "SELL" and sl <= entry
                ):
                    pending["status"] = "REJECTED"
                    pending["rejection_reason"] = (
                        "Confirmed swing is on the invalid side of entry"
                    )
                    public = self._public(pending)
                    self.rejected_trades.append(public)
                    rejected.append(public)
                    continue
                distance = abs(entry - sl)
                tp = (
                    entry + distance * self.config.risk_reward_ratio
                    if direction == "BUY"
                    else entry - distance * self.config.risk_reward_ratio
                )
                approval = self.account.evaluate_entry(
                    entry_price=entry,
                    stop_loss=sl,
                    direction=direction,
                    open_trades_count=len(self.open_trades),
                )
            else:
                approval = self.account.evaluate_no_sl_entry(
                    direction=direction,
                    open_trades_count=len(self.open_trades),
                    fixed_volume=self.no_swing_fixed_volume,
                )

            pending.update({
                "entry_timestamp": timestamp,
                "entry_price": entry,
                "spread_points": spread_points,
            })
            if not approval["approved"]:
                pending["status"] = "REJECTED"
                pending["rejection_reason"] = approval["message"]
                public = self._public(pending)
                self.rejected_trades.append(public)
                rejected.append(public)
                continue

            pending.update({
                "stop_loss": sl,
                "take_profit": tp,
                "volume": approval["volume"],
                "sizing_mode": approval["sizing_mode"],
                "estimated_commission": approval.get("estimated_commission"),
                "risk_amount": approval.get("risk_amount"),
                "estimated_sl_loss": approval.get("estimated_sl_loss"),
                "estimated_risk": approval.get("estimated_risk"),
                "status": "OPEN",
            })
            pending.pop("_swing", None)
            self.open_trades.append(pending)
            self.trade_history.append(pending)
            self.account.record_trade_open()
            opened.append(self._public(pending))
        self.pending_entries = deferred

        # Newly opened swing trades can hit a level during their entry M1 candle.
        for trade in list(self.open_trades):
            prices = (
                (bid_o, bid_h, bid_l)
                if trade["direction"] == "BUY"
                else (ask_o, ask_h, ask_l)
            )
            result = self._protective_exit(trade, *prices)
            if result:
                closed.append(self._close(trade, timestamp, *result))
                self.open_trades.remove(trade)

        self.account.mark_to_market(self.open_trades, bid_c, spread_dec)
        return {"opened": opened, "closed": closed, "rejected": rejected}

    def snapshot(self) -> dict[str, Any]:
        return {
            "pending": [self._public(t) for t in self.pending_entries],
            "pending_exits": list(self.pending_exits),
            "open_trades": [self._public(t) for t in self.open_trades],
            "closed_trades": list(self.closed_trades),
            "rejected_trades": list(self.rejected_trades),
            "history": [self._public(t) for t in self.trade_history],
            "account": self.account.snapshot(),
        }

    def get_performance_summary(self) -> dict[str, Any]:
        return self.account.get_performance_summary()
