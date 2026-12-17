"""Historical backtesting account, risk, equity, and performance simulator.

Limitations:
    - Swap / overnight financing is excluded because historical MT5 CSV exports
      do not contain swap rates.
    - Commission is configurable via ``BacktestSymbolSpec.commission_per_lot``
      (round-turn per 1.0 standard lot) and defaults to ``0.0``.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_FLOOR
import math
from typing import Any

from app.services.risk_manager import (
    validate_daily_limits,
    validate_fixed_volume,
    validate_risk_config,
)


def _is_finite_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )


@dataclass(frozen=True)
class BacktestSymbolSpec:
    """Explicit symbol specification for historical account simulation.

    Attributes:
        tick_size: Minimum price increment of the instrument.
        tick_value: Monetary value of one ``tick_size`` price movement for one
            standard lot (1.0), expressed in the account currency.
        min_volume: Minimum tradable lot size.
        max_volume: Maximum tradable lot size.
        volume_step: Lot size increment.
        commission_per_lot: Total round-turn commission per 1.0 standard lot
            in the account currency (defaults to ``0.0``).
    """

    tick_size: float
    tick_value: float
    min_volume: float
    max_volume: float
    volume_step: float
    commission_per_lot: float = 0.0

    def __post_init__(self) -> None:
        positive_fields = (
            "tick_size",
            "tick_value",
            "min_volume",
            "max_volume",
            "volume_step",
        )
        for field_name in positive_fields:
            value = getattr(self, field_name)
            if not _is_finite_number(value) or value <= 0:
                raise ValueError(
                    f"{field_name} must be a finite number greater than zero"
                )

        if self.max_volume < self.min_volume:
            raise ValueError("max_volume cannot be less than min_volume")

        if (
            not _is_finite_number(self.commission_per_lot)
            or self.commission_per_lot < 0
        ):
            raise ValueError(
                "commission_per_lot must be a finite number greater than or equal to zero"
            )


@dataclass(frozen=True)
class BacktestAccountConfig:
    """Configuration for historical risk, equity, and performance simulation."""

    initial_balance: float
    symbol_spec: BacktestSymbolSpec
    risk_config: dict[str, Any]

    def __post_init__(self) -> None:
        if (
            not _is_finite_number(self.initial_balance)
            or self.initial_balance <= 0
        ):
            raise ValueError(
                "initial_balance must be a finite number greater than zero"
            )

        if not isinstance(self.symbol_spec, BacktestSymbolSpec):
            raise TypeError(
                "symbol_spec must be a BacktestSymbolSpec instance"
            )

        risk_validation = validate_risk_config(self.risk_config)
        if not risk_validation["valid"]:
            raise ValueError(risk_validation["message"])


class BacktestingAccountSimulator:
    """Deterministic historical account, risk, equity, and metrics tracker."""

    def __init__(self, config: BacktestAccountConfig) -> None:
        if not isinstance(config, BacktestAccountConfig):
            raise TypeError("config must be a BacktestAccountConfig instance")

        self.config = config
        self.initial_balance = float(config.initial_balance)
        self.balance = float(config.initial_balance)
        self.equity = float(config.initial_balance)
        self.unrealized_pnl = 0.0
        self.peak_equity = float(config.initial_balance)
        self.current_drawdown = 0.0
        self.current_drawdown_pct = 0.0
        self.max_drawdown = 0.0
        self.max_drawdown_pct = 0.0

        self.current_day: date | None = None
        self.day_start_equity = float(config.initial_balance)
        self.trades_today = 0
        self.daily_pnl = 0.0
        self.daily_loss_percentage = 0.0

        self.closed_trade_pnls: list[float] = []

    def _refresh_daily_metrics(self) -> None:
        self.daily_pnl = self.equity - self.day_start_equity
        if self.day_start_equity > 0:
            self.daily_loss_percentage = max(
                0.0, (-self.daily_pnl / self.day_start_equity) * 100.0
            )
        else:
            self.daily_loss_percentage = 100.0 if self.daily_pnl < 0 else 0.0

    def on_new_candle(self, candle_timestamp: Any) -> None:
        if not isinstance(candle_timestamp, datetime):
            raise ValueError(
                "M1 candle timestamp must be a datetime when account simulation is enabled"
            )

        candle_day = candle_timestamp.date()
        if self.current_day is None or candle_day != self.current_day:
            self.current_day = candle_day
            self.day_start_equity = self.equity
            self.trades_today = 0
            self._refresh_daily_metrics()

    def evaluate_entry(
        self,
        *,
        entry_price: float,
        stop_loss: float,
        direction: str,
        open_trades_count: int,
    ) -> dict[str, Any]:
        if self.balance <= 0 or self.equity <= 0 or self.day_start_equity <= 0:
            return {
                "approved": False,
                "message": "Account balance, equity, and day_start_equity must be positive",
            }

        limits = validate_daily_limits(
            daily_loss_percentage=self.daily_loss_percentage,
            open_trades=open_trades_count,
            trades_today=self.trades_today,
            config=self.config.risk_config,
        )
        if not limits["allowed"]:
            return {
                "approved": False,
                "message": limits["message"],
            }

        if direction not in ("BUY", "SELL"):
            return {
                "approved": False,
                "message": "Direction must be BUY or SELL",
            }

        spec = self.config.symbol_spec
        balance_dec = Decimal(str(self.balance))
        risk_pct_dec = Decimal(str(self.config.risk_config["risk_per_trade"]))
        risk_amount_dec = balance_dec * (risk_pct_dec / Decimal("100"))
        risk_amount = float(risk_amount_dec)

        entry_dec = Decimal(str(entry_price))
        sl_dec = Decimal(str(stop_loss))
        tick_size_dec = Decimal(str(spec.tick_size))
        tick_value_dec = Decimal(str(spec.tick_value))
        commission_per_lot_dec = Decimal(str(spec.commission_per_lot))
        volume_step_dec = Decimal(str(spec.volume_step))
        min_volume_dec = Decimal(str(spec.min_volume))
        max_volume_dec = Decimal(str(spec.max_volume))

        price_distance_dec = abs(entry_dec - sl_dec)
        if price_distance_dec <= 0:
            return {
                "approved": False,
                "message": "Stop-loss distance must be greater than zero",
            }

        loss_per_lot_dec = (price_distance_dec / tick_size_dec) * tick_value_dec
        total_risk_per_lot_dec = loss_per_lot_dec + commission_per_lot_dec

        sizing_mode = self.config.risk_config.get("sizing_mode", "RISK_BASED")
        if sizing_mode == "FIXED_LOT":
            fixed_check = validate_fixed_volume(
                fixed_lot_size=self.config.risk_config.get("fixed_lot_size"),
                min_volume=spec.min_volume,
                max_volume=spec.max_volume,
                volume_step=spec.volume_step,
            )
            if not fixed_check["valid"]:
                return {
                    "approved": False,
                    "message": fixed_check["message"],
                }

            volume_dec = Decimal(str(fixed_check["volume"]))
            estimated_sl_loss_dec = loss_per_lot_dec * volume_dec
            estimated_commission_dec = commission_per_lot_dec * volume_dec
            estimated_total_risk_dec = (
                estimated_sl_loss_dec + estimated_commission_dec
            )
            estimated_risk = float(estimated_total_risk_dec)
            return {
                "approved": True,
                "volume": float(volume_dec),
                "sizing_mode": "FIXED_LOT",
                "risk_amount": estimated_risk,
                "estimated_sl_loss": float(estimated_sl_loss_dec),
                "estimated_commission": float(estimated_commission_dec),
                "estimated_risk": estimated_risk,
            }

        raw_volume_dec = risk_amount_dec / total_risk_per_lot_dec
        volume_steps = (raw_volume_dec / volume_step_dec).to_integral_value(
            rounding=ROUND_FLOOR
        )
        volume_dec = volume_steps * volume_step_dec

        max_steps = (max_volume_dec / volume_step_dec).to_integral_value(
            rounding=ROUND_FLOOR
        )
        max_allowed_dec = max_steps * volume_step_dec
        volume_dec = min(volume_dec, max_allowed_dec)

        if volume_dec < min_volume_dec:
            return {
                "approved": False,
                "message": "Minimum trade volume would exceed the risk limit",
            }

        estimated_sl_loss_dec = loss_per_lot_dec * volume_dec
        estimated_commission_dec = commission_per_lot_dec * volume_dec
        estimated_total_risk_dec = (
            estimated_sl_loss_dec + estimated_commission_dec
        )

        estimated_risk = float(estimated_total_risk_dec)
        if estimated_risk > risk_amount + 1e-9:
            return {
                "approved": False,
                "message": "Estimated trade risk exceeds the allowed risk amount",
            }

        return {
            "approved": True,
            "volume": float(volume_dec),
            "sizing_mode": "RISK_BASED",
            "risk_amount": risk_amount,
            "estimated_sl_loss": float(estimated_sl_loss_dec),
            "estimated_commission": float(estimated_commission_dec),
            "estimated_risk": estimated_risk,
        }

    def evaluate_no_sl_entry(
        self,
        *,
        direction: str,
        open_trades_count: int,
        fixed_volume: float | None = None,
    ) -> dict[str, Any]:
        """Approve a no-stop-loss entry using validated fixed volume.

        This path deliberately does not calculate or report stop-loss risk.
        When no volume is supplied, the broker's minimum volume is used.
        """
        if self.balance <= 0 or self.equity <= 0 or self.day_start_equity <= 0:
            return {
                "approved": False,
                "message": (
                    "Account balance, equity, and day_start_equity "
                    "must be positive"
                ),
            }

        if direction not in ("BUY", "SELL"):
            return {
                "approved": False,
                "message": "Direction must be BUY or SELL",
            }

        limits = validate_daily_limits(
            daily_loss_percentage=self.daily_loss_percentage,
            open_trades=open_trades_count,
            trades_today=self.trades_today,
            config=self.config.risk_config,
        )
        if not limits["allowed"]:
            return {
                "approved": False,
                "message": limits["message"],
            }

        spec = self.config.symbol_spec
        requested_volume = (
            spec.min_volume if fixed_volume is None else fixed_volume
        )
        volume_check = validate_fixed_volume(
            fixed_lot_size=requested_volume,
            min_volume=spec.min_volume,
            max_volume=spec.max_volume,
            volume_step=spec.volume_step,
        )
        if not volume_check["valid"]:
            return {
                "approved": False,
                "message": volume_check["message"],
            }

        volume = float(volume_check["volume"])
        estimated_commission = spec.commission_per_lot * volume

        return {
            "approved": True,
            "volume": volume,
            "sizing_mode": "NO_SL_FIXED_LOT",
            "estimated_commission": estimated_commission,
        }

    def record_trade_open(self) -> None:
        self.trades_today += 1

    def compute_trade_pnl(
        self,
        *,
        direction: str,
        entry_price: float,
        price: float,
        volume: float,
    ) -> tuple[float, float, float]:
        spec = self.config.symbol_spec
        entry_dec = Decimal(str(entry_price))
        price_dec = Decimal(str(price))
        price_delta_dec = (
            price_dec - entry_dec
            if direction == "BUY"
            else entry_dec - price_dec
        )
        tick_size_dec = Decimal(str(spec.tick_size))
        tick_value_dec = Decimal(str(spec.tick_value))
        volume_dec = Decimal(str(volume))
        commission_per_lot_dec = Decimal(str(spec.commission_per_lot))

        gross_pnl_dec = (
            (price_delta_dec / tick_size_dec) * tick_value_dec * volume_dec
        )
        commission_dec = commission_per_lot_dec * volume_dec
        net_pnl_dec = gross_pnl_dec - commission_dec
        return float(gross_pnl_dec), float(commission_dec), float(net_pnl_dec)

    def record_trade_close(self, trade: dict[str, Any]) -> None:
        gross_pnl, commission, realized_pnl = self.compute_trade_pnl(
            direction=trade["direction"],
            entry_price=trade["entry_price"],
            price=trade["exit_price"],
            volume=trade["volume"],
        )
        trade["gross_pnl"] = gross_pnl
        trade["commission"] = commission
        trade["realized_pnl"] = realized_pnl
        self.balance += realized_pnl
        self.closed_trade_pnls.append(realized_pnl)

    def mark_to_market(
        self,
        open_trades: list[dict[str, Any]],
        bid_close: float,
        spread_price_dec: Decimal,
    ) -> None:
        bid_close_dec = Decimal(str(bid_close))
        ask_close = float(bid_close_dec + spread_price_dec)

        total_unrealized = 0.0
        for trade in open_trades:
            mark_price = (
                bid_close if trade["direction"] == "BUY" else ask_close
            )
            _, _, open_net_pnl = self.compute_trade_pnl(
                direction=trade["direction"],
                entry_price=trade["entry_price"],
                price=mark_price,
                volume=trade["volume"],
            )
            total_unrealized += open_net_pnl

        self.unrealized_pnl = total_unrealized
        self.equity = self.balance + self.unrealized_pnl

        if self.equity > self.peak_equity:
            self.peak_equity = self.equity

        self.current_drawdown = max(0.0, self.peak_equity - self.equity)
        self.current_drawdown_pct = (
            (self.current_drawdown / self.peak_equity) * 100.0
            if self.peak_equity > 0
            else 0.0
        )
        self.max_drawdown = max(self.max_drawdown, self.current_drawdown)
        self.max_drawdown_pct = max(
            self.max_drawdown_pct, self.current_drawdown_pct
        )
        self._refresh_daily_metrics()

    def get_performance_summary(self) -> dict[str, Any]:
        total_trades = len(self.closed_trade_pnls)
        winning_trades = sum(1 for pnl in self.closed_trade_pnls if pnl > 0)
        losing_trades = sum(1 for pnl in self.closed_trade_pnls if pnl < 0)
        breakeven_trades = sum(1 for pnl in self.closed_trade_pnls if pnl == 0)
        win_rate = (
            (winning_trades / total_trades) * 100.0 if total_trades > 0 else 0.0
        )

        gross_profit = sum(pnl for pnl in self.closed_trade_pnls if pnl > 0)
        gross_loss = abs(sum(pnl for pnl in self.closed_trade_pnls if pnl < 0))

        if gross_loss > 0:
            profit_factor: float | None = gross_profit / gross_loss
        elif gross_profit > 0:
            profit_factor = None
        else:
            profit_factor = 0.0

        net_profit = self.balance - self.initial_balance
        total_return_pct = (net_profit / self.initial_balance) * 100.0

        return {
            "total_trades": total_trades,
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "breakeven_trades": breakeven_trades,
            "win_rate": win_rate,
            "gross_profit": gross_profit,
            "gross_loss": gross_loss,
            "profit_factor": profit_factor,
            "net_profit": net_profit,
            "total_return_pct": total_return_pct,
            "max_drawdown": self.max_drawdown,
            "max_drawdown_pct": self.max_drawdown_pct,
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            "initial_balance": self.initial_balance,
            "balance": self.balance,
            "equity": self.equity,
            "unrealized_pnl": self.unrealized_pnl,
            "peak_equity": self.peak_equity,
            "current_drawdown": self.current_drawdown,
            "current_drawdown_pct": self.current_drawdown_pct,
            "max_drawdown": self.max_drawdown,
            "max_drawdown_pct": self.max_drawdown_pct,
            "current_day": self.current_day,
            "day_start_equity": self.day_start_equity,
            "trades_today": self.trades_today,
            "daily_pnl": self.daily_pnl,
            "daily_loss_percentage": self.daily_loss_percentage,
            "performance": self.get_performance_summary(),
        }
