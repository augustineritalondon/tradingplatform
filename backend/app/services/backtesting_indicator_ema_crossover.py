"""Indicator-based EMA 9/21 Crossover Strategy with H4 alignment and range filters.

Completely independent from ``ema_flow`` and ``smc`` strategies.

Timeframe architecture:
- H4: EMA 9, EMA 21, ATR 14, separation_atr, ema21_slope_atr (3-bar lookback).
  Used for directional alignment (H4 EMA9 > EMA21 for BUY, < for SELL) and
  experimental range filtering (Candidates A, B, C).
- Entry timeframe (configurable: M5 or M15): EMA 9 / EMA 21 crossover detection,
  Williams 5-bar confirmed swing highs/lows, and opposite-crossover exits.
- Execution timeframe (M1): Causal fill at the first eligible M1 candle open
  where ``m1_open_time >= signal_confirmation_time``, with actual M1 spread.

Deterministic M1 event ordering on every M1 candle:
1. Evaluate protective SL/TP for any existing open position (gap opens first;
   if both SL and TP are touched intrabar, conservative ``STOP_LOSS`` wins).
   Update MAE/MFE.
2. Process any pending opposite-crossover exit whose confirmation time is
   ``<= m1_open_time``.
3. If no position is open, process any pending eligible entry signal whose
   confirmation time is ``<= m1_open_time``. (Max 1 open position at a time;
   entry signals arriving while a position is open are skipped and logged.)
4. Evaluate protective SL/TP for a newly opened position on the same M1 candle
   and initialize/update its MAE/MFE.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from decimal import Decimal
import math
from typing import Any

from app.services.backtesting_account import BacktestAccountConfig
from app.services.backtesting_data import TIMEFRAME_MINUTES
from app.services.backtesting_ema_flow import _ATR, _EMA
from app.services.backtesting_strategy import BacktestExecutionConfig

STRATEGY_ID = "indicator_ema_crossover"
STRATEGY_DISPLAY_NAME = "Indicator EMA Crossover"
ALLOWED_ENTRY_TIMEFRAMES = ("M5", "M15")
ALLOWED_RANGE_FILTERS = ("BASELINE", "A", "B", "C")
SLOPE_LOOKBACK_H4_BARS = 3

RANGE_FILTER_CANDIDATES: dict[str, dict[str, float] | None] = {
    "BASELINE": None,
    "A": {"min_separation_atr": 0.15, "min_abs_slope_atr": 0.10},
    "B": {"min_separation_atr": 0.20, "min_abs_slope_atr": 0.10},
    "C": {"min_separation_atr": 0.25, "min_abs_slope_atr": 0.15},
}


def _finite(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )


def _round_price(value: float, point_size: float) -> float:
    return float(round(Decimal(str(value)), 8))


def classify_range_filter(
    *,
    direction: str,
    separation_atr: float | None,
    ema21_slope_atr: float | None,
    filter_candidate: str,
) -> tuple[str, bool]:
    """Classify a strong H4-aligned signal under the selected filter candidate.

    Returns ``(classification, accepted)`` where classification is one of:
    ``BASELINE_PASS``, ``DIRECTIONAL``, ``RANGE``, ``UNCERTAIN``,
    ``SLOPE_CONFLICT``.
    """
    if filter_candidate not in RANGE_FILTER_CANDIDATES:
        raise ValueError(
            f"Unsupported range_filter: {filter_candidate!r}; "
            f"expected one of {list(ALLOWED_RANGE_FILTERS)}"
        )
    if direction not in ("BUY", "SELL"):
        raise ValueError(f"direction must be BUY or SELL, got {direction!r}")

    thresholds = RANGE_FILTER_CANDIDATES[filter_candidate]
    if thresholds is None:
        return "BASELINE_PASS", True

    if not _finite(separation_atr) or not _finite(ema21_slope_atr):
        return "UNCERTAIN", False

    sep = float(separation_atr)  # type: ignore[arg-type]
    slope = float(ema21_slope_atr)  # type: ignore[arg-type]
    min_sep = thresholds["min_separation_atr"]
    min_slope = thresholds["min_abs_slope_atr"]

    sep_ok = sep >= min_sep
    slope_ok = abs(slope) >= min_slope

    if not sep_ok and not slope_ok:
        return "RANGE", False

    if sep_ok and slope_ok:
        dir_sign = 1.0 if direction == "BUY" else -1.0
        aligned_slope = slope * dir_sign
        if aligned_slope > 0:
            return "DIRECTIONAL", True
        return "SLOPE_CONFLICT", False

    return "UNCERTAIN", False


def compute_h4_indicator_series(
    h4_candles: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Precompute closed H4 EMA9, EMA21, ATR14, separation_atr, and 3-bar slope."""
    ordered = sorted(h4_candles, key=lambda c: c["timestamp"])
    ema9_ind = _EMA(9)
    ema21_ind = _EMA(21)
    atr14_ind = _ATR(14)

    series: list[dict[str, Any]] = []
    for candle in ordered:
        e9 = ema9_ind.update(candle)
        e21 = ema21_ind.update(candle)
        atr = atr14_ind.update(candle)

        sep_atr: float | None = None
        slope_atr: float | None = None
        if e9 is not None and e21 is not None and atr is not None and atr > 0:
            sep_atr = abs(e9 - e21) / atr
        if (
            e21 is not None
            and atr is not None
            and atr > 0
            and len(series) >= SLOPE_LOOKBACK_H4_BARS
        ):
            prev_e21 = series[-SLOPE_LOOKBACK_H4_BARS]["ema21"]
            if prev_e21 is not None:
                slope_atr = (e21 - prev_e21) / atr

        series.append({
            "open_time": candle["timestamp"],
            "close_time": candle["timestamp"] + timedelta(hours=4),
            "ema9": e9,
            "ema21": e21,
            "atr14": atr,
            "separation_atr": sep_atr,
            "ema21_slope_atr": slope_atr,
        })
    return series


def validate_candles_report(
    candles: list[dict[str, Any]],
    timeframe: str,
) -> dict[str, Any]:
    """Validate a loaded candle series and return a structured audit report."""
    expected_step = timedelta(minutes=TIMEFRAME_MINUTES[timeframe])
    duplicates = 0
    out_of_order = 0
    invalid_ohlc = 0
    invalid_spread = 0
    gaps = 0
    missing_intervals = 0
    misaligned_timestamps = 0

    seen: set[datetime] = set()
    prev_ts: datetime | None = None

    for c in candles:
        ts = c.get("timestamp")
        if not isinstance(ts, datetime):
            invalid_ohlc += 1
            continue
        if ts in seen:
            duplicates += 1
        seen.add(ts)
        if prev_ts is not None:
            if ts < prev_ts:
                out_of_order += 1
            elif ts > prev_ts + expected_step:
                gaps += 1
                diff_minutes = int((ts - prev_ts).total_seconds() // 60)
                tf_min = TIMEFRAME_MINUTES[timeframe]
                if diff_minutes > tf_min:
                    missing_intervals += (diff_minutes // tf_min) - 1
        prev_ts = ts

        if TIMEFRAME_MINUTES[timeframe] > 1:
            total_min = ts.hour * 60 + ts.minute
            if total_min % TIMEFRAME_MINUTES[timeframe] != 0 or ts.second != 0:
                misaligned_timestamps += 1

        try:
            o, h, l, cl = float(c["open"]), float(c["high"]), float(c["low"]), float(c["close"])
            if not all(math.isfinite(x) for x in (o, h, l, cl)) or h < l or h < max(o, cl) or l > min(o, cl):
                invalid_ohlc += 1
        except (KeyError, TypeError, ValueError):
            invalid_ohlc += 1

        spread = c.get("spread", 0)
        if isinstance(spread, bool) or not isinstance(spread, (int, float)) or not math.isfinite(spread) or spread < 0:
            invalid_spread += 1

    return {
        "timeframe": timeframe,
        "count": len(candles),
        "start": candles[0]["timestamp"].isoformat() if candles else None,
        "end": candles[-1]["timestamp"].isoformat() if candles else None,
        "duplicates": duplicates,
        "out_of_order": out_of_order,
        "invalid_ohlc": invalid_ohlc,
        "invalid_spread": invalid_spread,
        "gaps": gaps,
        "missing_intervals": missing_intervals,
        "misaligned_timestamps": misaligned_timestamps,
    }


class IndicatorEMACrossoverRules:
    """Tracks EMA 9/21 crossovers and Williams 5-bar confirmed swings."""

    def __init__(self, entry_timeframe: str = "M5") -> None:
        if entry_timeframe not in ALLOWED_ENTRY_TIMEFRAMES:
            raise ValueError("entry_timeframe must be M5 or M15")
        self.entry_timeframe = entry_timeframe
        self.tf_duration = timedelta(minutes=TIMEFRAME_MINUTES[entry_timeframe])
        self.ema9_ind = _EMA(9)
        self.ema21_ind = _EMA(21)
        self.prev_ema9: float | None = None
        self.prev_ema21: float | None = None
        self.window: deque[dict[str, Any]] = deque(maxlen=5)
        self.latest_swing_low: dict[str, Any] | None = None
        self.latest_swing_high: dict[str, Any] | None = None
        self.last_timestamp: datetime | None = None

    def _update_swings(self, candle: dict[str, Any]) -> None:
        ts = candle["timestamp"]
        if self.last_timestamp is not None and ts <= self.last_timestamp:
            raise ValueError("Entry candles must be strictly chronological")
        self.last_timestamp = ts

        self.window.append({
            "timestamp": ts,
            "high": float(candle["high"]),
            "low": float(candle["low"]),
        })
        if len(self.window) < 5:
            return

        bars = list(self.window)
        center = bars[2]
        surrounding = (bars[0], bars[1], bars[3], bars[4])
        confirmation_time = ts + self.tf_duration

        if all(center["low"] < b["low"] for b in surrounding):
            self.latest_swing_low = {
                "type": "SWING_LOW",
                "price": center["low"],
                "center_timestamp": center["timestamp"],
                "confirmation_timestamp": confirmation_time,
            }
        if all(center["high"] > b["high"] for b in surrounding):
            self.latest_swing_high = {
                "type": "SWING_HIGH",
                "price": center["high"],
                "center_timestamp": center["timestamp"],
                "confirmation_timestamp": confirmation_time,
            }

    def on_closed_candle(self, candle: dict[str, Any]) -> dict[str, Any]:
        """Process one fully closed entry-timeframe candle."""
        self._update_swings(candle)
        ema9 = self.ema9_ind.update(candle)
        ema21 = self.ema21_ind.update(candle)

        bullish_cross = False
        bearish_cross = False
        if (
            self.prev_ema9 is not None
            and self.prev_ema21 is not None
            and ema9 is not None
            and ema21 is not None
        ):
            bullish_cross = self.prev_ema9 <= self.prev_ema21 and ema9 > ema21
            bearish_cross = self.prev_ema9 >= self.prev_ema21 and ema9 < ema21

        if ema9 is not None and ema21 is not None:
            self.prev_ema9 = ema9
            self.prev_ema21 = ema21

        signal_time = candle["timestamp"] + self.tf_duration
        return {
            "entry_candle_time": candle["timestamp"],
            "signal_time": signal_time,
            "ema9": ema9,
            "ema21": ema21,
            "bullish_cross": bullish_cross,
            "bearish_cross": bearish_cross,
            "latest_swing_low": (
                dict(self.latest_swing_low) if self.latest_swing_low else None
            ),
            "latest_swing_high": (
                dict(self.latest_swing_high) if self.latest_swing_high else None
            ),
        }


def _compute_max_drawdown(curve: list[float]) -> float:
    peak = 0.0
    max_dd = 0.0
    for val in curve:
        if val > peak:
            peak = val
        dd = peak - val
        if dd > max_dd:
            max_dd = dd
    return max_dd


def _compute_consecutive_streaks(outcomes: list[str]) -> tuple[int, int]:
    max_w = max_l = cur_w = cur_l = 0
    for o in outcomes:
        if o == "WIN":
            cur_w += 1
            cur_l = 0
            max_w = max(max_w, cur_w)
        elif o == "LOSS":
            cur_l += 1
            cur_w = 0
            max_l = max(max_l, cur_l)
        else:
            cur_w = 0
            cur_l = 0
    return max_w, max_l


def _serialize_ts(val: datetime | str | None) -> str | None:
    if isinstance(val, datetime):
        return val.isoformat()
    return val


class IndicatorEMACrossoverReplay:
    """Causal, deterministic M1 replay for the Indicator EMA Crossover strategy."""

    def __init__(
        self,
        *,
        timeframe_data: dict[str, list[dict[str, Any]]],
        entry_timeframe: str = "M5",
        range_filter: str = "BASELINE",
        symbol: str = "Volatility 25 Index",
        execution_config: BacktestExecutionConfig,
        account_config: BacktestAccountConfig | None = None,
        start_time: datetime | None = None,
        end_exclusive: datetime | None = None,
    ) -> None:
        if entry_timeframe not in ALLOWED_ENTRY_TIMEFRAMES:
            raise ValueError("entry_timeframe must be M5 or M15")
        if range_filter not in RANGE_FILTER_CANDIDATES:
            raise ValueError(
                f"range_filter must be one of {list(ALLOWED_RANGE_FILTERS)}"
            )
        for tf in ("M1", "H4", entry_timeframe):
            if tf not in timeframe_data:
                raise ValueError(f"Missing required timeframe data: {tf}")

        self.symbol = symbol
        self.entry_timeframe = entry_timeframe
        self.range_filter = range_filter
        self.execution_config = execution_config
        self.account_config = account_config
        self.point_size = float(execution_config.point_size)
        self.risk_reward_ratio = float(execution_config.risk_reward_ratio)
        self.start_time = start_time
        self.end_exclusive = end_exclusive

        self._m1_candles = sorted(
            [
                c for c in timeframe_data["M1"]
                if (end_exclusive is None or c["timestamp"] < end_exclusive)
            ],
            key=lambda c: c["timestamp"],
        )
        self._entry_candles = sorted(
            [
                c for c in timeframe_data[entry_timeframe]
                if (end_exclusive is None or c["timestamp"] < end_exclusive)
            ],
            key=lambda c: c["timestamp"],
        )
        self._h4_candles = sorted(
            [
                c for c in timeframe_data["H4"]
                if (end_exclusive is None or c["timestamp"] < end_exclusive)
            ],
            key=lambda c: c["timestamp"],
        )

        self._h4_series = compute_h4_indicator_series(self._h4_candles)
        self._h4_ptr = -1
        self._entry_ptr = 0
        self._entry_duration = timedelta(minutes=TIMEFRAME_MINUTES[entry_timeframe])
        self._rules = IndicatorEMACrossoverRules(entry_timeframe=entry_timeframe)

        # State
        self.decision_count = 0
        self._trade_seq = 0
        self.open_trade: dict[str, Any] | None = None
        self.pending_entry: dict[str, Any] | None = None
        self.pending_exit: dict[str, Any] | None = None

        self.closed_trades: list[dict[str, Any]] = []
        self.filtered_signals: list[dict[str, Any]] = []
        self.skipped_signals: list[dict[str, Any]] = []
        self.rejected_entries: list[dict[str, Any]] = []

        self.signal_stats: dict[str, int] = {
            "total_strong_signals": 0,
            "buy_signals": 0,
            "sell_signals": 0,
            "accepted_signals": 0,
            "blocked_signals": 0,
            "range_blocked": 0,
            "uncertain_blocked": 0,
            "slope_conflict_blocked": 0,
            "skipped_open_position": 0,
            "rejected_invalid_data": 0,
        }

        self.equity_curve: list[dict[str, Any]] = []
        self._realized_price_pnl = 0.0
        self._realized_monetary_pnl = 0.0
        self._initial_balance = (
            float(account_config.initial_balance)
            if account_config is not None
            else 0.0
        )
        self._current_balance = self._initial_balance
        self._peak_equity = self._initial_balance
        self._max_drawdown = 0.0
        self._max_drawdown_pct = 0.0
        self._peak_price_pnl = 0.0
        self._max_price_drawdown = 0.0

        self.data_validation = {
            "M1": validate_candles_report(self._m1_candles, "M1"),
            entry_timeframe: validate_candles_report(self._entry_candles, entry_timeframe),
            "H4": validate_candles_report(self._h4_candles, "H4"),
        }
        self._warmed_up = False

    def _advance_h4_to(self, target_time: datetime) -> dict[str, Any] | None:
        while (
            self._h4_ptr + 1 < len(self._h4_series)
            and self._h4_series[self._h4_ptr + 1]["close_time"] <= target_time
        ):
            self._h4_ptr += 1
        return self._h4_series[self._h4_ptr] if self._h4_ptr >= 0 else None

    def _process_entry_candles_up_to(
        self,
        cutoff_time: datetime,
        *,
        allow_trading: bool,
    ) -> None:
        while self._entry_ptr < len(self._entry_candles):
            candle = self._entry_candles[self._entry_ptr]
            close_time = candle["timestamp"] + self._entry_duration
            if close_time > cutoff_time:
                break
            self._entry_ptr += 1
            sig_info = self._rules.on_closed_candle(candle)
            if not allow_trading:
                continue

            self.decision_count += 1
            bull = sig_info["bullish_cross"]
            bear = sig_info["bearish_cross"]
            if not bull and not bear:
                continue

            # 1. Opposite crossover exit ALWAYS triggers (even if weak or filtered out)
            if self.open_trade is not None and self.pending_exit is None:
                open_dir = self.open_trade["direction"]
                if (open_dir == "BUY" and bear) or (open_dir == "SELL" and bull):
                    self.pending_exit = {
                        "trade_id": self.open_trade["trade_id"],
                        "exit_signal_time": close_time,
                        "exit_reason": "OPPOSITE_CROSSOVER",
                        "exit_entry_ema9": sig_info["ema9"],
                        "exit_entry_ema21": sig_info["ema21"],
                    }

            # 2. Check H4 directional alignment for entry signal
            h4_state = self._advance_h4_to(close_time)
            if (
                h4_state is None
                or h4_state["ema9"] is None
                or h4_state["ema21"] is None
            ):
                continue

            direction: str | None = None
            if bull and h4_state["ema9"] > h4_state["ema21"]:
                direction = "BUY"
            elif bear and h4_state["ema9"] < h4_state["ema21"]:
                direction = "SELL"
            if direction is None:
                continue

            self.signal_stats["total_strong_signals"] += 1
            if direction == "BUY":
                self.signal_stats["buy_signals"] += 1
            else:
                self.signal_stats["sell_signals"] += 1

            # 3. Range filter classification
            classification, accepted = classify_range_filter(
                direction=direction,
                separation_atr=h4_state["separation_atr"],
                ema21_slope_atr=h4_state["ema21_slope_atr"],
                filter_candidate=self.range_filter,
            )
            signal_record = {
                "signal_candle_timestamp": candle["timestamp"].isoformat(),
                "signal_confirmation_timestamp": close_time.isoformat(),
                "direction": direction,
                "entry_ema9": sig_info["ema9"],
                "entry_ema21": sig_info["ema21"],
                "h4_close_time": h4_state["close_time"].isoformat(),
                "h4_ema9": h4_state["ema9"],
                "h4_ema21": h4_state["ema21"],
                "h4_atr14": h4_state["atr14"],
                "separation_atr": h4_state["separation_atr"],
                "ema21_slope_atr": h4_state["ema21_slope_atr"],
                "filter_classification": classification,
                "filter_candidate": self.range_filter,
            }

            if not accepted:
                self.signal_stats["blocked_signals"] += 1
                if classification == "RANGE":
                    self.signal_stats["range_blocked"] += 1
                elif classification == "SLOPE_CONFLICT":
                    self.signal_stats["slope_conflict_blocked"] += 1
                else:
                    self.signal_stats["uncertain_blocked"] += 1
                self.filtered_signals.append(signal_record)
                continue

            self.signal_stats["accepted_signals"] += 1

            # 4. Max 1 open position: skip entry if a position is already open
            # (or if an entry is already queued ahead of it).
            if self.open_trade is not None or self.pending_entry is not None:
                self.signal_stats["skipped_open_position"] += 1
                self.skipped_signals.append({
                    **signal_record,
                    "reason": "POSITION_ALREADY_OPEN",
                })
                continue

            swing_ref = (
                sig_info["latest_swing_low"]
                if direction == "BUY"
                else sig_info["latest_swing_high"]
            )
            self.pending_entry = {
                **signal_record,
                "signal_confirmation_dt": close_time,
                "swing_ref": swing_ref,
            }

    def warm_up(self, start_time: datetime) -> None:
        """Warm up indicators and confirmed swings before start_time without trading."""
        if self._warmed_up:
            return
        self.start_time = start_time
        self._advance_h4_to(start_time)
        self._process_entry_candles_up_to(start_time, allow_trading=False)
        self._warmed_up = True

    def _update_excursions(self, trade: dict[str, Any], m1_candle: dict[str, Any]) -> None:
        spread_price = float(m1_candle.get("spread", 0)) * self.point_size
        entry_fill = trade["entry_price"]
        if trade["direction"] == "BUY":
            # BUY exits at bid
            best_price = float(m1_candle["high"])
            worst_price = float(m1_candle["low"])
            favorable = best_price - entry_fill
            adverse = entry_fill - worst_price
        else:
            # SELL exits at ask (bid + spread)
            best_price = float(m1_candle["low"]) + spread_price
            worst_price = float(m1_candle["high"]) + spread_price
            favorable = entry_fill - best_price
            adverse = worst_price - entry_fill

        if favorable > trade["mfe"]:
            trade["mfe"] = favorable
        if adverse > trade["mae"]:
            trade["mae"] = adverse

    def _check_protective_exit(
        self,
        trade: dict[str, Any],
        m1_candle: dict[str, Any],
    ) -> tuple[float, str] | None:
        sl = trade["stop_loss"]
        tp = trade["take_profit"]
        if sl is None or tp is None:
            return None

        spread_price = float(m1_candle.get("spread", 0)) * self.point_size
        bid_open = float(m1_candle["open"])
        bid_high = float(m1_candle["high"])
        bid_low = float(m1_candle["low"])

        if trade["direction"] == "BUY":
            # BUY evaluates against BID prices
            if bid_open <= sl:
                return bid_open, "STOP_LOSS"
            if bid_open >= tp:
                return bid_open, "TAKE_PROFIT"
            hit_sl = bid_low <= sl
            hit_tp = bid_high >= tp
            if hit_sl and hit_tp:
                return sl, "STOP_LOSS"  # Conservative: assume SL first
            if hit_sl:
                return sl, "STOP_LOSS"
            if hit_tp:
                return tp, "TAKE_PROFIT"
        else:
            # SELL evaluates against ASK prices (bid + spread)
            ask_open = bid_open + spread_price
            ask_high = bid_high + spread_price
            ask_low = bid_low + spread_price
            if ask_open >= sl:
                return ask_open, "STOP_LOSS"
            if ask_open <= tp:
                return ask_open, "TAKE_PROFIT"
            hit_sl = ask_high >= sl
            hit_tp = ask_low <= tp
            if hit_sl and hit_tp:
                return sl, "STOP_LOSS"  # Conservative: assume SL first
            if hit_sl:
                return sl, "STOP_LOSS"
            if hit_tp:
                return tp, "TAKE_PROFIT"

        return None

    def _compute_volume(
        self,
        entry_fill: float,
        stop_loss: float | None,
    ) -> tuple[float | None, float | None, float]:
        """Return (volume, estimated_commission, risk_amount_monetary)."""
        if self.account_config is None:
            return None, None, 0.0

        spec = self.account_config.symbol_spec
        risk_cfg = self.account_config.risk_config
        sizing_mode = risk_cfg.get("sizing_mode", "RISK_BASED")
        comm_per_lot = float(spec.commission_per_lot)

        if sizing_mode == "FIXED_LOT" and risk_cfg.get("fixed_lot_size"):
            vol = float(risk_cfg["fixed_lot_size"])
            est_comm = vol * comm_per_lot
            risk_amt = 0.0
            if stop_loss is not None:
                dist = abs(entry_fill - stop_loss)
                risk_amt = ((dist / spec.tick_size) * spec.tick_value) * vol + est_comm
            return vol, est_comm, risk_amt

        if stop_loss is None:
            # No-swing trade under RISK_BASED mode: no fixed risk basis to size from;
            # still open trade so it is never silently dropped.
            return None, 0.0, 0.0

        balance = self._current_balance
        risk_pct = float(risk_cfg["risk_per_trade"])
        risk_budget = balance * (risk_pct / 100.0)
        dist = abs(entry_fill - stop_loss)
        if dist <= 0:
            return None, 0.0, 0.0
        loss_per_lot = (dist / spec.tick_size) * spec.tick_value
        total_risk_per_lot = loss_per_lot + comm_per_lot
        if total_risk_per_lot <= 0:
            return None, 0.0, 0.0
        raw_vol = risk_budget / total_risk_per_lot
        steps = math.floor((raw_vol / spec.volume_step) + 1e-9)
        vol = round(steps * spec.volume_step, 8)
        max_steps = math.floor((spec.max_volume / spec.volume_step) + 1e-9)
        vol = min(vol, round(max_steps * spec.volume_step, 8))
        if vol < spec.min_volume:
            return None, 0.0, 0.0
        est_comm = vol * comm_per_lot
        est_risk = loss_per_lot * vol + est_comm
        return vol, est_comm, est_risk

    def _close_trade(
        self,
        trade: dict[str, Any],
        exit_time: datetime,
        exit_price: float,
        exit_reason: str,
        spread_points_at_exit: int,
    ) -> dict[str, Any]:
        entry_fill = trade["entry_price"]
        direction = trade["direction"]
        signed_move = (exit_price - entry_fill) if direction == "BUY" else (entry_fill - exit_price)
        spread_price_entry = trade["spread_at_entry"] * self.point_size
        gross_move = (
            signed_move + spread_price_entry
            if direction == "BUY"
            else signed_move + spread_points_at_exit * self.point_size
        )

        initial_risk = trade["initial_risk"]
        r_multiple: float | None = None
        if initial_risk is not None and initial_risk > 0:
            r_multiple = round(signed_move / initial_risk, 6)

        volume = trade["volume"]
        commission = 0.0
        realized_pnl: float | None = None
        if self.account_config is not None and volume is not None:
            spec = self.account_config.symbol_spec
            gross_money = (signed_move / spec.tick_size) * spec.tick_value * volume
            commission = float(spec.commission_per_lot) * volume
            realized_pnl = gross_money - commission
            self._realized_monetary_pnl += realized_pnl
            self._current_balance = self._initial_balance + self._realized_monetary_pnl
            if self._current_balance > self._peak_equity:
                self._peak_equity = self._current_balance
            dd = self._peak_equity - self._current_balance
            if dd > self._max_drawdown:
                self._max_drawdown = dd
                self._max_drawdown_pct = (
                    (dd / self._peak_equity) * 100.0 if self._peak_equity > 0 else 0.0
                )

        self._realized_price_pnl += signed_move
        if self._realized_price_pnl > self._peak_price_pnl:
            self._peak_price_pnl = self._realized_price_pnl
        p_dd = self._peak_price_pnl - self._realized_price_pnl
        if p_dd > self._max_price_drawdown:
            self._max_price_drawdown = p_dd

        entry_dt = datetime.fromisoformat(trade["entry_timestamp"])
        holding_seconds = max(0.0, (exit_time - entry_dt).total_seconds())

        outcome_basis = realized_pnl if realized_pnl is not None else signed_move
        if outcome_basis > 1e-9:
            outcome = "WIN"
        elif outcome_basis < -1e-9:
            outcome = "LOSS"
        else:
            outcome = "BREAKEVEN"

        closed = {
            **trade,
            "exit_timestamp": exit_time.isoformat(),
            "exit_reason": exit_reason,
            "exit_price": _round_price(exit_price, self.point_size),
            "spread_at_exit": spread_points_at_exit,
            "gross_price_movement": round(gross_move, 6),
            "net_price_movement": round(signed_move, 6),
            "r_multiple": r_multiple,
            "commission": round(commission, 6) if self.account_config else None,
            "realized_pnl": round(realized_pnl, 6) if realized_pnl is not None else None,
            "holding_seconds": round(holding_seconds, 2),
            "mae": round(trade["mae"], 6),
            "mfe": round(trade["mfe"], 6),
            "outcome": outcome,
            "status": "CLOSED",
        }
        self.closed_trades.append(closed)
        self.open_trade = None
        self.pending_exit = None

        self.equity_curve.append({
            "timestamp": exit_time.isoformat(),
            "balance": round(self._current_balance, 2) if self.account_config else round(self._realized_price_pnl, 6),
            "equity": round(self._current_balance, 2) if self.account_config else round(self._realized_price_pnl, 6),
            "unrealized_pnl": 0.0,
            "drawdown_pct": round(self._max_drawdown_pct, 4),
            "realized_price_pnl": round(self._realized_price_pnl, 6),
        })
        return closed

    def process_m1_candle(self, m1_candle: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        """Process a single M1 execution candle following the documented event ordering."""
        events: dict[str, list[dict[str, Any]]] = {
            "opened": [],
            "closed": [],
            "rejected": [],
        }

        m1_open_time = m1_candle["timestamp"]
        spread_pts = int(m1_candle.get("spread", 0))
        spread_price = spread_pts * self.point_size
        bid_open = float(m1_candle["open"])
        ask_open = bid_open + spread_price

        # First evaluate any entry-timeframe candles that closed at or before m1_open_time
        self._process_entry_candles_up_to(m1_open_time, allow_trading=True)

        # STEP 1: Protective SL/TP for existing open position
        if self.open_trade is not None:
            self._update_excursions(self.open_trade, m1_candle)
            prot = self._check_protective_exit(self.open_trade, m1_candle)
            if prot is not None:
                exit_price, reason = prot
                closed = self._close_trade(
                    self.open_trade,
                    m1_open_time,
                    exit_price,
                    reason,
                    spread_pts,
                )
                events["closed"].append(closed)

        # STEP 2: Pending opposite-crossover exit eligible at or before m1_open_time
        if (
            self.open_trade is not None
            and self.pending_exit is not None
            and m1_open_time >= self.pending_exit["exit_signal_time"]
        ):
            exit_price = bid_open if self.open_trade["direction"] == "BUY" else ask_open
            closed = self._close_trade(
                self.open_trade,
                m1_open_time,
                exit_price,
                self.pending_exit["exit_reason"],
                spread_pts,
            )
            events["closed"].append(closed)

        # STEP 3: Pending entry signal eligible at or before m1_open_time (max 1 open)
        if (
            self.open_trade is None
            and self.pending_entry is not None
            and m1_open_time >= self.pending_entry["signal_confirmation_dt"]
        ):
            pe = self.pending_entry
            self.pending_entry = None
            direction = pe["direction"]
            entry_fill = ask_open if direction == "BUY" else bid_open

            swing_ref = pe.get("swing_ref")
            stop_loss: float | None = None
            take_profit: float | None = None
            initial_risk: float | None = None
            swing_type = "NO_SWING"
            swing_center_ts: str | None = None
            swing_confirm_ts: str | None = None

            if swing_ref is not None:
                candidate_sl = float(swing_ref["price"])
                valid_side = (
                    (direction == "BUY" and 0 < candidate_sl < entry_fill)
                    or (direction == "SELL" and candidate_sl > entry_fill)
                )
                if valid_side:
                    stop_loss = _round_price(candidate_sl, self.point_size)
                    initial_risk = abs(entry_fill - stop_loss)
                    raw_tp = (
                        entry_fill + self.risk_reward_ratio * initial_risk
                        if direction == "BUY"
                        else entry_fill - self.risk_reward_ratio * initial_risk
                    )
                    take_profit = _round_price(raw_tp, self.point_size)
                    swing_type = swing_ref["type"]
                    swing_center_ts = _serialize_ts(swing_ref["center_timestamp"])
                    swing_confirm_ts = _serialize_ts(swing_ref["confirmation_timestamp"])

            volume, est_comm, risk_amt = self._compute_volume(entry_fill, stop_loss)

            self._trade_seq += 1
            trade_id = f"IEC-{self.entry_timeframe}-{self.range_filter}-{self._trade_seq:04d}"
            trade: dict[str, Any] = {
                "trade_id": trade_id,
                "strategy_id": STRATEGY_ID,
                "symbol": self.symbol,
                "entry_timeframe": self.entry_timeframe,
                "filter_candidate": self.range_filter,
                "direction": direction,
                "signal_timestamp": pe["signal_confirmation_timestamp"],
                "signal_candle_timestamp": pe["signal_candle_timestamp"],
                "signal_confirmation_timestamp": pe["signal_confirmation_timestamp"],
                "entry_timestamp": m1_open_time.isoformat(),
                "entry_bid": bid_open,
                "entry_ask": ask_open,
                "entry_price": _round_price(entry_fill, self.point_size),
                "spread_at_entry": spread_pts,
                "spread_points": spread_pts,
                "entry_ema9": pe["entry_ema9"],
                "entry_ema21": pe["entry_ema21"],
                "h4_close_time": pe["h4_close_time"],
                "h4_ema9": pe["h4_ema9"],
                "h4_ema21": pe["h4_ema21"],
                "h4_atr14": pe["h4_atr14"],
                "separation_atr": pe["separation_atr"],
                "ema21_slope_atr": pe["ema21_slope_atr"],
                "filter_classification": pe["filter_classification"],
                "swing_type": swing_type,
                "exit_mode": "swing" if stop_loss is not None else "no_swing",
                "swing_center_timestamp": swing_center_ts,
                "swing_confirmation_timestamp": swing_confirm_ts,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "initial_risk": round(initial_risk, 6) if initial_risk is not None else None,
                "volume": volume,
                "risk_amount": round(risk_amt, 2) if self.account_config else None,
                "estimated_commission": round(est_comm, 6) if est_comm is not None else None,
                "exit_timestamp": None,
                "exit_reason": None,
                "exit_price": None,
                "spread_at_exit": None,
                "gross_price_movement": None,
                "net_price_movement": None,
                "r_multiple": None,
                "commission": None,
                "realized_pnl": None,
                "holding_seconds": None,
                "mae": 0.0,
                "mfe": 0.0,
                "outcome": None,
                "status": "OPEN",
                "rejection_reason": None,
            }
            self.open_trade = trade
            events["opened"].append(dict(trade))

            # STEP 4: Same-candle protective check on the newly opened position
            self._update_excursions(self.open_trade, m1_candle)
            prot_new = self._check_protective_exit(self.open_trade, m1_candle)
            if prot_new is not None:
                exit_price, reason = prot_new
                closed = self._close_trade(
                    self.open_trade,
                    m1_open_time,
                    exit_price,
                    reason,
                    spread_pts,
                )
                events["closed"].append(closed)

        return events

    def build_summary(self) -> dict[str, Any]:
        """Compute overall, swing-protected, and no-swing performance metrics."""
        closed = self.closed_trades
        total_closed = len(closed)
        use_monetary = self.account_config is not None and all(
            t["realized_pnl"] is not None for t in closed
        ) and total_closed > 0

        def _pnl(t: dict[str, Any]) -> float:
            return float(t["realized_pnl"]) if use_monetary else float(t["net_price_movement"])

        wins = [t for t in closed if t["outcome"] == "WIN"]
        losses = [t for t in closed if t["outcome"] == "LOSS"]
        breakevens = [t for t in closed if t["outcome"] == "BREAKEVEN"]

        gross_profit = sum(_pnl(t) for t in wins)
        gross_loss = abs(sum(_pnl(t) for t in losses))
        net_pnl = sum(_pnl(t) for t in closed)
        profit_factor = round(gross_profit / gross_loss, 4) if gross_loss > 1e-12 else None
        win_rate = round((len(wins) / total_closed) * 100.0, 2) if total_closed > 0 else 0.0
        avg_pnl = round(net_pnl / total_closed, 4) if total_closed > 0 else 0.0
        largest_win = round(max((_pnl(t) for t in wins), default=0.0), 4)
        largest_loss = round(min((_pnl(t) for t in losses), default=0.0), 4)
        max_consec_wins, max_consec_losses = _compute_consecutive_streaks(
            [t["outcome"] for t in closed]
        )
        total_hold = sum(float(t["holding_seconds"] or 0.0) for t in closed)
        avg_hold = round(total_hold / total_closed, 2) if total_closed > 0 else 0.0

        # Swing-protected statistics
        swing_trades = [t for t in closed if t["exit_mode"] == "swing"]
        swing_wins = [t for t in swing_trades if t["outcome"] == "WIN"]
        swing_r_vals = [float(t["r_multiple"]) for t in swing_trades if t["r_multiple"] is not None]
        swing_pos_r = sum(r for r in swing_r_vals if r > 0)
        swing_neg_r = abs(sum(r for r in swing_r_vals if r < 0))
        swing_stats = {
            "count": len(swing_trades),
            "sl_exits": sum(1 for t in swing_trades if t["exit_reason"] == "STOP_LOSS"),
            "tp_exits": sum(1 for t in swing_trades if t["exit_reason"] == "TAKE_PROFIT"),
            "opposite_crossover_exits": sum(
                1 for t in swing_trades if t["exit_reason"] == "OPPOSITE_CROSSOVER"
            ),
            "win_rate": (
                round((len(swing_wins) / len(swing_trades)) * 100.0, 2)
                if swing_trades
                else 0.0
            ),
            "net_r": round(sum(swing_r_vals), 4),
            "average_r": (
                round(sum(swing_r_vals) / len(swing_r_vals), 4)
                if swing_r_vals
                else 0.0
            ),
            "profit_factor_r": (
                round(swing_pos_r / swing_neg_r, 4) if swing_neg_r > 1e-12 else None
            ),
        }

        # No-swing statistics (strictly separated from R-multiples)
        no_swing_closed = [t for t in closed if t["exit_mode"] == "no_swing"]
        no_swing_open = (
            [self.open_trade]
            if self.open_trade is not None and self.open_trade["exit_mode"] == "no_swing"
            else []
        )
        ns_moves = [float(t["net_price_movement"]) for t in no_swing_closed]
        ns_maes = [float(t["mae"]) for t in no_swing_closed]
        ns_mfes = [float(t["mfe"]) for t in no_swing_closed]
        ns_holds = [float(t["holding_seconds"] or 0.0) for t in no_swing_closed]
        no_swing_stats = {
            "count": len(no_swing_closed),
            "buy_count": sum(1 for t in no_swing_closed if t["direction"] == "BUY"),
            "sell_count": sum(1 for t in no_swing_closed if t["direction"] == "SELL"),
            "winning_count": sum(1 for t in no_swing_closed if t["outcome"] == "WIN"),
            "losing_count": sum(1 for t in no_swing_closed if t["outcome"] == "LOSS"),
            "opposite_crossover_exits": sum(
                1 for t in no_swing_closed if t["exit_reason"] == "OPPOSITE_CROSSOVER"
            ),
            "net_price_movement": round(sum(ns_moves), 6),
            "average_price_movement": (
                round(sum(ns_moves) / len(ns_moves), 6) if ns_moves else 0.0
            ),
            "largest_loss": round(min(ns_moves, default=0.0), 6),
            "max_mae": round(max(ns_maes, default=0.0), 6),
            "average_mae": (
                round(sum(ns_maes) / len(ns_maes), 6) if ns_maes else 0.0
            ),
            "max_mfe": round(max(ns_mfes, default=0.0), 6),
            "average_holding_seconds": (
                round(sum(ns_holds) / len(ns_holds), 2) if ns_holds else 0.0
            ),
            "longest_holding_seconds": round(max(ns_holds, default=0.0), 2),
            "open_at_end": len(no_swing_open),
        }

        open_list = []
        if self.open_trade is not None:
            open_list.append({
                **self.open_trade,
                "exit_reason": "OPEN_AT_END",
                "status": "OPEN_AT_END",
            })

        total_return_pct = (
            round((self._realized_monetary_pnl / self._initial_balance) * 100.0, 4)
            if self.account_config and self._initial_balance > 0
            else 0.0
        )

        return {
            "performance": {
                "total_trades": total_closed,
                "winning_trades": len(wins),
                "losing_trades": len(losses),
                "breakeven_trades": len(breakevens),
                "win_rate": win_rate,
                "gross_profit": round(gross_profit, 4),
                "gross_loss": round(gross_loss, 4),
                "profit_factor": profit_factor,
                "net_profit": round(net_pnl, 4),
                "net_price_movement": round(self._realized_price_pnl, 6),
                "average_trade_pnl": avg_pnl,
                "largest_winning_trade": largest_win,
                "largest_losing_trade": largest_loss,
                "total_return_pct": total_return_pct,
                "max_drawdown": round(
                    self._max_drawdown if use_monetary else self._max_price_drawdown, 4
                ),
                "max_drawdown_pct": round(self._max_drawdown_pct, 4),
                "max_consecutive_wins": max_consec_wins,
                "max_consecutive_losses": max_consec_losses,
                "total_holding_seconds": round(total_hold, 2),
                "average_holding_seconds": avg_hold,
                "pnl_basis": "MONETARY" if use_monetary else "PRICE_MOVEMENT",
            },
            "account": {
                "initial_balance": self._initial_balance,
                "balance": round(self._current_balance, 2),
                "equity": round(self._current_balance, 2),
                "unrealized_pnl": 0.0,
                "peak_equity": round(self._peak_equity, 2),
                "max_drawdown": round(self._max_drawdown, 2),
                "max_drawdown_pct": round(self._max_drawdown_pct, 4),
            },
            "signal_stats": dict(self.signal_stats),
            "swing_stats": swing_stats,
            "no_swing_stats": no_swing_stats,
            "open_trades": open_list,
            "closed_trades": list(self.closed_trades),
            "filtered_signals": list(self.filtered_signals),
            "skipped_signals": list(self.skipped_signals),
            "rejected_trades": list(self.rejected_entries),
            "equity_curve": list(self.equity_curve),
            "data_validation": self.data_validation,
        }

    def run_all(self) -> dict[str, Any]:
        """Run the full replay across all M1 candles in the configured window."""
        tradable = [
            c for c in self._m1_candles
            if (self.start_time is None or c["timestamp"] >= self.start_time)
            and (self.end_exclusive is None or c["timestamp"] < self.end_exclusive)
        ]
        if tradable and not self._warmed_up:
            self.warm_up(tradable[0]["timestamp"])
        for candle in tradable:
            self.process_m1_candle(candle)
        return self.build_summary()
