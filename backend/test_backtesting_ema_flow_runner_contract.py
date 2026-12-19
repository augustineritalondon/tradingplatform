from datetime import date
from pathlib import Path

from app.services.backtesting_runner import BacktestRunner


CSV_HEADER = (
    "timestamp,open,high,low,close,tick_volume,spread,real_volume\\n"
)


def _create_empty_dataset(directory: Path, timeframe: str) -> None:
    path = directory / f"Volatility_25_Index_{timeframe}.csv"
    path.write_text(CSV_HEADER)


def test_ema_flow_forces_risk_sizing_even_when_global_mode_is_fixed(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.services.backtesting_runner.get_effective_risk_config",
        lambda: {
            "sizing_mode": "FIXED_LOT",
            "fixed_lot_size": 2.0,
        },
    )

    for timeframe in ("M1", "M5", "H4"):
        _create_empty_dataset(tmp_path, timeframe)

    runner = BacktestRunner(data_directory=tmp_path)

    try:
        status = runner.submit_run(
            strategy_id="ema_flow",
            symbol="Volatility 25 Index",
            start_date=date(2026, 12, 9),
            end_date=date(2026, 12, 9),
            initial_balance=10000.0,
            risk_per_trade=1.0,
            risk_reward_ratio=2.0,
            max_daily_loss=3.0,
            max_open_trades=2,
            max_trades_per_day=5,
            entry_timeframe="M5",
            sizing_mode="FIXED_LOT",
            fixed_lot_size=2.0,
        )

        config = status["config"]
        risk_config = config["risk_config"]

        assert risk_config["sizing_mode"] == "RISK_BASED"
        assert risk_config["fixed_lot_size"] is None
        assert config["no_swing_fixed_lot_size"] == 0.5
    finally:
        runner.shutdown(wait=True)
