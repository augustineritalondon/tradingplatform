from typing import Any


def _adapt_structure_event(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": event["type"],
        "direction": event["direction"],
        "break_index": event["break_index"],
        "swing_index": event["swing_index"],
        "timestamp": event["timestamp"],
    }


def _adapt_sweep(sweep: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "LIQUIDITY_SWEEP",
        "direction": sweep["type"],
        "price": sweep["price"],
        "sweep_index": sweep["sweep_index"],
        "timestamp": sweep["timestamp"],
    }


def _adapt_order_block(block: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "ORDER_BLOCK",
        "direction": block["direction"],
        "candle_index": block["candle_index"],
        "bos_index": block["formation_index"],
        "zone_high": block["high"],
        "zone_low": block["low"],
        "invalidated": block["invalidated"],
        "fully_mitigated": block["fully_mitigated"],
        "mitigated": block["mitigated"],
        "mitigation_index": block["mitigation_index"],
        "invalidation_index": block["invalidation_index"],
        "fill_percentage": block["fill_percentage"],
        "timestamp": block["timestamp"],
    }


def _adapt_fvg(fvg: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "FAIR_VALUE_GAP",
        "direction": fvg["direction"],
        "zone_high": fvg["high"],
        "zone_low": fvg["low"],
        "formation_index": fvg["formation_index"],
        "mitigated": fvg["mitigated"],
        "filled": fvg.get("filled", False),
        "mitigation_index": fvg["mitigation_index"],
    }


def _adapt_swing(swing: dict[str, Any]) -> dict[str, Any]:
    return {
        "index": swing["index"],
        "timestamp": swing.get("timestamp"),
        "swing_high": (
            float(swing["price"]) if swing["type"] == "HIGH" else None
        ),
        "swing_low": (
            float(swing["price"]) if swing["type"] == "LOW" else None
        ),
    }


def _compute_premium_discount(
    premium_discount_data: dict[str, Any] | None,
    current_candle: dict[str, Any] | None,
) -> dict[str, Any]:
    current_zone = "UNKNOWN"
    if premium_discount_data and current_candle:
        equilibrium = premium_discount_data.get("equilibrium")
        current_price = current_candle.get("close")
        if equilibrium is not None and current_price is not None:
            if current_price > equilibrium:
                current_zone = "PREMIUM"
            elif current_price < equilibrium:
                current_zone = "DISCOUNT"
            else:
                current_zone = "EQUILIBRIUM"
    return {
        **(premium_discount_data or {}),
        "current_zone": current_zone,
    }


def adapt_smc_snapshot(
    snapshot: dict[str, Any],
    candles: list[dict[str, Any]],
) -> dict[str, Any]:
    """Translate incremental SMC output into the existing strategy schema."""

    current_candle = candles[-1] if candles else None

    return {
        "success": True,
        "candles_analyzed": len(candles),
        "latest_candle": current_candle,
        "swings": [
            _adapt_swing(swing) for swing in snapshot.get("swings", [])
        ],
        "market_structure": {
            "current_structure": snapshot.get("current_structure", "UNKNOWN"),
            "events": [
                _adapt_structure_event(event)
                for event in snapshot.get("structure_events", [])
            ],
        },
        "liquidity": {
            "sweeps": [
                _adapt_sweep(sweep)
                for sweep in snapshot.get("liquidity_sweeps", [])
            ],
            "inducements": [
                dict(event) for event in snapshot.get("inducements", [])
            ],
        },
        "order_blocks": [
            _adapt_order_block(block)
            for block in snapshot.get("order_blocks", [])
        ],
        "fair_value_gaps": [
            _adapt_fvg(fvg) for fvg in snapshot.get("fair_value_gaps", [])
        ],
        "premium_discount": _compute_premium_discount(
            snapshot.get("premium_discount"),
            current_candle,
        ),
    }


class IncrementalSMCAdapter:
    """Incrementally adapts an IncrementalSMC engine into strategy schema."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine
        self._swings: list[dict[str, Any]] = []
        self._swings_ref = engine.swings
        self._swings_count = 0

        self._events: list[dict[str, Any]] = []
        self._events_ref = engine.structure_events
        self._events_count = 0

        self._sweeps: list[dict[str, Any]] = []
        self._sweeps_ref = engine.liquidity_sweeps
        self._sweeps_count = 0

        self._inducements: list[dict[str, Any]] = []
        self._inducements_ref = engine._cached_inducements
        self._inducements_count = 0

        self._order_blocks: list[dict[str, Any]] = []
        self._order_blocks_ref = engine.order_blocks
        self._order_blocks_count = 0
        self._active_ob_positions: list[int] = []

        self._fvgs: list[dict[str, Any]] = []
        self._fvgs_ref = engine.fair_value_gaps
        self._fvgs_count = 0
        self._active_fvg_positions: list[int] = []

    @staticmethod
    def _sync_append_only(
        source: list[dict[str, Any]],
        source_ref: list[dict[str, Any]],
        synced_count: int,
        target: list[dict[str, Any]],
        adapt_fn: Any,
    ) -> tuple[list[dict[str, Any]], int]:
        if source_ref is not source or len(source) < synced_count:
            target.clear()
            synced_count = 0
            source_ref = source

        if len(source) > synced_count:
            for item in source[synced_count:]:
                target.append(adapt_fn(item))
            synced_count = len(source)
        return source_ref, synced_count

    def _sync_order_blocks(self) -> None:
        source = self._engine.order_blocks
        if (
            self._order_blocks_ref is not source
            or len(source) < self._order_blocks_count
        ):
            self._order_blocks.clear()
            self._active_ob_positions.clear()
            self._order_blocks_count = 0
            self._order_blocks_ref = source

        # Update mutable state only for still-active order blocks.
        still_active: list[int] = []
        for idx in self._active_ob_positions:
            src = source[idx]
            dst = self._order_blocks[idx]
            dst["invalidated"] = src["invalidated"]
            dst["fully_mitigated"] = src["fully_mitigated"]
            dst["mitigated"] = src["mitigated"]
            dst["mitigation_index"] = src["mitigation_index"]
            dst["invalidation_index"] = src["invalidation_index"]
            dst["fill_percentage"] = src["fill_percentage"]
            if not src["fully_mitigated"] and not src["invalidated"]:
                still_active.append(idx)
        self._active_ob_positions = still_active

        if len(source) > self._order_blocks_count:
            for idx in range(self._order_blocks_count, len(source)):
                src = source[idx]
                self._order_blocks.append(_adapt_order_block(src))
                if not src["fully_mitigated"] and not src["invalidated"]:
                    self._active_ob_positions.append(idx)
            self._order_blocks_count = len(source)

    def _sync_fvgs(self) -> None:
        source = self._engine.fair_value_gaps
        if self._fvgs_ref is not source or len(source) < self._fvgs_count:
            self._fvgs.clear()
            self._active_fvg_positions.clear()
            self._fvgs_count = 0
            self._fvgs_ref = source

        still_active: list[int] = []
        for idx in self._active_fvg_positions:
            src = source[idx]
            dst = self._fvgs[idx]
            dst["mitigated"] = src["mitigated"]
            dst["filled"] = src.get("filled", False)
            dst["mitigation_index"] = src["mitigation_index"]
            if not dst["filled"]:
                still_active.append(idx)
        self._active_fvg_positions = still_active

        if len(source) > self._fvgs_count:
            for idx in range(self._fvgs_count, len(source)):
                src = source[idx]
                adapted = _adapt_fvg(src)
                self._fvgs.append(adapted)
                if not adapted["filled"]:
                    self._active_fvg_positions.append(idx)
            self._fvgs_count = len(source)

    def build_snapshot(self, candles: list[dict[str, Any]]) -> dict[str, Any]:
        engine = self._engine
        engine._update_inducements()

        self._swings_ref, self._swings_count = self._sync_append_only(
            engine.swings,
            self._swings_ref,
            self._swings_count,
            self._swings,
            _adapt_swing,
        )
        self._events_ref, self._events_count = self._sync_append_only(
            engine.structure_events,
            self._events_ref,
            self._events_count,
            self._events,
            _adapt_structure_event,
        )
        self._sweeps_ref, self._sweeps_count = self._sync_append_only(
            engine.liquidity_sweeps,
            self._sweeps_ref,
            self._sweeps_count,
            self._sweeps,
            _adapt_sweep,
        )
        self._inducements_ref, self._inducements_count = self._sync_append_only(
            engine._cached_inducements,
            self._inducements_ref,
            self._inducements_count,
            self._inducements,
            dict,
        )
        self._sync_order_blocks()
        self._sync_fvgs()

        current_candle = candles[-1] if candles else None
        premium_discount = _compute_premium_discount(
            engine.get_premium_discount(),
            current_candle,
        )

        return {
            "success": True,
            "candles_analyzed": len(candles),
            "latest_candle": current_candle,
            "swings": list(self._swings),
            "market_structure": {
                "current_structure": engine.current_structure,
                "events": list(self._events),
            },
            "liquidity": {
                "sweeps": list(self._sweeps),
                "inducements": list(self._inducements),
            },
            "order_blocks": list(self._order_blocks),
            "fair_value_gaps": list(self._fvgs),
            "premium_discount": premium_discount,
        }
