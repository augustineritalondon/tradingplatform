import math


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
        self.active_equal_level_indices = set()
        self._equal_level_buckets = {}
        self._indexed_equal_level_count = 0
        self._indexed_equal_levels_ref = self.equal_levels
        self.order_blocks = []
        self.active_order_block_indices = []
        self.fair_value_gaps = []
        self.active_fvg_indices = []
        self.current_structure = 'UNKNOWN'
        self.broken_highs = set()
        self.broken_lows = set()
        self.active_swing_indices = []
        self._synced_swing_count = 0
        self._swing_price_buckets = {}
        self._indexed_swing_count = 0
        self._indexed_swings_ref = self.swings
        self._latest_swing_high = None
        self._latest_swing_low = None
        self._latest_synced_swing_count = 0
        self._latest_swings_ref = self.swings
        self._swings_by_index = {}
        self._swings_by_index_count = 0
        self._swings_by_index_ref = self.swings
        self._cached_inducements = []
        self._inducement_event_count = 0
        self._detected_inducement_levels = set()

    def _sync_swing_price_index(self):
        """Incrementally index swings by (type, 0.5-price-bucket).

        Uses O(1) length and list-identity checks rather than rebuilding on
        every candle; callers must not mutate existing swing elements in-place
        without changing ``self.swings`` length or identity.
        """
        if (
            self._indexed_swings_ref is not self.swings
            or len(self.swings) < self._indexed_swing_count
        ):
            self._swing_price_buckets = {}
            self._indexed_swing_count = 0
            self._indexed_swings_ref = self.swings

        if len(self.swings) > self._indexed_swing_count:
            for pos in range(self._indexed_swing_count, len(self.swings)):
                swing = self.swings[pos]
                bucket = math.floor(float(swing["price"]) / 0.5)
                key = (swing["type"], bucket)
                self._swing_price_buckets.setdefault(key, []).append(pos)
            self._indexed_swing_count = len(self.swings)

    def _sync_equal_level_price_index(self):
        if (
            self._indexed_equal_levels_ref is not self.equal_levels
            or len(self.equal_levels) < self._indexed_equal_level_count
        ):
            self._equal_level_buckets = {}
            self.active_equal_level_indices = set()
            self._indexed_equal_level_count = 0
            self._indexed_equal_levels_ref = self.equal_levels

        if len(self.equal_levels) > self._indexed_equal_level_count:
            for level_index in range(
                self._indexed_equal_level_count, len(self.equal_levels)
            ):
                if level_index in self.swept_equal_levels:
                    continue
                level = self.equal_levels[level_index]
                bucket = math.floor(float(level["price"]) / 0.5)
                key = (level["type"], bucket)
                self._equal_level_buckets.setdefault(key, []).append(
                    level_index
                )
                self.active_equal_level_indices.add(level_index)
            self._indexed_equal_level_count = len(self.equal_levels)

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
        self._sync_swing_price_index()
        for new_swing in newly_confirmed:
            swing_type = new_swing["type"]
            new_price = new_swing["price"]
            center_bucket = math.floor(float(new_price) / 0.5)
            candidate_positions = []
            for bucket_offset in (-1, 0, 1):
                bucket_key = (swing_type, center_bucket + bucket_offset)
                if bucket_key in self._swing_price_buckets:
                    candidate_positions.extend(
                        self._swing_price_buckets[bucket_key]
                    )

            if len(candidate_positions) > 1:
                candidate_positions.sort()

            for pos in candidate_positions:
                previous_swing = self.swings[pos]
                if previous_swing is new_swing:
                    continue
                if previous_swing["type"] != swing_type:
                    continue
                if previous_swing["confirmation_index"] >= current_index:
                    continue
                if abs(previous_swing["price"] - new_price) > 0.5:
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
                    if swing_type == "HIGH"
                    else "EQUAL_LOW"
                )
                level_index = len(self.equal_levels)
                level = {
                    "type": level_type,
                    "price": (
                        previous_swing["price"] + new_price
                    ) / 2,
                    "swing_indices": list(pair),
                    "formation_index": current_index,
                }
                self.equal_levels.append(level)
                bucket = math.floor(float(level["price"]) / 0.5)
                self._equal_level_buckets.setdefault(
                    (level_type, bucket), []
                ).append(level_index)
                self.active_equal_level_indices.add(level_index)
                self._indexed_equal_level_count = len(self.equal_levels)

        # Detect sweeps only against pools formed on earlier candles.
        candle_high = float(candle["high"])
        candle_low = float(candle["low"])
        candle_close = float(candle["close"])

        self._sync_equal_level_price_index()
        swept_hits = []

        if candle_high > candle_close and self._equal_level_buckets:
            min_bucket = math.floor(candle_close / 0.5)
            max_bucket = math.floor(candle_high / 0.5)
            for bucket in range(min_bucket, max_bucket + 1):
                bucket_key = ("EQUAL_HIGH", bucket)
                level_indices = self._equal_level_buckets.get(bucket_key)
                if not level_indices:
                    continue
                remaining = []
                for level_index in level_indices:
                    if level_index in self.swept_equal_levels:
                        continue
                    level = self.equal_levels[level_index]
                    if current_index <= level["formation_index"]:
                        remaining.append(level_index)
                        continue
                    price = level["price"]
                    if candle_high > price and candle_close < price:
                        swept_hits.append((
                            level_index,
                            {
                                "type": "BEARISH",
                                "price": price,
                                "level_formation_index": level["formation_index"],
                                "sweep_index": current_index,
                                "timestamp": candle["timestamp"],
                            },
                        ))
                        self.swept_equal_levels.add(level_index)
                        self.active_equal_level_indices.discard(level_index)
                    else:
                        remaining.append(level_index)
                if remaining:
                    if len(remaining) != len(level_indices):
                        self._equal_level_buckets[bucket_key] = remaining
                else:
                    del self._equal_level_buckets[bucket_key]

        if candle_low < candle_close and self._equal_level_buckets:
            min_bucket = math.floor(candle_low / 0.5)
            max_bucket = math.floor(candle_close / 0.5)
            for bucket in range(min_bucket, max_bucket + 1):
                bucket_key = ("EQUAL_LOW", bucket)
                level_indices = self._equal_level_buckets.get(bucket_key)
                if not level_indices:
                    continue
                remaining = []
                for level_index in level_indices:
                    if level_index in self.swept_equal_levels:
                        continue
                    level = self.equal_levels[level_index]
                    if current_index <= level["formation_index"]:
                        remaining.append(level_index)
                        continue
                    price = level["price"]
                    if candle_low < price and candle_close > price:
                        swept_hits.append((
                            level_index,
                            {
                                "type": "BULLISH",
                                "price": price,
                                "level_formation_index": level["formation_index"],
                                "sweep_index": current_index,
                                "timestamp": candle["timestamp"],
                            },
                        ))
                        self.swept_equal_levels.add(level_index)
                        self.active_equal_level_indices.discard(level_index)
                    else:
                        remaining.append(level_index)
                if remaining:
                    if len(remaining) != len(level_indices):
                        self._equal_level_buckets[bucket_key] = remaining
                else:
                    del self._equal_level_buckets[bucket_key]

        if swept_hits:
            if len(swept_hits) > 1:
                swept_hits.sort(key=lambda item: item[0])
            for _, sweep_event in swept_hits:
                self.liquidity_sweeps.append(sweep_event)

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

    def _sync_latest_swings(self):
        if (
            self._latest_swings_ref is not self.swings
            or len(self.swings) < self._latest_synced_swing_count
        ):
            self._latest_swing_high = None
            self._latest_swing_low = None
            self._latest_synced_swing_count = 0
            self._latest_swings_ref = self.swings

        if len(self.swings) > self._latest_synced_swing_count:
            for swing in self.swings[self._latest_synced_swing_count:]:
                if swing["type"] == "HIGH":
                    if (
                        self._latest_swing_high is None
                        or swing["confirmation_index"]
                        > self._latest_swing_high["confirmation_index"]
                    ):
                        self._latest_swing_high = swing
                elif swing["type"] == "LOW":
                    if (
                        self._latest_swing_low is None
                        or swing["confirmation_index"]
                        > self._latest_swing_low["confirmation_index"]
                    ):
                        self._latest_swing_low = swing
            self._latest_synced_swing_count = len(self.swings)

    def get_premium_discount(self):
        self._sync_latest_swings()
        if self._latest_swing_high is None or self._latest_swing_low is None:
            return None

        high = self._latest_swing_high["price"]
        low = self._latest_swing_low["price"]
        if high > low:
            return {
                "swing_high": high,
                "swing_low": low,
                "equilibrium": (high + low) / 2,
            }
        return None

    def _sync_swings_by_index(self):
        if (
            self._swings_by_index_ref is not self.swings
            or len(self.swings) < self._swings_by_index_count
        ):
            self._swings_by_index = {}
            self._swings_by_index_count = 0
            self._swings_by_index_ref = self.swings

        if len(self.swings) > self._swings_by_index_count:
            for swing in self.swings[self._swings_by_index_count:]:
                self._swings_by_index.setdefault(swing["index"], []).append(
                    swing
                )
            self._swings_by_index_count = len(self.swings)

    def _update_inducements(self):
        if len(self.structure_events) < self._inducement_event_count:
            self._cached_inducements = []
            self._inducement_event_count = 0
            self._detected_inducement_levels = set()

        new_events = self.structure_events[self._inducement_event_count:]
        if not new_events:
            return

        self._sync_swings_by_index()

        for event in new_events:
            direction = event["direction"]
            break_index = event["break_index"]
            required_type = "LOW" if direction == "BULLISH" else "HIGH"

            min_swing_index = max(0, break_index - 20)
            for idx in range(break_index - 1, min_swing_index - 1, -1):
                swings_at_idx = self._swings_by_index.get(idx)
                if not swings_at_idx:
                    continue

                for swing in swings_at_idx:
                    if swing["type"] != required_type:
                        continue
                    if swing["confirmation_index"] >= break_index:
                        continue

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

    def snapshot(self, include_equal_levels: bool = True):
        premium_discount = self.get_premium_discount()
        self._update_inducements()

        payload = {
            "inducements": list(self._cached_inducements),
            "premium_discount": premium_discount,
            "swings": list(self.swings),
            "structure_events": list(self.structure_events),
            "current_structure": self.current_structure,
            "liquidity_sweeps": list(self.liquidity_sweeps),
            "order_blocks": list(self.order_blocks),
            "fair_value_gaps": list(self.fair_value_gaps),
        }
        if include_equal_levels:
            payload["equal_levels"] = list(self.equal_levels)
        return payload
