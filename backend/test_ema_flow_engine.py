from app.services.ema_flow_engine import analyze_h4_flow


def make_candles(closes):
    return [
        {
            "timestamp": f"2026-01-{(index % 28) + 1:02d}T00:00:00",
            "open": close,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "tick_volume": 100,
            "spread": 1,
        }
        for index, close in enumerate(closes)
    ]


def test_classifies_bullish_h4_flow():
    candles = make_candles([100 + index for index in range(100)])

    result = analyze_h4_flow(candles)

    assert result["flow_state"] == "BULLISH_FLOW"
    assert result["ema20"] > result["ema50"]
    assert result["ema20_rising"] is True
    assert result["ema50_rising"] is True


def test_classifies_bearish_h4_flow():
    candles = make_candles([200 - index for index in range(100)])

    result = analyze_h4_flow(candles)

    assert result["flow_state"] == "BEARISH_FLOW"
    assert result["ema20"] < result["ema50"]
    assert result["ema20_falling"] is True
    assert result["ema50_falling"] is True


def test_returns_no_flow_when_ema_separation_is_compressed():
    candles = make_candles([100 + (index * 0.001) for index in range(100)])

    result = analyze_h4_flow(candles)

    assert result["flow_state"] == "NO_FLOW"
    assert result["reason"] == "EMA_SEPARATION_COMPRESSED"


def test_returns_no_flow_with_insufficient_h4_history():
    candles = make_candles([100 + index for index in range(51)])

    result = analyze_h4_flow(candles)

    assert result["flow_state"] == "NO_FLOW"
    assert result["reason"] == "INSUFFICIENT_DATA"


def test_uses_only_the_closed_candles_supplied_by_caller():
    closed_candles = make_candles([100 + index for index in range(100)])
    forming_candle = make_candles([100 + index for index in range(101)])[-1]

    result = analyze_h4_flow(closed_candles)

    assert result["flow_state"] == "BULLISH_FLOW"
    assert result["candles_used"] == 100
    assert result["last_closed_candle_timestamp"] == closed_candles[-1]["timestamp"]
    assert result["last_closed_candle_timestamp"] != forming_candle["timestamp"]


def test_rejects_invalid_separation_threshold():
    candles = make_candles([100 + index for index in range(100)])

    try:
        analyze_h4_flow(candles, min_separation_atr=0)
    except ValueError as exc:
        assert "positive finite number" in str(exc)
    else:
        raise AssertionError("Expected invalid threshold to be rejected")
