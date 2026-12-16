from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import trade_history_engine


@pytest.fixture()
def isolated_history_db(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_history.db"
        monkeypatch.setattr(trade_history_engine, "DB_PATH", db_path)
        trade_history_engine.initialize_history_tables()
        yield db_path


def _make_deal(
    *,
    deal_ticket: int,
    position_id: int,
    symbol: str = "Volatility 25 Index",
    deal_type: str = "BUY",
    entry_type: str = "IN",
    volume: float = 1.0,
    price: float = 3000.0,
    deal_time: str = "2026-12-10T10:00:00+00:00",
    deal_time_msc: int = 1796896800000,
    profit: float = 0.0,
    commission: float = -0.5,
    swap: float = 0.0,
    fee: float = 0.0,
    magic: int = 20261205,
    comment: str = "SMC",
):
    return {
        "deal_ticket": deal_ticket,
        "position_id": position_id,
        "order_ticket": deal_ticket + 1000,
        "symbol": symbol,
        "deal_type": deal_type,
        "entry_type": entry_type,
        "volume": volume,
        "price": price,
        "deal_time": deal_time,
        "deal_time_msc": deal_time_msc,
        "profit": profit,
        "commission": commission,
        "swap": swap,
        "fee": fee,
        "magic": magic,
        "comment": comment,
    }


def test_empty_history(isolated_history_db):
    client = TestClient(app)
    res = client.get("/history/trades")
    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert body["trades"] == []
    assert body["summary"]["total_trades"] == 0
    assert body["summary"]["net_profit"] == 0.0
    assert body["summary"]["profit_factor"] is None
    assert body["pagination"]["total_items"] == 0
    assert body["sync_status"]["total_raw_deals"] == 0


def test_deal_ingestion_and_idempotency(isolated_history_db):
    client = TestClient(app)
    deals = [
        _make_deal(
            deal_ticket=101,
            position_id=5001,
            deal_type="BUY",
            entry_type="IN",
            volume=1.0,
            price=3000.0,
            deal_time="2026-12-10T10:00:00+00:00",
            deal_time_msc=1796896800000,
            profit=0.0,
            commission=-1.0,
        ),
        _make_deal(
            deal_ticket=102,
            position_id=5001,
            deal_type="SELL",
            entry_type="OUT",
            volume=1.0,
            price=3015.0,
            deal_time="2026-12-10T10:15:00+00:00",
            deal_time_msc=1796897700000,
            profit=15.0,
            commission=-1.0,
            swap=-0.25,
            fee=-0.10,
        ),
    ]

    first = client.post(
        "/history/deals/sync",
        json={"account_login": 123456, "account_server": "Deriv-Demo", "deals": deals},
    )
    assert first.status_code == 200
    assert first.json()["inserted_count"] == 2
    assert first.json()["duplicate_count"] == 0

    # Re-sending identical deals for the same account/server must be idempotent
    second = client.post(
        "/history/deals/sync",
        json={"account_login": 123456, "account_server": "Deriv-Demo", "deals": deals},
    )
    assert second.status_code == 200
    assert second.json()["inserted_count"] == 0
    assert second.json()["duplicate_count"] == 2

    # Same deal tickets on a different account_server are stored separately
    other_server = client.post(
        "/history/deals/sync",
        json={"account_login": 123456, "account_server": "Deriv-Demo-2", "deals": deals},
    )
    assert other_server.status_code == 200
    assert other_server.json()["inserted_count"] == 2


def test_incremental_sync_and_watermark(isolated_history_db):
    client = TestClient(app)

    wm0 = client.get(
        "/history/deals/watermark",
        params={"account_login": 999, "account_server": "Deriv-Demo"},
    )
    assert wm0.status_code == 200
    assert wm0.json()["last_deal_time_msc"] == 0

    batch1 = [
        _make_deal(
            deal_ticket=1,
            position_id=10,
            deal_time="2026-12-10T08:00:00+00:00",
            deal_time_msc=1796889600000,
        )
    ]
    res1 = client.post(
        "/history/deals/sync",
        json={"account_login": 999, "account_server": "Deriv-Demo", "deals": batch1},
    )
    assert res1.status_code == 200
    assert res1.json()["last_deal_time_msc"] == 1796889600000

    # Overlap batch includes ticket 1 again plus a newer deal ticket 2
    batch2 = [
        batch1[0],
        _make_deal(
            deal_ticket=2,
            position_id=10,
            deal_type="SELL",
            entry_type="OUT",
            price=3010.0,
            deal_time="2026-12-10T08:05:00+00:00",
            deal_time_msc=1796889900000,
            profit=10.0,
        ),
    ]
    res2 = client.post(
        "/history/deals/sync",
        json={"account_login": 999, "account_server": "Deriv-Demo", "deals": batch2},
    )
    assert res2.status_code == 200
    assert res2.json()["inserted_count"] == 1
    assert res2.json()["duplicate_count"] == 1
    assert res2.json()["last_deal_time_msc"] == 1796889900000

    wm1 = client.get(
        "/history/deals/watermark",
        params={"account_login": 999, "account_server": "Deriv-Demo"},
    )
    assert wm1.status_code == 200
    assert wm1.json()["last_deal_time_msc"] == 1796889900000
    assert wm1.json()["last_deal_ticket"] == 2


def test_partial_closes_and_multiple_entries_exits(isolated_history_db):
    client = TestClient(app)

    # Position 7001: partial close only (IN 1.0, OUT 0.4) -> must NOT appear as closed yet
    partial_deals = [
        _make_deal(
            deal_ticket=201,
            position_id=7001,
            deal_type="BUY",
            entry_type="IN",
            volume=1.0,
            price=100.0,
            deal_time="2026-12-10T09:00:00+00:00",
            deal_time_msc=1796893200000,
            profit=0.0,
            commission=-1.0,
        ),
        _make_deal(
            deal_ticket=202,
            position_id=7001,
            deal_type="SELL",
            entry_type="OUT",
            volume=0.4,
            price=105.0,
            deal_time="2026-12-10T09:10:00+00:00",
            deal_time_msc=1796893800000,
            profit=2.0,
            commission=-0.4,
        ),
    ]
    client.post(
        "/history/deals/sync",
        json={"account_login": 111, "account_server": "Deriv-Demo", "deals": partial_deals},
    )

    mid = client.get("/history/trades").json()
    assert mid["summary"]["total_trades"] == 0
    assert mid["sync_status"]["open_or_partial_positions_count"] == 1

    # Complete the close with OUT 0.6 @ 110.0
    client.post(
        "/history/deals/sync",
        json={
            "account_login": 111,
            "account_server": "Deriv-Demo",
            "deals": [
                _make_deal(
                    deal_ticket=203,
                    position_id=7001,
                    deal_type="SELL",
                    entry_type="OUT",
                    volume=0.6,
                    price=110.0,
                    deal_time="2026-12-10T09:20:00+00:00",
                    deal_time_msc=1796894400000,
                    profit=6.0,
                    commission=-0.6,
                    swap=-0.2,
                    fee=-0.1,
                )
            ],
        },
    )

    # Position 7002: multiple entries (0.5 @ 100, 0.5 @ 102) and multiple exits (0.4 @ 105, 0.6 @ 107)
    multi_deals = [
        _make_deal(
            deal_ticket=301,
            position_id=7002,
            deal_type="BUY",
            entry_type="IN",
            volume=0.5,
            price=100.0,
            deal_time="2026-12-10T11:00:00+00:00",
            deal_time_msc=1796900400000,
            profit=0.0,
            commission=-0.5,
        ),
        _make_deal(
            deal_ticket=302,
            position_id=7002,
            deal_type="BUY",
            entry_type="IN",
            volume=0.5,
            price=102.0,
            deal_time="2026-12-10T11:05:00+00:00",
            deal_time_msc=1796900700000,
            profit=0.0,
            commission=-0.5,
        ),
        _make_deal(
            deal_ticket=303,
            position_id=7002,
            deal_type="SELL",
            entry_type="OUT",
            volume=0.4,
            price=105.0,
            deal_time="2026-12-10T11:10:00+00:00",
            deal_time_msc=1796901000000,
            profit=1.6,
            commission=-0.4,
        ),
        _make_deal(
            deal_ticket=304,
            position_id=7002,
            deal_type="SELL",
            entry_type="OUT",
            volume=0.6,
            price=107.0,
            deal_time="2026-12-10T11:20:00+00:00",
            deal_time_msc=1796901600000,
            profit=3.6,
            commission=-0.6,
        ),
    ]
    client.post(
        "/history/deals/sync",
        json={"account_login": 111, "account_server": "Deriv-Demo", "deals": multi_deals},
    )

    res = client.get("/history/trades").json()
    assert res["summary"]["total_trades"] == 2
    assert res["sync_status"]["open_or_partial_positions_count"] == 0

    by_pos = {t["position_id"]: t for t in res["trades"]}
    t1 = by_pos[7001]
    assert t1["volume"] == pytest.approx(1.0)
    assert t1["entry_price"] == pytest.approx(100.0)
    # 0.4 * 105 + 0.6 * 110 = 42 + 66 = 108.0
    assert t1["exit_price"] == pytest.approx(108.0)
    assert t1["gross_profit"] == pytest.approx(8.0)
    assert t1["commission"] == pytest.approx(-2.0)
    assert t1["swap"] == pytest.approx(-0.2)
    assert t1["fee"] == pytest.approx(-0.1)
    assert t1["net_profit"] == pytest.approx(5.7)
    assert t1["duration_seconds"] == pytest.approx(1200.0)
    assert len(t1["deals"]) == 3

    t2 = by_pos[7002]
    assert t2["volume"] == pytest.approx(1.0)
    assert t2["entry_price"] == pytest.approx(101.0)
    assert t2["exit_price"] == pytest.approx(106.2)
    assert t2["gross_profit"] == pytest.approx(5.2)
    assert t2["commission"] == pytest.approx(-2.0)
    assert t2["net_profit"] == pytest.approx(3.2)


def test_unsupported_reversal_not_misclassified(isolated_history_db):
    client = TestClient(app)
    client.post(
        "/history/deals/sync",
        json={
            "account_login": 222,
            "account_server": "Deriv-Demo",
            "deals": [
                _make_deal(
                    deal_ticket=401,
                    position_id=8001,
                    deal_type="BUY",
                    entry_type="INOUT",
                    volume=1.0,
                    price=200.0,
                    deal_time="2026-12-10T12:00:00+00:00",
                    deal_time_msc=1796904000000,
                    profit=5.0,
                )
            ],
        },
    )
    res = client.get("/history/trades").json()
    assert res["summary"]["total_trades"] == 0
    assert res["sync_status"]["unsupported_positions_count"] == 1


def test_filtering_and_pagination(isolated_history_db):
    client = TestClient(app)

    # Create 3 closed trades across 2 symbols and 2 dates: 1 WIN, 1 LOSS, 1 BREAKEVEN
    deals = [
        # Pos 1: Vol 25, BUY, WIN (+9.0 net) on 2026-12-08
        _make_deal(
            deal_ticket=501,
            position_id=9001,
            symbol="Volatility 25 Index",
            deal_type="BUY",
            entry_type="IN",
            price=3000.0,
            deal_time="2026-12-08T10:00:00+00:00",
            deal_time_msc=1796724000000,
            commission=-0.5,
        ),
        _make_deal(
            deal_ticket=502,
            position_id=9001,
            symbol="Volatility 25 Index",
            deal_type="SELL",
            entry_type="OUT",
            price=3010.0,
            deal_time="2026-12-08T10:10:00+00:00",
            deal_time_msc=1796724600000,
            profit=10.0,
            commission=-0.5,
        ),
        # Pos 2: Vol 75, SELL, LOSS (-6.0 net) on 2026-12-09
        _make_deal(
            deal_ticket=503,
            position_id=9002,
            symbol="Volatility 75 Index",
            deal_type="SELL",
            entry_type="IN",
            price=5000.0,
            deal_time="2026-12-09T10:00:00+00:00",
            deal_time_msc=1796810400000,
            commission=-0.5,
        ),
        _make_deal(
            deal_ticket=504,
            position_id=9002,
            symbol="Volatility 75 Index",
            deal_type="BUY",
            entry_type="OUT",
            price=5005.0,
            deal_time="2026-12-09T10:10:00+00:00",
            deal_time_msc=1796811000000,
            profit=-5.0,
            commission=-0.5,
        ),
        # Pos 3: Vol 25, BUY, BREAKEVEN (0.0 net) on 2026-12-10
        _make_deal(
            deal_ticket=505,
            position_id=9003,
            symbol="Volatility 25 Index",
            deal_type="BUY",
            entry_type="IN",
            price=3020.0,
            deal_time="2026-12-10T10:00:00+00:00",
            deal_time_msc=1796896800000,
            commission=-0.5,
        ),
        _make_deal(
            deal_ticket=506,
            position_id=9003,
            symbol="Volatility 25 Index",
            deal_type="SELL",
            entry_type="OUT",
            price=3021.0,
            deal_time="2026-12-10T10:10:00+00:00",
            deal_time_msc=1796897400000,
            profit=1.0,
            commission=-0.5,
        ),
    ]
    client.post(
        "/history/deals/sync",
        json={"account_login": 333, "account_server": "Deriv-Demo", "deals": deals},
    )

    # All trades summary
    all_res = client.get("/history/trades").json()
    assert all_res["summary"]["total_trades"] == 3
    assert all_res["summary"]["winning_trades"] == 1
    assert all_res["summary"]["losing_trades"] == 1
    assert all_res["summary"]["breakeven_trades"] == 1
    assert all_res["summary"]["net_profit"] == pytest.approx(3.0)
    assert all_res["summary"]["profit_factor"] == pytest.approx(9.0 / 6.0)

    # Date filter
    date_res = client.get(
        "/history/trades",
        params={"start_date": "2026-12-09", "end_date": "2026-12-10"},
    ).json()
    assert date_res["summary"]["total_trades"] == 2
    assert {t["position_id"] for t in date_res["trades"]} == {9002, 9003}

    # Symbol + Outcome filter
    sym_res = client.get(
        "/history/trades",
        params={"symbol": "Volatility 25 Index", "outcome": "WIN"},
    ).json()
    assert sym_res["summary"]["total_trades"] == 1
    assert sym_res["trades"][0]["position_id"] == 9001

    # Search by position ID
    search_res = client.get("/history/trades", params={"search": "9002"}).json()
    assert search_res["summary"]["total_trades"] == 1
    assert search_res["trades"][0]["symbol"] == "Volatility 75 Index"

    # Pagination
    p1 = client.get("/history/trades", params={"page": 1, "page_size": 2}).json()
    p2 = client.get("/history/trades", params={"page": 2, "page_size": 2}).json()
    assert p1["pagination"]["total_pages"] == 2
    assert len(p1["trades"]) == 2
    assert len(p2["trades"]) == 1
    assert p1["trades"][0]["position_id"] == 9003
    assert p2["trades"][0]["position_id"] == 9001


def test_watermark_isolation_across_servers_and_reset_resync(isolated_history_db, monkeypatch):
    client = TestClient(app)

    # Same login on two different servers must have independent watermarks
    client.post(
        "/history/deals/sync",
        json={
            "account_login": 555,
            "account_server": "Deriv-Demo-A",
            "deals": [
                _make_deal(
                    deal_ticket=601,
                    position_id=9501,
                    deal_time="2026-12-10T10:00:00+00:00",
                    deal_time_msc=1796896800000,
                )
            ],
        },
    )

    wm_a = client.get(
        "/history/deals/watermark",
        params={"account_login": 555, "account_server": "Deriv-Demo-A"},
    ).json()
    wm_b = client.get(
        "/history/deals/watermark",
        params={"account_login": 555, "account_server": "Deriv-Demo-B"},
    ).json()

    assert wm_a["last_deal_time_msc"] == 1796896800000
    assert wm_b["last_deal_time_msc"] == 0

    # Simulate backend DB reset -> watermark endpoint returns 200 with last_deal_time_msc: 0
    with tempfile.TemporaryDirectory() as reset_dir:
        new_db = Path(reset_dir) / "reset_history.db"
        monkeypatch.setattr(trade_history_engine, "DB_PATH", new_db)
        trade_history_engine.initialize_history_tables()

        wm_reset = client.get(
            "/history/deals/watermark",
            params={"account_login": 555, "account_server": "Deriv-Demo-A"},
        )
        assert wm_reset.status_code == 200
        assert wm_reset.json()["last_deal_time_msc"] == 0

        # Full historical resync from 0 succeeds and remains idempotent
        full_deals = [
            _make_deal(
                deal_ticket=601,
                position_id=9501,
                deal_type="BUY",
                entry_type="IN",
                deal_time="2026-12-10T10:00:00+00:00",
                deal_time_msc=1796896800000,
            ),
            _make_deal(
                deal_ticket=602,
                position_id=9501,
                deal_type="SELL",
                entry_type="OUT",
                price=3010.0,
                deal_time="2026-12-10T10:05:00+00:00",
                deal_time_msc=1796897100000,
                profit=10.0,
            ),
        ]
        resync1 = client.post(
            "/history/deals/sync",
            json={"account_login": 555, "account_server": "Deriv-Demo-A", "deals": full_deals},
        ).json()
        assert resync1["inserted_count"] == 2

        resync2 = client.post(
            "/history/deals/sync",
            json={"account_login": 555, "account_server": "Deriv-Demo-A", "deals": full_deals},
        ).json()
        assert resync2["inserted_count"] == 0
        assert resync2["duplicate_count"] == 2


def test_mql5_init_failure_returns_before_history_select_or_upload():
    mq5_path = Path(__file__).resolve().parents[1] / "mt5-bridge" / "DerivTradingBridge.mq5"
    source = mq5_path.read_text(encoding="utf-8")

    sync_start = source.index("void SyncHistoricalDeals(const bool initializeFromBackend = false)")
    sync_end = source.index("datetime toTime = TimeCurrent() + 60;", sync_start)
    init_block = source[sync_start:sync_end]

    assert "if(FetchBackendHistoryWatermarkMsc(backendWatermarkMsc))" in init_block
    assert "else\n      {\n         Print(" in init_block
    assert "return;\n      }" in init_block
    # Confirm early return appears before HistorySelect()
    else_pos = init_block.index("else")
    return_pos = init_block.index("return;", else_pos)
    history_select_pos = source.index("HistorySelect(fromTime, toTime)", sync_start)
    assert sync_start + return_pos < history_select_pos
