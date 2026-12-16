import csv
from datetime import datetime, timedelta
from pathlib import Path
import time

from fastapi.testclient import TestClient
import pytest

from app.api.backtesting import get_backtest_runner
from app.main import app
from app.services.backtesting_runner import BacktestRunner
from app.services.backtesting_strategy import BacktestingStrategy, StrategyRegistry
from app.services.execution_engine import get_execution_history


def _write_csv(path: Path, candles: list[dict]) -> None:
    fieldnames = [
        "timestamp",
        "open",
        "high",
        "low",
        "close",
        "tick_volume",
        "spread",
        "real_volume",
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for c in candles:
            writer.writerow({
                "timestamp": c["timestamp"].strftime("%Y.%m.%d %H:%M:%S"),
                "open": c["open"],
                "high": c["high"],
                "low": c["low"],
                "close": c["close"],
                "tick_volume": 100,
                "spread": c.get("spread", 10),
                "real_volume": 100,
            })


class ScriptedTestStrategy(BacktestingStrategy):
    """Deterministic strategy for API, warm-up, and lifecycle tests."""

    strategy_id = "scripted_api_test"
    required_timeframes = ("M1", "M5")
    required_indicators = {"M1": ("ema20",), "M5": ("ema20",)}
    decision_timeframe = "M1"

    def __init__(self, signals_by_minute: dict[tuple[int, int, int], str] | None = None):
        self.signals_by_minute = signals_by_minute or {}
        self.evaluated_timestamps: list[datetime] = []

    def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
        ts = latest_closed["M1"]["timestamp"]
        self.evaluated_timestamps.append(ts)
        key = (ts.day, ts.hour, ts.minute)
        sig = self.signals_by_minute.get(key, "NONE")
        return {"trade_signal": sig}

    def create_trade_parameters(
        self,
        *,
        signal,
        entry_price,
        indicator_snapshots,
        strategy_snapshot,
        execution_config,
    ):
        direction = signal.get("trade_signal")
        if direction == "BUY":
            return {
                "success": True,
                "direction": "BUY",
                "stop_loss": entry_price - 2.0,
                "take_profit": entry_price + 2.0 * execution_config.risk_reward_ratio,
            }
        if direction == "SELL":
            return {
                "success": True,
                "direction": "SELL",
                "stop_loss": entry_price + 2.0,
                "take_profit": entry_price - 2.0 * execution_config.risk_reward_ratio,
            }
        return {"success": False, "message": "Invalid direction"}


def _build_fixture_data(tmp_path: Path, symbol: str = "Volatility 25 Index"):
    # Day 1 (warm-up): 2026-11-30 22:00 .. 23:59 (120 M1, 24 M5 -> EMA20 warmed up)
    # Day 2 (tradable): 2026-12-01 00:00 .. 00:44 (45 M1, 9 M5)
    # Day 3 (future, after end_date): 2026-12-02 00:00 .. 00:14 (15 M1, 3 M5)
    start_m1 = datetime(2026, 11, 30, 22, 0)
    m1 = []
    for i in range(180):
        ts = (
            start_m1 + timedelta(minutes=i)
            if i < 165
            else datetime(2026, 12, 2, 0, i - 165)
        )
        base = 100.0 + (i * 0.02)
        high = base + 0.5
        low = base - 0.5
        close = base + 0.2
        # On Day 2 minute 5 (00:05), trigger TP for any BUY opened earlier.
        if ts == datetime(2026, 12, 1, 0, 5):
            high = 108.0
            close = 106.0
        m1.append({
            "timestamp": ts,
            "open": base,
            "high": high,
            "low": low,
            "close": close,
            "spread": 10,
        })

    m5 = []
    for i in range(36):
        ts = (
            start_m1 + timedelta(minutes=i * 5)
            if i < 33
            else datetime(2026, 12, 2, 0, (i - 33) * 5)
        )
        base = 100.0 + (i * 0.1)
        m5.append({
            "timestamp": ts,
            "open": base,
            "high": base + 0.6,
            "low": base - 0.6,
            "close": base + 0.2,
            "spread": 10,
        })

    prefix = symbol.replace(" ", "_")
    _write_csv(tmp_path / f"{prefix}_M1.csv", m1)
    _write_csv(tmp_path / f"{prefix}_M5.csv", m5)


def _make_client_with_runner(runner: BacktestRunner) -> TestClient:
    app.dependency_overrides[get_backtest_runner] = lambda: runner
    return TestClient(app)


def test_metadata_exposes_only_registered_strategies_and_available_datasets(tmp_path):
    _build_fixture_data(tmp_path)
    registry = StrategyRegistry()
    registry.register(ScriptedTestStrategy())
    runner = BacktestRunner(data_directory=tmp_path, registry=registry)
    client = _make_client_with_runner(runner)
    try:
        resp = client.get("/backtesting/metadata")
        assert resp.status_code == 200
        data = resp.json()
        assert [s["strategy_id"] for s in data["strategies"]] == ["scripted_api_test"]
        assert len(data["instruments"]) == 1
        inst = data["instruments"][0]
        assert inst["symbol"] == "Volatility 25 Index"
        assert inst["timeframes"] == ["M1", "M5"]
        assert inst["symbol_spec"]["tick_size"] == 0.001
        assert "risk_defaults" in data
    finally:
        app.dependency_overrides.clear()
        runner.shutdown(wait=True)


def test_validation_rejects_invalid_inputs_and_broker_spec_overrides(tmp_path):
    _build_fixture_data(tmp_path)
    registry = StrategyRegistry()
    registry.register(ScriptedTestStrategy())
    runner = BacktestRunner(data_directory=tmp_path, registry=registry)
    client = _make_client_with_runner(runner)
    try:
        base_payload = {
            "strategy_id": "scripted_api_test",
            "symbol": "Volatility 25 Index",
            "start_date": "2026-12-01",
            "end_date": "2026-12-01",
            "initial_balance": 10000.0,
            "risk_per_trade": 1.0,
            "risk_reward_ratio": 2.0,
            "max_daily_loss": 3.0,
            "max_open_trades": 2,
            "max_trades_per_day": 5,
            "commission_per_lot": 0.0,
        }

        # Unknown strategy
        r1 = client.post("/backtesting/runs", json={**base_payload, "strategy_id": "unknown"})
        assert r1.status_code == 422

        # Unknown / unverified symbol
        r2 = client.post("/backtesting/runs", json={**base_payload, "symbol": "Volatility 999 Index"})
        assert r2.status_code == 422

        # Inverted date range
        r3 = client.post(
            "/backtesting/runs",
            json={**base_payload, "start_date": "2026-12-05", "end_date": "2026-12-01"},
        )
        assert r3.status_code == 422

        # Invalid risk config (> 1%)
        r4 = client.post("/backtesting/runs", json={**base_payload, "risk_per_trade": 2.5})
        assert r4.status_code == 422

        # Client must NOT be allowed to override broker symbol specs
        for forbidden_field in ("tick_size", "tick_value", "point_size", "min_volume", "max_volume", "volume_step"):
            r_override = client.post("/backtesting/runs", json={**base_payload, forbidden_field: 99.0})
            assert r_override.status_code == 422
    finally:
        app.dependency_overrides.clear()
        runner.shutdown(wait=True)


def test_run_lifecycle_warmup_isolation_no_lookahead_and_complete_trade_categories(tmp_path):
    _build_fixture_data(tmp_path)
    # Signal 1 on Day 1 warm-up (2026-11-30 23:40): MUST NOT execute!
    # Signal 2 on Day 2 (2026-12-01 00:01): closes at TP on 00:05 (closed_trades).
    # Signal 3 on Day 2 (2026-12-01 00:10): opens and stays open (open_trades).
    # Signal 4 on Day 2 (2026-12-01 00:12): opens and stays open (open_trades -> max_open_trades=2 reached).
    # Signal 5 on Day 2 (2026-12-01 00:14): rejected by max_open_trades=2 (rejected_trades).
    # Signal 6 on Day 2 (2026-12-01 00:44): queued at last M1 candle -> remains pending (pending_signals).
    # Signal 7 on Day 3 (2026-12-02 00:02): after end_date -> MUST NEVER be evaluated!
    strategy = ScriptedTestStrategy({
        (30, 23, 40): "BUY",
        (1, 0, 1): "BUY",
        (1, 0, 10): "BUY",
        (1, 0, 12): "BUY",
        (1, 0, 14): "BUY",
        (1, 0, 44): "BUY",
        (2, 0, 2): "BUY",
    })
    registry = StrategyRegistry()
    registry.register(strategy)
    runner = BacktestRunner(data_directory=tmp_path, registry=registry)
    client = _make_client_with_runner(runner)

    history_before = get_execution_history()
    try:
        # Unknown run ID -> 404
        assert client.get("/backtesting/runs/nonexistent").status_code == 404
        assert client.get("/backtesting/runs/nonexistent/results").status_code == 404

        create_resp = client.post(
            "/backtesting/runs",
            json={
                "strategy_id": "scripted_api_test",
                "symbol": "Volatility 25 Index",
                "start_date": "2026-12-01",
                "end_date": "2026-12-01",
                "initial_balance": 10000.0,
                "risk_per_trade": 1.0,
                "risk_reward_ratio": 2.0,
                "max_daily_loss": 3.0,
                "max_open_trades": 2,
                "max_trades_per_day": 5,
                "commission_per_lot": 0.0,
            },
        )
        assert create_resp.status_code == 202
        created = create_resp.json()
        run_id = created["run_id"]
        assert created["status"] in ("PENDING", "RUNNING", "COMPLETED")

        # Poll until COMPLETED
        deadline = time.perf_counter() + 5.0
        status_data = created
        while status_data["status"] in ("PENDING", "RUNNING") and time.perf_counter() < deadline:
            r_status = client.get(f"/backtesting/runs/{run_id}")
            assert r_status.status_code == 200
            status_data = r_status.json()
            time.sleep(0.01)

        assert status_data["status"] == "COMPLETED"
        assert status_data["processed_candles"] == 45
        assert status_data["total_candles"] == 45
        assert status_data["progress_pct"] == 100.0

        res_resp = client.get(f"/backtesting/runs/{run_id}/results")
        assert res_resp.status_code == 200
        results = res_resp.json()

        assert results["mode"] == "HISTORICAL_SIMULATION"
        assert results["counts"] == {
            "closed_trades": 1,
            "open_trades": 2,
            "pending_signals": 1,
            "rejected_trades": 1,
        }
        assert len(results["closed_trades"]) == 1
        assert len(results["open_trades"]) == 2
        assert len(results["pending_signals"]) == 1
        assert len(results["rejected_trades"]) == 1
        assert len(results["equity_curve"]) >= 2

        # Equity-curve timestamps represent candle-close decision_time (+1 minute), not candle open.
        assert results["equity_curve"][0]["timestamp"] == "2026-12-01T00:01:00"
        assert results["equity_curve"][-1]["timestamp"] == "2026-12-01T00:45:00"

        # Warm-up candles (Nov 30) and future candles (Dec 02) were never evaluated as tradable!
        assert all(ts.date().isoformat() == "2026-12-01" for ts in strategy.evaluated_timestamps)

        # Backtesting never writes to live execution.db
        assert get_execution_history() == history_before
    finally:
        app.dependency_overrides.clear()
        runner.shutdown(wait=True)


def test_failed_run_incomplete_run_and_concurrency_limit(tmp_path):
    _build_fixture_data(tmp_path)
    registry = StrategyRegistry()
    registry.register(ScriptedTestStrategy())
    runner = BacktestRunner(data_directory=tmp_path, registry=registry, max_concurrent_runs=1)
    client = _make_client_with_runner(runner)

    try:
        # Date range with zero M1 candles -> transitions to FAILED cleanly, /results -> 409
        resp_fail = client.post(
            "/backtesting/runs",
            json={
                "strategy_id": "scripted_api_test",
                "symbol": "Volatility 25 Index",
                "start_date": "2026-10-01",
                "end_date": "2026-10-02",
                "initial_balance": 10000.0,
                "risk_per_trade": 1.0,
                "risk_reward_ratio": 2.0,
                "max_daily_loss": 3.0,
                "max_open_trades": 2,
                "max_trades_per_day": 5,
            },
        )
        assert resp_fail.status_code == 202
        fail_id = resp_fail.json()["run_id"]

        deadline = time.perf_counter() + 5.0
        st = resp_fail.json()
        while st["status"] in ("PENDING", "RUNNING") and time.perf_counter() < deadline:
            st = client.get(f"/backtesting/runs/{fail_id}").json()
            time.sleep(0.01)

        assert st["status"] == "FAILED"
        assert "No M1 candles found" in st["error"]
        assert client.get(f"/backtesting/runs/{fail_id}/results").status_code == 409

        # Concurrency limit (max_concurrent_runs=1) rejects excess submission with 429
        with runner._lock:
            runner._runs["synthetic_running"] = {
                "run_id": "synthetic_running",
                "status": "RUNNING",
                "config": {},
                "processed_candles": 0,
                "total_candles": 10,
                "progress_pct": 0.0,
                "elapsed_seconds": 0.1,
                "started_perf": None,
                "created_at": "2026-12-01T00:00:00+00:00",
                "finished_at": None,
                "error": None,
                "results": None,
            }

        # Incomplete run returns 409 on /results
        assert client.get("/backtesting/runs/synthetic_running/results").status_code == 409

        resp_busy = client.post(
            "/backtesting/runs",
            json={
                "strategy_id": "scripted_api_test",
                "symbol": "Volatility 25 Index",
                "start_date": "2026-12-01",
                "end_date": "2026-12-01",
                "initial_balance": 10000.0,
                "risk_per_trade": 1.0,
                "risk_reward_ratio": 2.0,
                "max_daily_loss": 3.0,
                "max_open_trades": 2,
                "max_trades_per_day": 5,
            },
        )
        assert resp_busy.status_code == 429
    finally:
        app.dependency_overrides.clear()
        runner.shutdown(wait=True)


def test_retained_run_history_eviction_and_active_protection(tmp_path):
    _build_fixture_data(tmp_path)
    registry = StrategyRegistry()
    registry.register(ScriptedTestStrategy())
    runner = BacktestRunner(
        data_directory=tmp_path,
        registry=registry,
        max_concurrent_runs=2,
        max_retained_runs=2,
    )
    client = _make_client_with_runner(runner)

    payload = {
        "strategy_id": "scripted_api_test",
        "symbol": "Volatility 25 Index",
        "start_date": "2026-12-01",
        "end_date": "2026-12-01",
        "initial_balance": 10000.0,
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 3.0,
        "max_open_trades": 2,
        "max_trades_per_day": 5,
    }

    def wait_done(run_id: str):
        deadline = time.perf_counter() + 5.0
        while time.perf_counter() < deadline:
            st = client.get(f"/backtesting/runs/{run_id}").json()
            if st["status"] in ("COMPLETED", "FAILED"):
                return st
            time.sleep(0.01)
        raise AssertionError("Run did not finish in time")

    try:
        r1 = client.post("/backtesting/runs", json=payload).json()["run_id"]
        wait_done(r1)
        r2 = client.post("/backtesting/runs", json=payload).json()["run_id"]
        wait_done(r2)

        # Submitting r3 evicts oldest terminal run (r1), keeping r2.
        r3 = client.post("/backtesting/runs", json=payload).json()["run_id"]
        wait_done(r3)
        assert client.get(f"/backtesting/runs/{r1}").status_code == 404
        assert client.get(f"/backtesting/runs/{r2}").status_code == 200
        assert client.get(f"/backtesting/runs/{r3}").status_code == 200

        # Protect active runs: if all retained slots are active, reject cleanly with 429
        # without evicting active runs.
        with runner._lock:
            runner._runs.clear()
            runner._runs["active_1"] = {
                "run_id": "active_1",
                "status": "RUNNING",
                "config": {},
                "processed_candles": 0,
                "total_candles": 10,
                "progress_pct": 0.0,
                "elapsed_seconds": 0.0,
                "started_perf": None,
                "created_at": "2026-12-01T00:00:00+00:00",
                "finished_at": None,
                "error": None,
                "results": None,
                "future": None,
            }
            runner._runs["active_2"] = {
                "run_id": "active_2",
                "status": "PENDING",
                "config": {},
                "processed_candles": 0,
                "total_candles": 10,
                "progress_pct": 0.0,
                "elapsed_seconds": 0.0,
                "started_perf": None,
                "created_at": "2026-12-01T00:00:01+00:00",
                "finished_at": None,
                "error": None,
                "results": None,
                "future": None,
            }
            runner.max_concurrent_runs = 5  # isolate retention capacity check

        resp_full = client.post("/backtesting/runs", json=payload)
        assert resp_full.status_code == 429
        assert client.get("/backtesting/runs/active_1").status_code == 200
        assert client.get("/backtesting/runs/active_2").status_code == 200
    finally:
        app.dependency_overrides.clear()
        runner.shutdown(wait=True)


def test_shutdown_transitions_pending_and_running_and_is_idempotent(tmp_path):
    _build_fixture_data(tmp_path)
    import threading

    started_event = threading.Event()
    release_event = threading.Event()

    class BlockingStrategy(ScriptedTestStrategy):
        def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
            started_event.set()
            release_event.wait(timeout=2.0)
            return super().evaluate(symbol, indicator_snapshots, strategy_snapshot, latest_closed)

    registry = StrategyRegistry()
    registry.register(BlockingStrategy())
    runner = BacktestRunner(
        data_directory=tmp_path,
        registry=registry,
        max_concurrent_runs=2,
        max_retained_runs=5,
    )

    submit_kwargs = dict(
        strategy_id="scripted_api_test",
        symbol="Volatility 25 Index",
        start_date=datetime(2026, 12, 1).date(),
        end_date=datetime(2026, 12, 1).date(),
        initial_balance=10000.0,
        risk_per_trade=1.0,
        risk_reward_ratio=2.0,
        max_daily_loss=3.0,
        max_open_trades=2,
        max_trades_per_day=5,
    )

    # First run starts and blocks; also inject a synthetic PENDING run cancelled before start.
    running_info = runner.submit_run(**submit_kwargs)
    assert started_event.wait(timeout=2.0)

    with runner._lock:
        runner._runs["queued_pending"] = {
            "run_id": "queued_pending",
            "status": "PENDING",
            "config": {},
            "processed_candles": 0,
            "total_candles": 0,
            "progress_pct": 0.0,
            "elapsed_seconds": 0.0,
            "started_perf": None,
            "created_at": "2026-12-01T00:00:00+00:00",
            "finished_at": None,
            "error": None,
            "results": None,
            "future": None,
        }

    release_event.set()
    runner.shutdown(wait=True)
    # Idempotent second shutdown call
    runner.shutdown(wait=True)

    pending_status = runner.get_run_status("queued_pending")
    assert pending_status["status"] == "FAILED"
    assert "shutdown" in (pending_status["error"] or "").lower()

    running_status = runner.get_run_status(running_info["run_id"])
    assert running_status["status"] == "FAILED"
    assert "shutdown" in (running_status["error"] or "").lower()

    # Post-shutdown submissions are rejected cleanly
    with pytest.raises(Exception, match="shutting down"):
        runner.submit_run(**submit_kwargs)


def test_progress_endpoint_while_running_thread_safety_and_final_snapshot(tmp_path):
    import threading

    # Build 300 M1 candles on Dec 01 (plus 120 M1 / 24 M5 warm-up on Nov 30)
    # so PROGRESS_PUBLISH_INTERVAL=250 publishes mid-run!
    start_m1 = datetime(2026, 11, 30, 22, 0)
    m1 = []
    for i in range(420):
        ts = start_m1 + timedelta(minutes=i)
        base = 100.0 + (i % 10) * 0.1
        high = base + 0.5
        low = base - 0.5
        close = base + 0.2
        if ts == datetime(2026, 12, 1, 0, 10) or ts == datetime(2026, 12, 1, 4, 30):
            high = 108.0
            close = 106.0
        m1.append({
            "timestamp": ts,
            "open": base,
            "high": high,
            "low": low,
            "close": close,
            "spread": 10,
        })
    m5 = [
        {
            "timestamp": start_m1 + timedelta(minutes=i * 5),
            "open": 100.0,
            "high": 100.6,
            "low": 99.4,
            "close": 100.2,
            "spread": 10,
        }
        for i in range(84)
    ]
    _write_csv(tmp_path / "Volatility_25_Index_M1.csv", m1)
    _write_csv(tmp_path / "Volatility_25_Index_M5.csv", m5)

    published_250 = threading.Event()
    allow_finish = threading.Event()

    class PauseAfter250Strategy(ScriptedTestStrategy):
        def __init__(self):
            super().__init__({(1, 0, 2): "BUY", (1, 0, 20): "BUY"})
            self.calls = 0

        def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
            self.calls += 1
            res = super().evaluate(symbol, indicator_snapshots, strategy_snapshot, latest_closed)
            if self.calls == 255:
                published_250.set()
                allow_finish.wait(timeout=3.0)
            return res

    registry = StrategyRegistry()
    registry.register(PauseAfter250Strategy())
    runner = BacktestRunner(data_directory=tmp_path, registry=registry)
    client = _make_client_with_runner(runner)

    try:
        # Unknown run ID -> 404
        assert client.get("/backtesting/runs/missing_id/progress").status_code == 404

        create_resp = client.post(
            "/backtesting/runs",
            json={
                "strategy_id": "scripted_api_test",
                "symbol": "Volatility 25 Index",
                "start_date": "2026-12-01",
                "end_date": "2026-12-01",
                "initial_balance": 10000.0,
                "risk_per_trade": 1.0,
                "risk_reward_ratio": 2.0,
                "max_daily_loss": 3.0,
                "max_open_trades": 2,
                "max_trades_per_day": 5,
            },
        )
        assert create_resp.status_code == 202
        run_id = create_resp.json()["run_id"]

        assert published_250.wait(timeout=3.0)

        # Concurrent readers while RUNNING (thread-safe progress access)
        snapshots = []
        errors = []

        def reader():
            try:
                for _ in range(5):
                    snapshots.append(runner.get_run_progress(run_id))
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=reader) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=2.0)
        assert errors == []
        assert len(snapshots) == 15

        mid_resp = client.get(f"/backtesting/runs/{run_id}/progress")
        assert mid_resp.status_code == 200
        mid = mid_resp.json()
        assert mid["status"] == "RUNNING"
        assert mid["processed_candles"] == 250
        assert mid["total_candles"] == 300
        assert mid["progress_pct"] == pytest.approx(83.33, abs=0.1)
        assert len(mid["equity_curve"]) >= 3
        assert mid["closed_trades"] == 1
        assert mid["winning_trades"] == 1
        assert mid["win_rate"] == pytest.approx(100.0)
        assert mid["open_trades_count"] == 1
        assert len(mid["candles"]) == 250
        assert set(mid["candles"][0].keys()) == {"timestamp", "open", "high", "low", "close"}
        assert len(mid["active_positions"]) == 1
        assert mid["active_positions"][0]["direction"] == "BUY"
        assert [ev["event_type"] for ev in mid["recent_events"]] == ["ENTRY", "EXIT", "ENTRY"]
        assert mid["recent_events"][1]["exit_reason"] == "TAKE_PROFIT"
        assert mid["recent_events"][1]["realized_pnl"] > 0

        allow_finish.set()

        # Wait for COMPLETED and verify final progress matches results
        deadline = time.perf_counter() + 5.0
        final_prog = mid
        while final_prog["status"] in ("PENDING", "RUNNING") and time.perf_counter() < deadline:
            final_prog = client.get(f"/backtesting/runs/{run_id}/progress").json()
            time.sleep(0.01)

        assert final_prog["status"] == "COMPLETED"
        assert final_prog["progress_pct"] == 100.0
        assert final_prog["processed_candles"] == 300
        assert final_prog["open_trades_count"] == 0
        final_res = client.get(f"/backtesting/runs/{run_id}/results").json()
        assert final_prog["balance"] == final_res["account"]["balance"]
        assert final_prog["equity"] == final_res["account"]["equity"]
        assert final_prog["equity_curve"] == final_res["equity_curve"]
        assert final_prog["closed_trades"] == final_res["performance"]["total_trades"]
    finally:
        allow_finish.set()
        app.dependency_overrides.clear()
        runner.shutdown(wait=True)


def test_progress_bounded_recent_events_and_failed_run(tmp_path):
    from app.services.backtesting_runner import MAX_RECENT_EVENTS

    # Generate 200 M1 candles on Dec 01 (after 120 M1 / 24 M5 warm-up) with oscillating swings
    # so >60 trade events (entries + SL exits) occur, verifying MAX_RECENT_EVENTS bound.
    start_m1 = datetime(2026, 11, 30, 22, 0)
    m1 = []
    signals = {}
    for i in range(320):
        ts = start_m1 + timedelta(minutes=i)
        base = 100.0
        high = 100.5
        low = 99.5
        if ts.date().isoformat() == "2026-12-01":
            if i % 3 == 0:
                signals[(ts.day, ts.hour, ts.minute)] = "BUY"
            elif i % 3 == 1:
                low = 95.0  # triggers SL on every open BUY
        m1.append({
            "timestamp": ts,
            "open": base,
            "high": high,
            "low": low,
            "close": base,
            "spread": 0,
        })
    m5 = [
        {
            "timestamp": start_m1 + timedelta(minutes=i * 5),
            "open": 100.0,
            "high": 100.5,
            "low": 99.5,
            "close": 100.0,
            "spread": 0,
        }
        for i in range(64)
    ]
    _write_csv(tmp_path / "Volatility_25_Index_M1.csv", m1)
    _write_csv(tmp_path / "Volatility_25_Index_M5.csv", m5)

    registry = StrategyRegistry()
    registry.register(ScriptedTestStrategy(signals))
    runner = BacktestRunner(data_directory=tmp_path, registry=registry)
    client = _make_client_with_runner(runner)

    try:
        r_ok = client.post(
            "/backtesting/runs",
            json={
                "strategy_id": "scripted_api_test",
                "symbol": "Volatility 25 Index",
                "start_date": "2026-12-01",
                "end_date": "2026-12-01",
                "initial_balance": 10000.0,
                "risk_per_trade": 0.1,
                "risk_reward_ratio": 2.0,
                "max_daily_loss": 3.0,
                "max_open_trades": 5,
                "max_trades_per_day": 100,
            },
        )
        run_id = r_ok.json()["run_id"]
        deadline = time.perf_counter() + 5.0
        prog = r_ok.json()
        while prog["status"] in ("PENDING", "RUNNING") and time.perf_counter() < deadline:
            prog = client.get(f"/backtesting/runs/{run_id}/progress").json()
            time.sleep(0.01)

        assert prog["status"] == "COMPLETED"
        assert prog["closed_trades"] > 30
        assert len(prog["recent_events"]) == MAX_RECENT_EVENTS
        assert any(ev["exit_reason"] == "STOP_LOSS" for ev in prog["recent_events"])

        # Failed run on /progress returns FAILED and error cleanly
        r_fail = client.post(
            "/backtesting/runs",
            json={
                "strategy_id": "scripted_api_test",
                "symbol": "Volatility 25 Index",
                "start_date": "2026-10-01",
                "end_date": "2026-10-02",
                "initial_balance": 10000.0,
                "risk_per_trade": 1.0,
                "risk_reward_ratio": 2.0,
                "max_daily_loss": 3.0,
                "max_open_trades": 2,
                "max_trades_per_day": 5,
            },
        )
        fail_id = r_fail.json()["run_id"]
        deadline = time.perf_counter() + 5.0
        fail_prog = r_fail.json()
        while fail_prog["status"] in ("PENDING", "RUNNING") and time.perf_counter() < deadline:
            fail_prog = client.get(f"/backtesting/runs/{fail_id}/progress").json()
            time.sleep(0.01)
        assert fail_prog["status"] == "FAILED"
        assert "No M1 candles found" in (fail_prog["error"] or "")
    finally:
        app.dependency_overrides.clear()
        runner.shutdown(wait=True)


def test_cancel_running_pending_completed_and_unknown_runs(tmp_path):
    import threading

    start_m1 = datetime(2026, 11, 30, 22, 0)
    m1 = [
        {
            "timestamp": start_m1 + timedelta(minutes=i),
            "open": 100.0,
            "high": 100.5,
            "low": 99.5,
            "close": 100.2,
            "spread": 10,
        }
        for i in range(420)
    ]
    m5 = [
        {
            "timestamp": start_m1 + timedelta(minutes=i * 5),
            "open": 100.0,
            "high": 100.6,
            "low": 99.4,
            "close": 100.2,
            "spread": 10,
        }
        for i in range(84)
    ]
    _write_csv(tmp_path / "Volatility_25_Index_M1.csv", m1)
    _write_csv(tmp_path / "Volatility_25_Index_M5.csv", m5)

    reached_255 = threading.Event()
    release_run = threading.Event()

    class BlockingAfter255Strategy(ScriptedTestStrategy):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def evaluate(self, symbol, indicator_snapshots, strategy_snapshot, latest_closed):
            self.calls += 1
            if self.calls == 255:
                reached_255.set()
                release_run.wait(timeout=3.0)
            return super().evaluate(symbol, indicator_snapshots, strategy_snapshot, latest_closed)

    strategy = BlockingAfter255Strategy()
    registry = StrategyRegistry()
    registry.register(strategy)
    runner = BacktestRunner(
        data_directory=tmp_path,
        registry=registry,
        max_concurrent_runs=2,
        max_retained_runs=5,
    )
    client = _make_client_with_runner(runner)

    payload = {
        "strategy_id": "scripted_api_test",
        "symbol": "Volatility 25 Index",
        "start_date": "2026-12-01",
        "end_date": "2026-12-01",
        "initial_balance": 10000.0,
        "risk_per_trade": 1.0,
        "risk_reward_ratio": 2.0,
        "max_daily_loss": 3.0,
        "max_open_trades": 2,
        "max_trades_per_day": 5,
    }

    try:
        # 1. Unknown run ID -> 404
        assert client.post("/backtesting/runs/nonexistent/cancel").status_code == 404

        # 2. Cancel a RUNNING run after candle 250 snapshot is published
        r_run = client.post("/backtesting/runs", json=payload)
        assert r_run.status_code == 202
        running_id = r_run.json()["run_id"]
        assert reached_255.wait(timeout=3.0)

        cancel_resp = client.post(f"/backtesting/runs/{running_id}/cancel")
        assert cancel_resp.status_code == 200
        release_run.set()

        deadline = time.perf_counter() + 5.0
        prog = cancel_resp.json()
        while prog["status"] in ("PENDING", "RUNNING") and time.perf_counter() < deadline:
            prog = client.get(f"/backtesting/runs/{running_id}/progress").json()
            time.sleep(0.01)

        assert prog["status"] == "CANCELLED"
        assert prog["error"] is None
        assert prog["processed_candles"] == 250
        # Ensure cancelled run stopped at candle 256 and did not process all 300 candles
        assert strategy.calls < 260

        # 3. Cancel a PENDING run before its worker starts
        with runner._lock:
            runner._runs["pending_test"] = {
                "run_id": "pending_test",
                "status": "PENDING",
                "config": {"initial_balance": 10000.0},
                "processed_candles": 0,
                "total_candles": 0,
                "progress_pct": 0.0,
                "elapsed_seconds": 0.0,
                "started_perf": None,
                "created_at": "2026-12-01T00:00:00+00:00",
                "finished_at": None,
                "error": None,
                "results": None,
                "progress_snapshot": None,
                "cancel_event": threading.Event(),
                "future": None,
            }
            # Simulate queued future via a dummy cancellable object
            class _FakeFuture:
                def cancel(self):
                    return True
            runner._runs["pending_test"]["future"] = _FakeFuture()

        cancel_pending = client.post("/backtesting/runs/pending_test/cancel")
        assert cancel_pending.status_code == 200
        assert cancel_pending.json()["status"] == "CANCELLED"
        assert client.get("/backtesting/runs/pending_test/progress").json()["status"] == "CANCELLED"

        # 4. Run to completion and verify cancelling COMPLETED run returns 409
        strategy_ok = ScriptedTestStrategy()
        registry_ok = StrategyRegistry()
        registry_ok.register(strategy_ok)
        runner_ok = BacktestRunner(data_directory=tmp_path, registry=registry_ok)
        app.dependency_overrides[get_backtest_runner] = lambda: runner_ok
        try:
            r_done = client.post("/backtesting/runs", json=payload)
            done_id = r_done.json()["run_id"]
            deadline = time.perf_counter() + 5.0
            st = r_done.json()
            while st["status"] in ("PENDING", "RUNNING") and time.perf_counter() < deadline:
                st = client.get(f"/backtesting/runs/{done_id}").json()
                time.sleep(0.01)
            assert st["status"] == "COMPLETED"
            assert client.post(f"/backtesting/runs/{done_id}/cancel").status_code == 409
        finally:
            runner_ok.shutdown(wait=True)
    finally:
        release_run.set()
        app.dependency_overrides.clear()
        runner.shutdown(wait=True)
