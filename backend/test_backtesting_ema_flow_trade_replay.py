from datetime import datetime, timedelta

from app.services.backtesting_account import (
    BacktestAccountConfig,
    BacktestSymbolSpec,
)
from app.services.backtesting_ema_flow_trade_replay import (
    EMAFlowTradeBacktestingReplay,
)
from app.services.backtesting_strategy import BacktestExecutionConfig
from app.services.risk_manager import DEFAULT_RISK_CONFIG


def make_candle(timestamp, open_price=100.0):
    return {
        "timestamp": timestamp,
        "open": open_price,
        "high": open_price + 0.5,
        "low": open_price - 0.5,
        "close": open_price,
        "spread": 0,
        "tick_volume": 100,
        "real_volume": 0,
    }


def make_replay(start):
    risk = dict(DEFAULT_RISK_CONFIG)
    risk.update({
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 3.0,
        "max_open_trades": 2,
        "max_trades_per_day": 5,
    })

    account = BacktestAccountConfig(
        initial_balance=10000.0,
        symbol_spec=BacktestSymbolSpec(
            tick_size=0.001,
            tick_value=0.001,
            min_volume=0.5,
            max_volume=400.0,
            volume_step=0.01,
        ),
        risk_config=risk,
    )

    timeframe_data = {
        "H4": [make_candle(start - timedelta(hours=4))],
        "M5": [
            make_candle(start - timedelta(minutes=5)),
            make_candle(start),
        ],
        "M1": [
            make_candle(start + timedelta(minutes=i))
            for i in range(5)
        ],
    }

    return EMAFlowTradeBacktestingReplay(
        timeframe_data=timeframe_data,
        entry_timeframe="M5",
        execution_config=BacktestExecutionConfig(
            point_size=0.001,
            risk_reward_ratio=2.0,
        ),
        account_config=account,
    )


def test_m1_execution_is_interleaved_with_each_entry_decision():
    start = datetime(2026, 12, 1, 10, 5)
    replay = make_replay(start)
    replay.warm_up(start)

    snapshots = [
        {"timestamp": start, "entry_candle": make_candle(start)},
        {
            "timestamp": start + timedelta(minutes=5),
            "entry_candle": make_candle(start + timedelta(minutes=5)),
        },
    ]

    replay.analysis.advance_all = lambda decision_time: snapshots

    observed_open_trades = []

    def consume(snapshot, *, allow_trading):
        observed_open_trades.append(len(replay.execution.open_trades))

        if snapshot["timestamp"] == start:
            assert allow_trading is True
            replay.execution.queue_entry(
                symbol="Volatility 25 Index",
                signal={
                    "direction": "BUY",
                    "exit_mode": "OPPOSITE_CROSSOVER",
                    "swing_reference": None,
                },
                signal_timestamp=start,
            )

        return {"entry_signal": None, "exit_signal": None}

    replay._consume_entry_decision = consume

    result = replay.advance(start + timedelta(minutes=5))

    # At the first decision, no M1 candle at the signal timestamp has closed.
    # Before the second decision, the M1 candle at that timestamp has run.
    assert observed_open_trades == [0, 1]
    assert len(result["execution"]["open_trades"]) == 1
    assert len(result["execution"]["opened"]) == 1
    assert result["execution"]["opened"][0]["entry_timestamp"] == start
    assert len(result["newly_closed"]["M1"]) == 5
