from datetime import datetime, timedelta

import pytest

from app.services.backtesting_ema_flow_rules import EMAFlowEntryRules

START = datetime(2025, 1, 1)


def candle(index, low=10.0, high=20.0):
    return {
        "timestamp": START + timedelta(minutes=5 * index),
        "open": (low + high) / 2,
        "high": high,
        "low": low,
        "close": (low + high) / 2,
        "spread": 10,
    }


def test_fresh_bullish_cross_with_bullish_h4_enters_buy():
    rules = EMAFlowEntryRules()
    rules.on_closed_candle(
        candle=candle(0), ema9=9, ema20=10, market_direction="BULLISH", is_consolidating=False
    )
    result = rules.on_closed_candle(
        candle=candle(1), ema9=11, ema20=10, market_direction="BULLISH", is_consolidating=False
    )
    signal = result["entry_signal"]
    assert signal["direction"] == "BUY"
    assert signal["exit_mode"] == "OPPOSITE_CROSSOVER"
    assert signal["signal_timestamp"] == START + timedelta(minutes=10)


def test_misaligned_cross_is_not_reused_after_h4_alignment():
    rules = EMAFlowEntryRules()
    rules.on_closed_candle(
        candle=candle(0), ema9=9, ema20=10, market_direction="UNKNOWN", is_consolidating=True
    )
    result = rules.on_closed_candle(
        candle=candle(1), ema9=11, ema20=10, market_direction="UNKNOWN", is_consolidating=True
    )
    assert result["bullish_cross"]
    assert result["entry_signal"] is None

    result = rules.on_closed_candle(
        candle=candle(2), ema9=12, ema20=10, market_direction="BULLISH", is_consolidating=False
    )
    assert result["entry_signal"] is None


def test_fresh_bearish_cross_with_bearish_h4_enters_sell():
    rules = EMAFlowEntryRules("M15")
    rules.on_closed_candle(
        candle=candle(0), ema9=11, ema20=10, market_direction="BEARISH", is_consolidating=False
    )
    result = rules.on_closed_candle(
        candle=candle(1), ema9=9, ema20=10, market_direction="BEARISH", is_consolidating=False
    )
    assert result["entry_signal"]["direction"] == "SELL"
    assert result["entry_signal"]["signal_timestamp"] == START + timedelta(minutes=20)


def test_consolidation_blocks_entry():
    rules = EMAFlowEntryRules()
    rules.on_closed_candle(
        candle=candle(0), ema9=9, ema20=10, market_direction="UNKNOWN", is_consolidating=True
    )
    result = rules.on_closed_candle(
        candle=candle(1), ema9=11, ema20=10, market_direction="UNKNOWN", is_consolidating=True
    )
    assert result["entry_signal"] is None


def test_swing_low_requires_two_closed_right_hand_candles():
    rules = EMAFlowEntryRules()
    lows = [8, 7, 3, 6, 7]

    for i, low in enumerate(lows[:4]):
        result = rules.on_closed_candle(
            candle=candle(i, low, low + 10),
            ema9=None, ema20=None, market_direction="UNKNOWN", is_consolidating=True,
        )
        assert result["confirmed_swing_low"] is None

    result = rules.on_closed_candle(
        candle=candle(4, lows[4], lows[4] + 10),
        ema9=None, ema20=None, market_direction="UNKNOWN", is_consolidating=True,
    )
    swing = result["confirmed_swing_low"]
    assert swing["price"] == 3
    assert swing["swing_timestamp"] == START + timedelta(minutes=10)
    assert swing["confirmation_timestamp"] == START + timedelta(minutes=25)


def test_buy_uses_latest_confirmed_swing_low():
    rules = EMAFlowEntryRules()
    for i, low in enumerate([8, 7, 3, 6, 7]):
        rules.on_closed_candle(
            candle=candle(i, low, low + 10),
            ema9=9, ema20=10, market_direction="BULLISH", is_consolidating=False,
        )

    result = rules.on_closed_candle(
        candle=candle(5, 8, 18),
        ema9=11, ema20=10, market_direction="BULLISH", is_consolidating=False,
    )
    signal = result["entry_signal"]
    assert signal["exit_mode"] == "SWING"
    assert signal["swing_reference"]["price"] == 3


def test_no_swing_buy_exits_on_opposite_cross():
    rules = EMAFlowEntryRules()
    rules.on_closed_candle(
        candle=candle(0), ema9=11, ema20=10, market_direction="BULLISH", is_consolidating=False
    )
    result = rules.on_closed_candle(
        candle=candle(1), ema9=9, ema20=10, market_direction="BULLISH", is_consolidating=False,
        open_trade={"direction": "BUY", "exit_mode": "OPPOSITE_CROSSOVER"},
    )
    assert result["exit_signal"] == "OPPOSITE_EMA_CROSSOVER"


def test_swing_trade_exits_on_opposite_cross():
    rules = EMAFlowEntryRules()
    rules.on_closed_candle(
        candle=candle(0), ema9=11, ema20=10, market_direction="BULLISH", is_consolidating=False
    )
    result = rules.on_closed_candle(
        candle=candle(1), ema9=9, ema20=10, market_direction="BULLISH", is_consolidating=False,
        open_trade={"direction": "BUY", "exit_mode": "SWING"},
    )
    assert result["exit_signal"] == "OPPOSITE_EMA_CROSSOVER"


def test_open_trade_prevents_another_entry():
    rules = EMAFlowEntryRules()
    rules.on_closed_candle(
        candle=candle(0), ema9=9, ema20=10, market_direction="BULLISH", is_consolidating=False
    )
    result = rules.on_closed_candle(
        candle=candle(1), ema9=11, ema20=10, market_direction="BULLISH", is_consolidating=False,
        open_trade={"direction": "BUY", "exit_mode": "OPPOSITE_CROSSOVER"},
    )
    assert result["entry_signal"] is None


def test_duplicate_candle_is_rejected():
    rules = EMAFlowEntryRules()
    rules.on_closed_candle(
        candle=candle(0), ema9=9, ema20=10, market_direction="UNKNOWN", is_consolidating=True
    )
    with pytest.raises(ValueError, match="chronological"):
        rules.on_closed_candle(
            candle=candle(0), ema9=9, ema20=10, market_direction="UNKNOWN", is_consolidating=True
        )


def test_invalid_exit_mode_is_rejected():
    rules = EMAFlowEntryRules()
    with pytest.raises(ValueError, match="exit_mode"):
        rules.on_closed_candle(
            candle=candle(0), ema9=9, ema20=10, market_direction="UNKNOWN", is_consolidating=True,
            open_trade={"direction": "BUY", "exit_mode": "DYNAMIC"},
        )
