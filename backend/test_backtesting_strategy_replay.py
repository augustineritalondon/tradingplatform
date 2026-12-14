from datetime import datetime, timedelta

import app.services.backtesting_replay as replay_module
from app.services.backtesting_replay import BacktestingReplay


def candle(timestamp, price):
    return {
        "timestamp": timestamp,
        "open": price,
        "high": price + 2,
        "low": price - 2,
        "close": price + 1,
    }


def market_data(start):
    return {
        "M1": [
            candle(start, 100),
            candle(start + timedelta(hours=4) - timedelta(minutes=1), 101),
        ],
        "M5": [candle(start, 100)],
        "M15": [candle(start, 100)],
        "H1": [candle(start, 100)],
        "H4": [candle(start, 100)],
    }


def test_strategy_waits_until_all_timeframes_are_available(monkeypatch):
    calls = []

    def fake_strategy(symbol, indicators, smc):
        calls.append((symbol, indicators, smc))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(replay_module, "analyze_strategy", fake_strategy)

    start = datetime(2026, 12, 1, 0, 0)
    replay = BacktestingReplay(market_data(start))

    result = replay.advance(start + timedelta(hours=1))

    assert result["strategy"] is None
    assert calls == []

    result = replay.advance(start + timedelta(hours=4))

    assert result["strategy"] == {"signal": "NO_TRADE"}
    assert len(calls) == 1


def test_strategy_receives_correct_symbol_and_timeframe_data(monkeypatch):
    captured = {}

    def fake_strategy(symbol, indicators, smc):
        captured["symbol"] = symbol
        captured["indicators"] = indicators
        captured["smc"] = smc
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(replay_module, "analyze_strategy", fake_strategy)

    start = datetime(2026, 12, 1, 0, 0)
    replay = BacktestingReplay(
        market_data(start),
        symbol="Volatility 25 Index",
    )

    replay.advance(start + timedelta(hours=4))

    assert captured["symbol"] == "Volatility 25 Index"
    assert set(captured["indicators"]) == {"M1", "M5", "M15", "H1", "H4"}
    assert set(captured["smc"]) == {"M1", "M5", "M15", "H1", "H4"}
    assert captured["indicators"]["M1"] is not None
    assert captured["smc"]["M1"] is not None


def test_strategy_not_evaluated_twice_for_duplicate_decision_time(monkeypatch):
    calls = []

    def fake_strategy(symbol, indicators, smc):
        calls.append((symbol, indicators, smc))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(replay_module, "analyze_strategy", fake_strategy)

    start = datetime(2026, 12, 1, 0, 0)
    replay = BacktestingReplay(market_data(start))

    first = replay.advance(start + timedelta(hours=4))
    second = replay.advance(start + timedelta(hours=4))

    assert first["strategy"] == {"signal": "NO_TRADE"}
    assert second["strategy"] is None
    assert len(calls) == 1


def test_strategy_handles_unwarmed_indicators_without_false_signal():
    start = datetime(2026, 12, 1, 0, 0)
    replay = BacktestingReplay(market_data(start))

    result = replay.advance(start + timedelta(hours=4))

    assert result["strategy"] is not None
    assert result["strategy"]["success"] is False


def test_new_h1_without_new_m1_does_not_evaluate_strategy(monkeypatch):
    calls = []

    def fake_strategy(symbol, indicators, smc):
        calls.append((symbol, indicators, smc))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(replay_module, "analyze_strategy", fake_strategy)

    start = datetime(2026, 12, 1, 0, 0)
    data = {
        "M1": [candle(start, 100)],
        "M5": [candle(start, 100)],
        "M15": [candle(start, 100)],
        "H1": [candle(start, 100), candle(start + timedelta(hours=4), 105)],
        "H4": [candle(start, 100)],
    }
    replay = BacktestingReplay(data)

    # First advance closes M1, M5, M15, H1(0), H4(0) -> H4 + M1 both close, 1 call.
    replay.advance(start + timedelta(hours=4))
    assert len(calls) == 1

    # Advance to 5h: H1(4h) closes, but no new M1 candle closes -> no strategy call.
    result = replay.advance(start + timedelta(hours=5))
    assert result["strategy"] is None
    assert len(calls) == 1
    assert len(replay.smc.candles["H1"]) == 2
    assert len(replay.indicators.candles["H1"]) == 2


def test_new_m5_without_new_m1_does_not_evaluate_strategy(monkeypatch):
    calls = []

    def fake_strategy(symbol, indicators, smc):
        calls.append((symbol, indicators, smc))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(replay_module, "analyze_strategy", fake_strategy)

    start = datetime(2026, 12, 1, 0, 0)
    data = {
        "M1": [candle(start, 100)],
        "M5": [candle(start, 100), candle(start + timedelta(hours=4), 102)],
        "M15": [candle(start, 100)],
        "H1": [candle(start, 100)],
        "H4": [candle(start, 100)],
    }
    replay = BacktestingReplay(data)

    replay.advance(start + timedelta(hours=4))
    assert len(calls) == 1

    # Advance to 4h05m: M5(4h00) closes, but no new M1 candle closes -> no strategy call.
    result = replay.advance(start + timedelta(hours=4, minutes=5))
    assert result["strategy"] is None
    assert len(calls) == 1
    assert len(replay.smc.candles["M5"]) == 2
    assert len(replay.indicators.candles["M5"]) == 2


def test_new_m1_with_updated_htf_evaluates_strategy_once(monkeypatch):
    captured = []

    def fake_strategy(symbol, indicators, smc):
        captured.append((symbol, indicators, smc))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(replay_module, "analyze_strategy", fake_strategy)

    start = datetime(2026, 12, 1, 0, 0)
    data = {
        "M1": [
            candle(start, 100),
            candle(start + timedelta(hours=4, minutes=4), 110),
        ],
        "M5": [candle(start, 100), candle(start + timedelta(hours=4), 108)],
        "M15": [candle(start, 100)],
        "H1": [candle(start, 100)],
        "H4": [candle(start, 100)],
    }
    replay = BacktestingReplay(data)

    # At 4h05m: both M5(4h00) and M1(4h04) close -> 1 evaluation using latest M5.
    result = replay.advance(start + timedelta(hours=4, minutes=5))
    assert result["strategy"] == {"signal": "NO_TRADE"}
    assert len(captured) == 1
    assert captured[0][2]["M5"]["candles_analyzed"] == 2
