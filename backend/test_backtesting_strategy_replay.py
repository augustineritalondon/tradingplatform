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
        "M1": [candle(start, 100)],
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
