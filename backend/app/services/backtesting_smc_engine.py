class IncrementalSMC:
    def __init__(self, left_bars=2, right_bars=2):
        self.left_bars = left_bars
        self.right_bars = right_bars
        self.candles = []
        self.swings = []
        self.structure_events = []
        self.equal_levels = []
        self.equal_level_pairs = set()
        self.liquidity_sweeps = []
        self.swept_equal_levels = set()
        self.active_equal_level_indices = []
        self.order_blocks = []
        self.active_order_block_indices = []
        self.fair_value_gaps = []
        self.active_fvg_indices = []
        self.current_structure = 'UNKNOWN'
        self.broken_highs = set()
        self.broken_lows = set()
        self.active_swing_indices = []
        self._synced_swing_count = 0
        self._cached_inducements = []
        self._inducement_event_count = 0
        self._detected_inducement_levels = set()

    def _sync_active_swings(self):
        if len(self.swings) < self._synced_swing_count:
            self.active_swing_indices = []
            self._synced_swing_count = 0

        if len(self.swings) > self._synced_swing_count:
            for pos in range(self._synced_swing_count, len(self.swings)):
                swing = self.swings[pos]
                swing_index = swing["index"]
                if swing["type"] == "HIGH" and swing_index in self.broken_highs:
                    continue
                if swing["type"] == "LOW" and swing_index in self.broken_lows:
                    continue
                self.active_swing_indices.append(pos)
            self._synced_swing_count = len(self.swings)

    def update(self, candle):
        self.candles.append(candle)
        current_index = len(self.candles) - 1

        # Process FVGs independently of swing confirmation.
        candle_high = float(candle["high"])
        candle_low = float(candle["low"])

        if current_index >= 2:
            first = self.candles[current_index - 2]
            if float(candle["low"]) > float(first["high"]):
                self.fair_value_gaps.append({
                    "direction": "BULLISH",
                    "high": float(candle["low"]),
                    "low": float(first["high"]),
                    "formation_index": current_index,
                    "mitigated": False,
                    "filled": False,
                    "mitigation_index": None,
                    "fill_index": None,
                })
            elif float(candle["high"]) < float(first["low"]):
                self.fair_value_gaps.append({
                    "direction": "BEARISH",
                    "high": float(first["low"]),
                    "low": float(candle["high"]),
                    "formation_index": current_index,
                    "mitigated": False,
                    "filled": False,
                    "mitigation_index": None,
                    "fill_index": None,
                })

        if current_index >= 2 and len(self.fair_value_gaps) > (
            getattr(self, "_previous_fvg_count", 0)
        ):
            self.active_fvg_indices.append(len(self.fair_value_gaps) - 1)

        self._previous_fvg_count = len(self.fair_value_gaps)

        active_write = 0
        for gap_index in self.active_fvg_indices:
            gap = self.fair_value_gaps[gap_index]
            if current_index <= gap["formation_index"]:
                self.active_fvg_indices[active_write] = gap_index
                active_write += 1
                continue

            overlaps = (
                candle_low <= gap["high"]
                and candle_high >= gap["low"]
            )

            if overlaps and not gap["mitigated"]:
                gap["mitigated"] = True
                gap["mitigation_index"] = current_index

            if not gap["filled"]:
                fully_filled = (
                    candle_low <= gap["low"]
                    if gap["direction"] == "BULLISH"
                    else candle_high >= gap["high"]
                )
                if fully_filled:
                    gap["filled"] = True
                    gap["fill_index"] = current_index

            if not gap["filled"]:
                self.active_fvg_indices[active_write] = gap_index
                active_write += 1

        del self.active_fvg_indices[active_write:]

        pivot_index = current_index - self.right_bars

        if pivot_index < self.left_bars:
            return

        start = pivot_index - self.left_bars
        end = pivot_index + self.right_bars
        window = self.candles[start:end + 1]
        pivot = self.candles[pivot_index]
        neighbours = [
            item for index, item in enumerate(window)
            if index != self.left_bars
        ]

        self._sync_active_swings()
        newly_confirmed = []

        if all(pivot["high"] > item["high"] for item in neighbours):
            swing_high = {
                "type": "HIGH",
                "index": pivot_index,
                "timestamp": pivot["timestamp"],
                "price": pivot["high"],
                "confirmation_index": current_index,
            }
            self.swings.append(swing_high)
            self.active_swing_indices.append(len(self.swings) - 1)
            self._synced_swing_count = len(self.swings)
            newly_confirmed.append(swing_high)

        if all(pivot["low"] < item["low"] for item in neighbours):
            swing_low = {
                "type": "LOW",
                "index": pivot_index,
                "timestamp": pivot["timestamp"],
                "price": pivot["low"],
                "confirmation_index": current_index,
            }
            self.swings.append(swing_low)
            self.active_swing_indices.append(len(self.swings) - 1)
            self._synced_swing_count = len(self.swings)
            newly_confirmed.append(swing_low)

        # Equal levels become available only when the newer swing is confirmed.
        for new_swing in newly_confirmed:
            for previous_swing in self.swings:
                if previous_swing is new_swing:
                    continue
                if previous_swing["type"] != new_swing["type"]:
                    continue
                if previous_swing["confirmation_index"] >= current_index:
                    continue
                if abs(previous_swing["price"] - new_swing["price"]) > 0.5:
                    continue

                pair = tuple(sorted((
                    previous_swing["index"],
                    new_swing["index"],
                )))
                if pair in self.equal_level_pairs:
                    continue

                self.equal_level_pairs.add(pair)
                level_type = (
                    "EQUAL_HIGH"
                    if new_swing["type"] == "HIGH"
                    else "EQUAL_LOW"
                )
                self.equal_levels.append({
                    "type": level_type,
                    "price": (
                        previous_swing["price"] + new_swing["price"]
                    ) / 2,
                    "swing_indices": list(pair),
                    "formation_index": current_index,
                })
                self.active_equal_level_indices.append(
                    len(self.equal_levels) - 1
                )

        # Detect sweeps only against pools formed on earlier candles.
        candle_high = float(candle["high"])
        candle_low = float(candle["low"])
        candle_close = float(candle["close"])

        write_index = 0

        for level_index in self.active_equal_level_indices:
            level = self.equal_levels[level_index]

            if current_index <= level["formation_index"]:
                self.active_equal_level_indices[write_index] = level_index
                write_index += 1
                continue

            price = level["price"]
            sweep_type = None

            if level["type"] == "EQUAL_HIGH":
                if candle_high > price and candle_close < price:
                    sweep_type = "BEARISH"
            elif level["type"] == "EQUAL_LOW":
                if candle_low < price and candle_close > price:
                    sweep_type = "BULLISH"

            if sweep_type:
                self.liquidity_sweeps.append({
                    "type": sweep_type,
                    "price": price,
                    "level_formation_index": level["formation_index"],
                    "sweep_index": current_index,
                    "timestamp": candle["timestamp"],
                })
                self.swept_equal_levels.add(level_index)
            else:
                self.active_equal_level_indices[write_index] = level_index
                write_index += 1

        del self.active_equal_level_indices[write_index:]

        # Track order-block mitigation only after BOS formation.
        active_ob_write = 0
        for ob_index in self.active_order_block_indices:
            block = self.order_blocks[ob_index]
            if current_index <= block["formation_index"]:
                self.active_order_block_indices[active_ob_write] = ob_index
                active_ob_write += 1
                continue
            if block["invalidated"] or block["fully_mitigated"]:
                continue

            if block["direction"] == "BULLISH":
                invalidated = candle_close < block["low"]
                penetration = block["high"] - candle_low
            else:
                invalidated = candle_close > block["high"]
                penetration = candle_high - block["low"]

            if invalidated:
                block["invalidated"] = True
                block["invalidation_index"] = current_index
                continue

            overlaps = (
                candle_low <= block["high"]
                and candle_high >= block["low"]
            )
            if overlaps:
                if not block["mitigated"]:
                    block["mitigated"] = True
                    block["mitigation_index"] = current_index

                zone_size = block["high"] - block["low"]
                if zone_size > 0:
                    fill = min(100.0, max(0.0, penetration / zone_size * 100))
                    block["fill_percentage"] = round(
                        max(block["fill_percentage"], fill), 2
                    )

                    if block["fill_percentage"] >= 100.0:
                        block["fully_mitigated"] = True

            if not block["invalidated"] and not block["fully_mitigated"]:
                self.active_order_block_indices[active_ob_write] = ob_index
                active_ob_write += 1

        del self.active_order_block_indices[active_ob_write:]

        # Only swings confirmed before this candle can be broken.
        close_price = float(candle["close"])
        self._sync_active_swings()

        crossed_highs = []
        crossed_lows = []
        retained_swing_indices = []

        for swing_position in self.active_swing_indices:
            swing = self.swings[swing_position]
            swing_index = swing["index"]
            confirmation_index = swing.get("confirmation_index", swing_index)

            if current_index <= confirmation_index:
                retained_swing_indices.append(swing_position)
                continue

            if (
                swing["type"] == "HIGH"
                and swing_index not in self.broken_highs
                and close_price > swing["price"]
            ):
                crossed_highs.append((swing_index, swing))
                continue

            if (
                swing["type"] == "LOW"
                and swing_index not in self.broken_lows
                and close_price < swing["price"]
            ):
                crossed_lows.append((swing_index, swing))
                continue

            if swing_index not in (
                self.broken_highs if swing["type"] == "HIGH" else self.broken_lows
            ):
                retained_swing_indices.append(swing_position)

        self.active_swing_indices = retained_swing_indices

        if crossed_highs:
            latest_high_index, latest_high_swing = max(
                crossed_highs, key=lambda item: item[0]
            )
            for swing_index, _ in crossed_highs:
                self.broken_highs.add(swing_index)

            previous = self.current_structure
            new_structure = "BULLISH"
            event_type = (
                "BOS" if previous in ("UNKNOWN", "BULLISH")
                else "CHoCH"
            )

            self.structure_events.append({
                "type": event_type,
                "direction": "BULLISH",
                "previous_structure": previous,
                "new_structure": new_structure,
                "broken_level": latest_high_swing["price"],
                "swing_index": latest_high_index,
                "confirmation_index": latest_high_swing.get(
                    "confirmation_index", latest_high_index
                ),
                "break_index": current_index,
                "timestamp": candle["timestamp"],
            })
            self.current_structure = new_structure

            for source_index in range(current_index - 1, max(-1, current_index - 11), -1):
                source = self.candles[source_index]
                if float(source["close"]) < float(source["open"]):
                    self.order_blocks.append({
                        "direction": "BULLISH",
                        "high": float(source["open"]),
                        "low": float(source["low"]),
                        "candle_index": source_index,
                        "formation_index": current_index,
                        "timestamp": source["timestamp"],
                        "mitigated": False,
                        "fully_mitigated": False,
                        "fill_percentage": 0.0,
                        "invalidated": False,
                        "mitigation_index": None,
                        "invalidation_index": None,
                    })
                    self.active_order_block_indices.append(len(self.order_blocks) - 1)
                    break

        if crossed_lows:
            latest_low_index, latest_low_swing = max(
                crossed_lows, key=lambda item: item[0]
            )
            for swing_index, _ in crossed_lows:
                self.broken_lows.add(swing_index)

            previous = self.current_structure
            new_structure = "BEARISH"
            event_type = (
                "BOS" if previous in ("UNKNOWN", "BEARISH")
                else "CHoCH"
            )

            self.structure_events.append({
                "type": event_type,
                "direction": "BEARISH",
                "previous_structure": previous,
                "new_structure": new_structure,
                "broken_level": latest_low_swing["price"],
                "swing_index": latest_low_index,
                "confirmation_index": latest_low_swing.get(
                    "confirmation_index", latest_low_index
                ),
                "break_index": current_index,
                "timestamp": candle["timestamp"],
            })
            self.current_structure = new_structure

            for source_index in range(current_index - 1, max(-1, current_index - 11), -1):
                source = self.candles[source_index]
                if float(source["close"]) > float(source["open"]):
                    self.order_blocks.append({
                        "direction": "BEARISH",
                        "high": float(source["high"]),
                        "low": float(source["open"]),
                        "candle_index": source_index,
                        "formation_index": current_index,
                        "timestamp": source["timestamp"],
                        "mitigated": False,
                        "fully_mitigated": False,
                        "fill_percentage": 0.0,
                        "invalidated": False,
                        "mitigation_index": None,
                        "invalidation_index": None,
                    })
                    self.active_order_block_indices.append(len(self.order_blocks) - 1)
                    break

    def snapshot(self):
        confirmed_highs = [
            swing for swing in self.swings if swing["type"] == "HIGH"
        ]
        confirmed_lows = [
            swing for swing in self.swings if swing["type"] == "LOW"
        ]

        premium_discount = None
        if confirmed_highs and confirmed_lows:
            swing_high = max(
                confirmed_highs, key=lambda item: item["confirmation_index"]
            )
            swing_low = max(
                confirmed_lows, key=lambda item: item["confirmation_index"]
            )
            high = swing_high["price"]
            low = swing_low["price"]

            if high > low:
                premium_discount = {
                    "swing_high": high,
                    "swing_low": low,
                    "equilibrium": (high + low) / 2,
                }

        if len(self.structure_events) < self._inducement_event_count:
            self._cached_inducements = []
            self._inducement_event_count = 0
            self._detected_inducement_levels = set()

        for event in self.structure_events[self._inducement_event_count:]:
            direction = event["direction"]
            break_index = event["break_index"]

            required_type = "LOW" if direction == "BULLISH" else "HIGH"

            candidates = sorted(
                [
                    swing for swing in self.swings
                    if swing["type"] == required_type
                    and swing["index"] < break_index
                    and swing["confirmation_index"] < break_index
                    and swing["index"] >= break_index - 20
                ],
                key=lambda item: item["index"],
                reverse=True,
            )

            for swing in candidates:
                key = (direction, swing["index"])
                if key in self._detected_inducement_levels:
                    continue

                level = float(swing["price"])

                for i in range(swing["confirmation_index"] + 1, break_index):
                    candle = self.candles[i]
                    high = float(candle["high"])
                    low = float(candle["low"])
                    close = float(candle["close"])

                    swept = (
                        low < level and close > level
                        if direction == "BULLISH"
                        else high > level and close < level
                    )

                    if swept:
                        self._cached_inducements.append({
                            "type": "INDUCEMENT",
                            "direction": direction,
                            "liquidity_level": level,
                            "swing_index": swing["index"],
                            "sweep_index": i,
                            "break_index": break_index,
                            "timestamp": candle["timestamp"],
                        })
                        self._detected_inducement_levels.add(key)
                        break

        self._inducement_event_count = len(self.structure_events)

        return {
            "inducements": list(self._cached_inducements),
            "premium_discount": premium_discount,
            "swings": list(self.swings),
            "structure_events": list(self.structure_events),
            "current_structure": self.current_structure,
            "equal_levels": list(self.equal_levels),
            "liquidity_sweeps": list(self.liquidity_sweeps),
            "order_blocks": list(self.order_blocks),
            "fair_value_gaps": list(self.fair_value_gaps),
        }
