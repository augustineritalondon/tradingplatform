from typing import Any
import copy

from app.services.backtesting_smc_replay import BacktestingSMCReplay
from app.services.backtesting_strategy import (
    BacktestExecutionConfig,
    BacktestingStrategy,
)
from app.services.risk_manager import calculate_stop_loss_take_profit
from app.services.stop_loss_engine import generate_swing_stop_loss
from app.services.strategy_engine import analyze_strategy


def _convert_swings_for_stop_loss(
    swings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for swing in swings:
        if not isinstance(swing, dict):
            continue

        if "swing_high" in swing or "swing_low" in swing:
            converted.append({
                "index": swing.get("index"),
                "timestamp": swing.get("timestamp"),
                "swing_high": swing.get("swing_high"),
                "swing_low": swing.get("swing_low"),
            })
            continue

        swing_type = swing.get("type")
        price = swing.get("price")
        if swing_type == "HIGH":
            converted.append({
                "index": swing.get("index"),
                "timestamp": swing.get("timestamp"),
                "swing_high": price,
                "swing_low": None,
            })
        elif swing_type == "LOW":
            converted.append({
                "index": swing.get("index"),
                "timestamp": swing.get("timestamp"),
                "swing_high": None,
                "swing_low": price,
            })

    return converted


class SMCStrategy(BacktestingStrategy):
    """Adapter for the existing multi-timeframe SMC strategy."""

    strategy_id = "smc"
    required_timeframes = ("M5", "M15", "H4")
    required_indicators = {
        timeframe: ("ema20", "ema50", "rsi", "atr")
        for timeframe in required_timeframes
    }
    decision_timeframe = "M5"
    exposes_smc_snapshot = True

    def __init__(self, entry_timeframe: str = "M5"):
        if entry_timeframe not in ("M15", "M5"):
            raise ValueError(
                f"Unsupported SMC entry_timeframe: {entry_timeframe!r}; expected 'M15' or 'M5'"
            )
        self.entry_timeframe = entry_timeframe
        if entry_timeframe == "M15":
            self.required_timeframes = ("M15", "H4")
            self.decision_timeframe = "M15"
        else:
            self.required_timeframes = ("M5", "M15", "H4")
            self.decision_timeframe = "M5"
        self.required_indicators = {
            timeframe: ("ema20", "ema50", "rsi", "atr")
            for timeframe in self.required_timeframes
        }

    def create_state(self) -> BacktestingSMCReplay:
        return BacktestingSMCReplay(timeframes=self.required_timeframes)

    def update_state(
        self,
        state: BacktestingSMCReplay,
        newly_closed: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        return state.update(newly_closed)

    def is_ready(
        self,
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
    ) -> bool:
        if not super().is_ready(indicator_snapshots, strategy_snapshot):
            return False

        if not isinstance(strategy_snapshot, dict):
            return False

        return all(
            strategy_snapshot.get(timeframe) is not None
            for timeframe in self.required_timeframes
        )

    def evaluate(
        self,
        symbol: str,
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
        latest_closed: dict[str, Any],
    ) -> dict[str, Any]:
        indicator_data = {
            timeframe: indicator_snapshots[timeframe]
            for timeframe in self.required_timeframes
        }
        smc_data = {
            timeframe: strategy_snapshot[timeframe]
            for timeframe in self.required_timeframes
        }
        return analyze_strategy(
            symbol,
            indicator_data,
            smc_data,
            entry_timeframe=self.entry_timeframe,
        )

    def capture_trade_context(
        self,
        *,
        signal: dict[str, Any],
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
    ) -> tuple[dict[str, Any], dict[str, Any], Any]:
        """Capture only the active entry-timeframe ATR and swings needed for deferred SL/TP."""
        entry_tf = self.entry_timeframe
        captured_signal = copy.deepcopy(signal)

        tf_ind = (
            indicator_snapshots.get(entry_tf)
            if isinstance(indicator_snapshots, dict)
            else None
        )
        captured_indicators = (
            {entry_tf: {"atr": tf_ind.get("atr")}}
            if isinstance(tf_ind, dict)
            else {}
        )

        tf_smc = (
            strategy_snapshot.get(entry_tf)
            if isinstance(strategy_snapshot, dict)
            else None
        )
        if isinstance(tf_smc, dict):
            converted_swings = tuple(
                _convert_swings_for_stop_loss(tf_smc.get("swings", []))
            )
            captured_strategy: Any = {entry_tf: {"swings": converted_swings}}
        else:
            captured_strategy = None

        return captured_signal, captured_indicators, captured_strategy

    def create_trade_parameters(
        self,
        *,
        signal: dict[str, Any],
        entry_price: float,
        indicator_snapshots: dict[str, Any],
        strategy_snapshot: Any,
        execution_config: BacktestExecutionConfig,
    ) -> dict[str, Any]:
        direction = signal.get("trade_signal") if isinstance(signal, dict) else None
        if direction not in ("BUY", "SELL"):
            return {
                "success": False,
                "message": "Signal has no executable BUY or SELL direction",
            }

        if not isinstance(strategy_snapshot, dict):
            return {
                "success": False,
                "message": "Missing SMC snapshot for trade parameter generation",
            }

        entry_tf = self.entry_timeframe
        tf_smc = strategy_snapshot.get(entry_tf)
        tf_indicators = (
            indicator_snapshots.get(entry_tf)
            if isinstance(indicator_snapshots, dict)
            else None
        )
        if not isinstance(tf_smc, dict) or not isinstance(tf_indicators, dict):
            return {
                "success": False,
                "message": f"Missing {entry_tf} SMC or indicator snapshot",
            }

        converted_swings = _convert_swings_for_stop_loss(
            tf_smc.get("swings", [])
        )
        sl_result = generate_swing_stop_loss(
            smc_analysis={"swings": converted_swings},
            direction=direction,
            entry_price=entry_price,
            atr=tf_indicators.get("atr"),
            tick_size=execution_config.point_size,
        )
        if not sl_result.get("success"):
            return {
                "success": False,
                "message": sl_result.get("message", "Unable to generate stop-loss"),
            }

        tp_result = calculate_stop_loss_take_profit(
            entry_price=entry_price,
            stop_loss=sl_result["stop_loss"],
            direction=direction,
            risk_reward_ratio=execution_config.risk_reward_ratio,
        )
        if not tp_result.get("success"):
            return {
                "success": False,
                "message": tp_result.get("message", "Unable to generate take-profit"),
            }

        return {
            "success": True,
            "direction": direction,
            "stop_loss": tp_result["stop_loss"],
            "take_profit": tp_result["take_profit"],
        }
