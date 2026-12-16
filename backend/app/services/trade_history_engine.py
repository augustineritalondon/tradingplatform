from __future__ import annotations

import math
import os
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

DB_PATH = Path(
    os.getenv(
        "TRADING_DB_PATH",
        str(Path(__file__).resolve().parents[2] / "data" / "execution.db"),
    )
)

_VOLUME_EPSILON = 1e-8
_PNL_EPSILON = 1e-9

SUPPORTED_DEAL_TYPES = {"BUY", "SELL", "OTHER"}
SUPPORTED_ENTRY_TYPES = {"IN", "OUT", "INOUT", "OUT_BY", "UNKNOWN"}
SUPPORTED_OUTCOMES = {"WIN", "LOSS", "BREAKEVEN"}


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def initialize_history_tables() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS mt5_deals (
                account_login INTEGER NOT NULL,
                account_server TEXT NOT NULL,
                deal_ticket INTEGER NOT NULL,
                position_id INTEGER NOT NULL,
                order_ticket INTEGER,
                symbol TEXT NOT NULL,
                deal_type TEXT NOT NULL,
                entry_type TEXT NOT NULL,
                volume REAL NOT NULL,
                price REAL NOT NULL,
                deal_time TEXT NOT NULL,
                deal_time_msc INTEGER NOT NULL,
                profit REAL NOT NULL,
                commission REAL NOT NULL,
                swap REAL NOT NULL,
                fee REAL NOT NULL,
                magic INTEGER,
                comment TEXT,
                raw_deal_type INTEGER,
                raw_entry_type INTEGER,
                ingested_at TEXT NOT NULL,
                PRIMARY KEY (account_login, account_server, deal_ticket)
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_mt5_deals_position
            ON mt5_deals(account_login, account_server, position_id, deal_time_msc, deal_ticket)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_mt5_deals_symbol_time
            ON mt5_deals(symbol, deal_time_msc)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS mt5_sync_state (
                account_login INTEGER NOT NULL,
                account_server TEXT NOT NULL,
                last_deal_time_msc INTEGER NOT NULL DEFAULT 0,
                last_deal_ticket INTEGER NOT NULL DEFAULT 0,
                last_sync_at TEXT NOT NULL,
                deals_ingested_total INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (account_login, account_server)
            )
            """
        )


initialize_history_tables()


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _parse_iso_to_msc(raw: Optional[str], end_of_day_if_date_only: bool = False) -> Optional[int]:
    if not raw or not raw.strip():
        return None
    text = raw.strip()
    date_only = len(text) == 10 and text[4] == "-" and text[7] == "-"
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if date_only and end_of_day_if_date_only:
        dt = dt.replace(hour=23, minute=59, second=59, microsecond=999000)
    return int(dt.timestamp() * 1000)


def _format_msc_iso(msc: int) -> str:
    return datetime.fromtimestamp(msc / 1000.0, tz=timezone.utc).isoformat()


def ingest_mt5_deals(
    account_login: int,
    account_server: str,
    deals: list[dict[str, Any]],
) -> dict[str, Any]:
    if not isinstance(account_login, int) or account_login <= 0:
        raise ValueError("account_login must be a positive integer")
    server = str(account_server or "").strip()
    if not server:
        raise ValueError("account_server must be a non-empty string")

    initialize_history_tables()
    now_iso = datetime.now(timezone.utc).isoformat()

    validated_rows: list[tuple[Any, ...]] = []
    max_msc = 0
    max_ticket = 0

    for idx, deal in enumerate(deals):
        deal_ticket = deal.get("deal_ticket")
        position_id = deal.get("position_id")
        symbol = str(deal.get("symbol") or "").strip()
        deal_type = str(deal.get("deal_type") or "OTHER").upper().strip()
        entry_type = str(deal.get("entry_type") or "UNKNOWN").upper().strip()
        volume = deal.get("volume")
        price = deal.get("price")
        deal_time_msc = deal.get("deal_time_msc")
        deal_time = str(deal.get("deal_time") or "").strip()
        profit = deal.get("profit", 0.0)
        commission = deal.get("commission", 0.0)
        swap = deal.get("swap", 0.0)
        fee = deal.get("fee", 0.0)
        order_ticket = deal.get("order_ticket")
        magic = deal.get("magic")
        comment = deal.get("comment")
        raw_deal_type = deal.get("raw_deal_type")
        raw_entry_type = deal.get("raw_entry_type")

        if not isinstance(deal_ticket, int) or isinstance(deal_ticket, bool) or deal_ticket <= 0:
            raise ValueError(f"Deal at index {idx} has invalid deal_ticket")
        if not isinstance(position_id, int) or isinstance(position_id, bool) or position_id < 0:
            raise ValueError(f"Deal {deal_ticket} has invalid position_id")
        if not symbol:
            raise ValueError(f"Deal {deal_ticket} has empty symbol")
        if deal_type not in SUPPORTED_DEAL_TYPES:
            deal_type = "OTHER"
        if entry_type not in SUPPORTED_ENTRY_TYPES:
            entry_type = "UNKNOWN"
        if not _is_finite_number(volume) or float(volume) <= 0:
            raise ValueError(f"Deal {deal_ticket} has invalid volume")
        if not _is_finite_number(price) or float(price) < 0:
            raise ValueError(f"Deal {deal_ticket} has invalid price")
        for field_name, val in (
            ("profit", profit),
            ("commission", commission),
            ("swap", swap),
            ("fee", fee),
        ):
            if not _is_finite_number(val):
                raise ValueError(f"Deal {deal_ticket} has non-finite {field_name}")

        if isinstance(deal_time_msc, int) and not isinstance(deal_time_msc, bool) and deal_time_msc > 0:
            resolved_msc = deal_time_msc
        elif deal_time:
            parsed_msc = _parse_iso_to_msc(deal_time)
            if parsed_msc is None or parsed_msc <= 0:
                raise ValueError(f"Deal {deal_ticket} has invalid deal_time")
            resolved_msc = parsed_msc
        else:
            raise ValueError(f"Deal {deal_ticket} requires deal_time_msc or deal_time")

        resolved_time = deal_time if deal_time else _format_msc_iso(resolved_msc)

        if resolved_msc > max_msc or (resolved_msc == max_msc and deal_ticket > max_ticket):
            max_msc = resolved_msc
            max_ticket = deal_ticket

        validated_rows.append(
            (
                account_login,
                server,
                deal_ticket,
                position_id,
                order_ticket if isinstance(order_ticket, int) else None,
                symbol,
                deal_type,
                entry_type,
                float(volume),
                float(price),
                resolved_time,
                resolved_msc,
                float(profit),
                float(commission),
                float(swap),
                float(fee),
                magic if isinstance(magic, int) else None,
                str(comment) if comment is not None else None,
                raw_deal_type if isinstance(raw_deal_type, int) else None,
                raw_entry_type if isinstance(raw_entry_type, int) else None,
                now_iso,
            )
        )

    inserted_count = 0
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        for row in validated_rows:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO mt5_deals (
                    account_login, account_server, deal_ticket, position_id,
                    order_ticket, symbol, deal_type, entry_type, volume, price,
                    deal_time, deal_time_msc, profit, commission, swap, fee,
                    magic, comment, raw_deal_type, raw_entry_type, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                row,
            )
            inserted_count += cursor.rowcount

        existing_sync = connection.execute(
            """
            SELECT last_deal_time_msc, last_deal_ticket, deals_ingested_total
            FROM mt5_sync_state
            WHERE account_login = ? AND account_server = ?
            """,
            (account_login, server),
        ).fetchone()

        prev_msc = int(existing_sync["last_deal_time_msc"]) if existing_sync else 0
        prev_ticket = int(existing_sync["last_deal_ticket"]) if existing_sync else 0
        prev_total = int(existing_sync["deals_ingested_total"]) if existing_sync else 0

        if max_msc > prev_msc or (max_msc == prev_msc and max_ticket > prev_ticket):
            new_msc, new_ticket = max_msc, max_ticket
        else:
            new_msc, new_ticket = prev_msc, prev_ticket

        connection.execute(
            """
            INSERT INTO mt5_sync_state (
                account_login, account_server, last_deal_time_msc,
                last_deal_ticket, last_sync_at, deals_ingested_total
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(account_login, account_server) DO UPDATE SET
                last_deal_time_msc = excluded.last_deal_time_msc,
                last_deal_ticket = excluded.last_deal_ticket,
                last_sync_at = excluded.last_sync_at,
                deals_ingested_total = mt5_sync_state.deals_ingested_total + ?
            """,
            (
                account_login,
                server,
                new_msc,
                new_ticket,
                now_iso,
                inserted_count,
                inserted_count,
            ),
        )

    duplicate_count = len(validated_rows) - inserted_count
    return {
        "success": True,
        "account_login": account_login,
        "account_server": server,
        "received_count": len(validated_rows),
        "inserted_count": inserted_count,
        "duplicate_count": duplicate_count,
        "last_deal_time_msc": new_msc,
        "last_deal_ticket": new_ticket,
        "last_sync_at": now_iso,
        "total_deals_synced": prev_total + inserted_count,
    }


def get_sync_watermark(
    account_login: Optional[int] = None,
    account_server: Optional[str] = None,
) -> dict[str, Any]:
    initialize_history_tables()
    with get_connection() as connection:
        if account_login is not None and account_server:
            row = connection.execute(
                """
                SELECT account_login, account_server, last_deal_time_msc,
                       last_deal_ticket, last_sync_at, deals_ingested_total
                FROM mt5_sync_state
                WHERE account_login = ? AND account_server = ?
                """,
                (account_login, account_server.strip()),
            ).fetchone()
        else:
            row = connection.execute(
                """
                SELECT account_login, account_server, last_deal_time_msc,
                       last_deal_ticket, last_sync_at, deals_ingested_total
                FROM mt5_sync_state
                ORDER BY last_sync_at DESC
                LIMIT 1
                """
            ).fetchone()

    if not row:
        return {
            "success": True,
            "last_deal_time_msc": 0,
            "last_deal_ticket": 0,
            "last_sync_at": None,
            "deals_ingested_total": 0,
        }

    return {
        "success": True,
        "account_login": row["account_login"],
        "account_server": row["account_server"],
        "last_deal_time_msc": row["last_deal_time_msc"],
        "last_deal_ticket": row["last_deal_ticket"],
        "last_sync_at": row["last_sync_at"],
        "deals_ingested_total": row["deals_ingested_total"],
    }


def _aggregate_all_positions(deal_rows: list[sqlite3.Row]) -> tuple[list[dict[str, Any]], int, int]:
    """
    Group raw MT5 deals by (account_login, account_server, position_id) and
    return (closed_trades, open_or_partial_count, unsupported_count).
    """
    grouped: dict[tuple[int, str, int], list[dict[str, Any]]] = defaultdict(list)
    for row in deal_rows:
        deal = dict(row)
        key = (int(deal["account_login"]), str(deal["account_server"]), int(deal["position_id"]))
        grouped[key].append(deal)

    closed_trades: list[dict[str, Any]] = []
    open_or_partial_count = 0
    unsupported_count = 0

    for (acct_login, acct_server, position_id), deals in grouped.items():
        if position_id <= 0:
            # Non-position balance/credit/charge deals are not closed trades
            unsupported_count += 1
            continue

        deals.sort(key=lambda d: (int(d["deal_time_msc"]), int(d["deal_ticket"])))

        has_unsupported = any(
            d["entry_type"] not in ("IN", "OUT") or d["deal_type"] not in ("BUY", "SELL")
            for d in deals
        )
        if has_unsupported:
            unsupported_count += 1
            continue

        in_deals = [d for d in deals if d["entry_type"] == "IN"]
        out_deals = [d for d in deals if d["entry_type"] == "OUT"]

        if not in_deals or not out_deals:
            open_or_partial_count += 1
            continue

        opened_volume = sum(float(d["volume"]) for d in in_deals)
        closed_volume = sum(float(d["volume"]) for d in out_deals)

        if opened_volume <= _VOLUME_EPSILON or closed_volume <= _VOLUME_EPSILON:
            unsupported_count += 1
            continue

        if abs(opened_volume - closed_volume) > _VOLUME_EPSILON:
            # Position is still open or only partially closed
            open_or_partial_count += 1
            continue

        direction = in_deals[0]["deal_type"]
        if any(d["deal_type"] != direction for d in in_deals):
            # Conflicting opening directions on same position_id
            unsupported_count += 1
            continue

        expected_exit_type = "SELL" if direction == "BUY" else "BUY"
        if any(d["deal_type"] != expected_exit_type for d in out_deals):
            unsupported_count += 1
            continue

        entry_price = sum(float(d["volume"]) * float(d["price"]) for d in in_deals) / opened_volume
        exit_price = sum(float(d["volume"]) * float(d["price"]) for d in out_deals) / closed_volume

        gross_profit = sum(float(d["profit"]) for d in deals)
        commission = sum(float(d["commission"]) for d in deals)
        swap = sum(float(d["swap"]) for d in deals)
        fee = sum(float(d["fee"]) for d in deals)
        net_profit = gross_profit + commission + swap + fee

        if net_profit > _PNL_EPSILON:
            outcome = "WIN"
        elif net_profit < -_PNL_EPSILON:
            outcome = "LOSS"
        else:
            outcome = "BREAKEVEN"

        open_msc = int(in_deals[0]["deal_time_msc"])
        close_msc = int(out_deals[-1]["deal_time_msc"])
        duration_seconds = max(0.0, (close_msc - open_msc) / 1000.0)

        magic = next((d["magic"] for d in deals if d["magic"] is not None), None)
        comments = [str(d["comment"]).strip() for d in deals if d["comment"] and str(d["comment"]).strip()]
        comment = comments[0] if comments else None

        closed_trades.append(
            {
                "trade_id": f"{acct_login}:{position_id}",
                "position_id": position_id,
                "account_login": acct_login,
                "account_server": acct_server,
                "symbol": in_deals[0]["symbol"],
                "direction": direction,
                "volume": round(closed_volume, 8),
                "entry_price": round(entry_price, 8),
                "exit_price": round(exit_price, 8),
                "gross_profit": round(gross_profit, 6),
                "commission": round(commission, 6),
                "swap": round(swap, 6),
                "fee": round(fee, 6),
                "net_profit": round(net_profit, 6),
                "outcome": outcome,
                "open_time": in_deals[0]["deal_time"],
                "close_time": out_deals[-1]["deal_time"],
                "open_time_msc": open_msc,
                "close_time_msc": close_msc,
                "duration_seconds": round(duration_seconds, 3),
                "deals_count": len(deals),
                "magic": magic,
                "comment": comment,
                "deals": [
                    {
                        "deal_ticket": d["deal_ticket"],
                        "order_ticket": d["order_ticket"],
                        "deal_type": d["deal_type"],
                        "entry_type": d["entry_type"],
                        "volume": d["volume"],
                        "price": d["price"],
                        "deal_time": d["deal_time"],
                        "deal_time_msc": d["deal_time_msc"],
                        "profit": d["profit"],
                        "commission": d["commission"],
                        "swap": d["swap"],
                        "fee": d["fee"],
                        "comment": d["comment"],
                    }
                    for d in deals
                ],
            }
        )

    closed_trades.sort(key=lambda t: (t["close_time_msc"], t["position_id"]), reverse=True)
    return closed_trades, open_or_partial_count, unsupported_count


def query_closed_trades(
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    symbol: Optional[str] = None,
    direction: Optional[str] = None,
    outcome: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    if page < 1:
        raise ValueError("page must be >= 1")
    if page_size < 1 or page_size > 200:
        raise ValueError("page_size must be between 1 and 200")

    start_msc = _parse_iso_to_msc(start_date, end_of_day_if_date_only=False)
    end_msc = _parse_iso_to_msc(end_date, end_of_day_if_date_only=True)
    if start_msc is not None and end_msc is not None and start_msc > end_msc:
        raise ValueError("start_date must be <= end_date")

    dir_filter = direction.upper().strip() if direction else None
    if dir_filter and dir_filter not in ("BUY", "SELL"):
        raise ValueError("direction must be BUY or SELL")

    outcome_filter = outcome.upper().strip() if outcome else None
    if outcome_filter and outcome_filter not in SUPPORTED_OUTCOMES:
        raise ValueError("outcome must be WIN, LOSS, or BREAKEVEN")

    symbol_filter = symbol.strip() if symbol and symbol.strip() else None
    search_filter = search.strip().lower() if search and search.strip() else None

    initialize_history_tables()
    with get_connection() as connection:
        deal_rows = connection.execute(
            """
            SELECT * FROM mt5_deals
            ORDER BY deal_time_msc ASC, deal_ticket ASC
            """
        ).fetchall()

    all_closed, open_or_partial_count, unsupported_count = _aggregate_all_positions(deal_rows)
    available_symbols = sorted({t["symbol"] for t in all_closed})

    filtered: list[dict[str, Any]] = []
    for trade in all_closed:
        if start_msc is not None and trade["close_time_msc"] < start_msc:
            continue
        if end_msc is not None and trade["close_time_msc"] > end_msc:
            continue
        if symbol_filter and trade["symbol"] != symbol_filter:
            continue
        if dir_filter and trade["direction"] != dir_filter:
            continue
        if outcome_filter and trade["outcome"] != outcome_filter:
            continue
        if search_filter:
            haystack = " ".join(
                [
                    str(trade["trade_id"]),
                    str(trade["position_id"]),
                    str(trade["symbol"]),
                    str(trade["comment"] or ""),
                    " ".join(str(d["deal_ticket"]) for d in trade["deals"]),
                ]
            ).lower()
            if search_filter not in haystack:
                continue
        filtered.append(trade)

    total_trades = len(filtered)
    winning_trades = sum(1 for t in filtered if t["outcome"] == "WIN")
    losing_trades = sum(1 for t in filtered if t["outcome"] == "LOSS")
    breakeven_trades = sum(1 for t in filtered if t["outcome"] == "BREAKEVEN")

    gross_profit_total = round(sum(t["gross_profit"] for t in filtered), 6)
    commission_total = round(sum(t["commission"] for t in filtered), 6)
    swap_total = round(sum(t["swap"] for t in filtered), 6)
    fee_total = round(sum(t["fee"] for t in filtered), 6)
    net_profit_total = round(sum(t["net_profit"] for t in filtered), 6)

    gross_wins = sum(t["net_profit"] for t in filtered if t["outcome"] == "WIN")
    gross_losses = abs(sum(t["net_profit"] for t in filtered if t["outcome"] == "LOSS"))
    win_rate = round((winning_trades / total_trades) * 100.0, 2) if total_trades > 0 else 0.0
    profit_factor = round(gross_wins / gross_losses, 4) if gross_losses > _PNL_EPSILON else None

    total_pages = max(1, math.ceil(total_trades / page_size)) if total_trades > 0 else 1
    offset = (page - 1) * page_size
    paginated_trades = filtered[offset : offset + page_size]

    watermark = get_sync_watermark()

    return {
        "success": True,
        "summary": {
            "total_trades": total_trades,
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "breakeven_trades": breakeven_trades,
            "win_rate": win_rate,
            "profit_factor": profit_factor,
            "gross_profit": gross_profit_total,
            "commission": commission_total,
            "swap": swap_total,
            "fee": fee_total,
            "net_profit": net_profit_total,
        },
        "trades": paginated_trades,
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total_items": total_trades,
            "total_pages": total_pages,
        },
        "sync_status": {
            "last_sync_at": watermark["last_sync_at"],
            "last_deal_time_msc": watermark["last_deal_time_msc"],
            "last_deal_ticket": watermark["last_deal_ticket"],
            "total_raw_deals": len(deal_rows),
            "closed_positions_count": len(all_closed),
            "open_or_partial_positions_count": open_or_partial_count,
            "unsupported_positions_count": unsupported_count,
            "available_symbols": available_symbols,
        },
    }
