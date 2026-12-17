from datetime import datetime, timedelta

import app.services.backtesting_smc_strategy as smc_strategy_module
from app.services.backtesting_replay import BacktestingReplay


def candle(timestamp, price):
    return {
        "timestamp": timestamp,
        "open": price,
        "high": price + 2,
        "low": price - 2,
        "close": price + 1,
    }


def warmed_series(end_close_time, count, step_minutes, base_price=100.0):
    duration = timedelta(minutes=step_minutes)
    first_open = end_close_time - duration * count
    return [
        candle(first_open + duration * i, base_price + i * 0.1)
        for i in range(count)
    ]


def warmed_market_data(ready_time):
    return {
        "M1": warmed_series(ready_time, 50, 1),
        "M5": warmed_series(ready_time, 50, 5),
        "M15": warmed_series(ready_time, 50, 15),
        "H1": warmed_series(ready_time, 50, 60),
        "H4": warmed_series(ready_time, 50, 240),
    }


def test_strategy_waits_until_all_timeframes_are_available(monkeypatch):
    calls = []

    def fake_strategy(symbol, indicators, smc, entry_timeframe="M5"):
        calls.append((symbol, indicators, smc, entry_timeframe))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(smc_strategy_module, "analyze_strategy", fake_strategy)

    ready_time = datetime(2026, 12, 10, 0, 0)
    replay = BacktestingReplay(warmed_market_data(ready_time))

    # One H4 candle before ready_time: H4 has only 49 closed candles (ema50 is None).
    result = replay.advance(ready_time - timedelta(hours=4))
    assert result["strategy"] is None
    assert calls == []

    # At ready_time: all required SMC timeframes (M5, M15, H4) have 50 closed candles -> ready.
    result = replay.advance(ready_time)
    assert result["strategy"] == {"signal": "NO_TRADE"}
    assert len(calls) == 1


def test_strategy_receives_correct_symbol_and_timeframe_data(monkeypatch):
    captured = {}

    def fake_strategy(symbol, indicators, smc, entry_timeframe="M5"):
        captured["symbol"] = symbol
        captured["indicators"] = indicators
        captured["smc"] = smc
        captured["entry_timeframe"] = entry_timeframe
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(smc_strategy_module, "analyze_strategy", fake_strategy)

    ready_time = datetime(2026, 12, 10, 0, 0)
    replay = BacktestingReplay(
        warmed_market_data(ready_time),
        symbol="Volatility 25 Index",
    )

    replay.advance(ready_time)

    assert captured["symbol"] == "Volatility 25 Index"
    assert captured["entry_timeframe"] == "M5"
    assert set(captured["indicators"]) == {"M5", "M15", "H4"}
    assert set(captured["smc"]) == {"M5", "M15", "H4"}
    assert captured["indicators"]["M5"] is not None
    assert captured["smc"]["M5"] is not None


def test_strategy_not_evaluated_twice_for_duplicate_decision_time(monkeypatch):
    calls = []

    def fake_strategy(symbol, indicators, smc, entry_timeframe="M5"):
        calls.append((symbol, indicators, smc))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(smc_strategy_module, "analyze_strategy", fake_strategy)

    ready_time = datetime(2026, 12, 10, 0, 0)
    replay = BacktestingReplay(warmed_market_data(ready_time))

    first = replay.advance(ready_time)
    second = replay.advance(ready_time)

    assert first["strategy"] == {"signal": "NO_TRADE"}
    assert second["strategy"] is None
    assert len(calls) == 1


def test_strategy_does_not_evaluate_with_unwarmed_indicators():
    start = datetime(2026, 12, 1, 0, 0)
    data = {
        "M1": [candle(start, 100)],
        "M5": [candle(start, 100)],
        "M15": [candle(start, 100)],
        "H1": [candle(start, 100)],
        "H4": [candle(start, 100)],
    }
    replay = BacktestingReplay(data)

    result = replay.advance(start + timedelta(hours=4))

    assert result["strategy"] is None


def test_new_m1_without_new_m5_does_not_evaluate_strategy(monkeypatch):
    calls = []

    def fake_strategy(symbol, indicators, smc, entry_timeframe="M5"):
        calls.append((symbol, indicators, smc))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(smc_strategy_module, "analyze_strategy", fake_strategy)

    ready_time = datetime(2026, 12, 10, 0, 0)
    data = warmed_market_data(ready_time)
    # Add an extra M1 candle closing at ready_time + 1m, with no new M5 candle.
    data["M1"].append(candle(ready_time, 120))
    replay = BacktestingReplay(data)

    replay.advance(ready_time)
    assert len(calls) == 1

    result = replay.advance(ready_time + timedelta(minutes=1))
    assert result["strategy"] is None
    assert len(calls) == 1


def test_new_m15_without_new_m5_does_not_evaluate_strategy(monkeypatch):
    calls = []

    def fake_strategy(symbol, indicators, smc, entry_timeframe="M5"):
        calls.append((symbol, indicators, smc))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(smc_strategy_module, "analyze_strategy", fake_strategy)

    ready_time = datetime(2026, 12, 10, 0, 0)
    data = warmed_market_data(ready_time)
    data["M15"].append(candle(ready_time, 120))
    replay = BacktestingReplay(data)

    replay.advance(ready_time)
    assert len(calls) == 1

    result = replay.advance(ready_time + timedelta(minutes=15))
    assert result["strategy"] is None
    assert len(calls) == 1
    assert len(replay.smc.candles["M15"]) == 51
    assert len(replay.indicators.candles["M15"]) == 51


def test_new_m5_with_updated_htf_evaluates_strategy_once(monkeypatch):
    captured = []

    def fake_strategy(symbol, indicators, smc, entry_timeframe="M5"):
        captured.append((symbol, indicators, smc))
        return {"signal": "NO_TRADE"}

    monkeypatch.setattr(smc_strategy_module, "analyze_strategy", fake_strategy)

    ready_time = datetime(2026, 12, 10, 0, 0)
    data = warmed_market_data(ready_time)
    data["M15"].append(candle(ready_time, 108))
    data["M5"].append(candle(ready_time, 110))
    replay = BacktestingReplay(data)

    replay.advance(ready_time)
    assert len(captured) == 1

    result = replay.advance(ready_time + timedelta(minutes=15))
    assert result["strategy"] == {"signal": "NO_TRADE"}
    assert len(captured) == 2
    assert captured[1][2]["M15"]["candles_analyzed"] == 51
