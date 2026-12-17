"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Sidebar from "../components/Sidebar";
import { usePlatformPreferences } from "../components/PlatformPreferencesProvider";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const PAGE_SIZE = 25;

interface RawDealRecord {
  deal_ticket: number;
  order_ticket?: number | null;
  deal_type: string;
  entry_type: string;
  volume: number;
  price: number;
  deal_time: string;
  deal_time_msc: number;
  profit: number;
  commission: number;
  swap: number;
  fee: number;
  comment?: string | null;
}

interface ClosedTradeRecord {
  trade_id: string;
  position_id: number;
  account_login: number;
  account_server: string;
  symbol: string;
  direction: "BUY" | "SELL";
  volume: number;
  entry_price: number;
  exit_price: number;
  gross_profit: number;
  commission: number;
  swap: number;
  fee: number;
  net_profit: number;
  outcome: "WIN" | "LOSS" | "BREAKEVEN";
  open_time: string;
  close_time: string;
  open_time_msc: number;
  close_time_msc: number;
  duration_seconds: number;
  deals_count: number;
  magic?: number | null;
  comment?: string | null;
  deals: RawDealRecord[];
}

interface HistorySummary {
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  breakeven_trades: number;
  win_rate: number;
  profit_factor: number | null;
  gross_profit: number;
  commission: number;
  swap: number;
  fee: number;
  net_profit: number;
}

interface HistoryPagination {
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
}

interface SyncStatus {
  last_sync_at: string | null;
  last_deal_time_msc: number;
  last_deal_ticket: number;
  total_raw_deals: number;
  closed_positions_count: number;
  open_or_partial_positions_count: number;
  unsupported_positions_count: number;
  available_symbols: string[];
}

interface HistoryApiResponse {
  success: boolean;
  summary: HistorySummary;
  trades: ClosedTradeRecord[];
  pagination: HistoryPagination;
  sync_status: SyncStatus;
}

function formatMoney(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  const sign = value < 0 ? "-" : value > 0 ? "+" : "";
  return `${sign}$${Math.abs(value).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatPlainMoney(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  const sign = value < 0 ? "-" : "";
  return `${sign}$${Math.abs(value).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatPrice(val: number | null | undefined): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toFixed(5).replace(/\.?0+$/, (m) => (m.startsWith(".") ? ".00" : ""));
}

function formatDuration(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds)) return "—";
  const totalSec = Math.max(0, Math.round(seconds));
  if (totalSec < 60) return `${totalSec}s`;
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  if (mins < 60) return `${mins}m ${secs}s`;
  const hours = Math.floor(mins / 60);
  const remMins = mins % 60;
  if (hours < 24) return `${hours}h ${remMins}m`;
  const days = Math.floor(hours / 24);
  return `${days}d ${hours % 24}h`;
}

export default function HistoryPage() {
  const { formatDateTime } = usePlatformPreferences();
  const [startDate, setStartDate] = useState<string>("");
  const [endDate, setEndDate] = useState<string>("");
  const [symbolFilter, setSymbolFilter] = useState<string>("");
  const [directionFilter, setDirectionFilter] = useState<string>("");
  const [outcomeFilter, setOutcomeFilter] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [page, setPage] = useState<number>(1);

  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<HistoryApiResponse | null>(null);
  const [selectedTrade, setSelectedTrade] = useState<ClosedTradeRecord | null>(null);

  const requestGenRef = useRef<number>(0);
  const isMountedRef = useRef<boolean>(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const fetchHistory = useCallback(
    async (signal?: AbortSignal) => {
      const gen = ++requestGenRef.current;
      setIsLoading(true);
      setError(null);

      const params = new URLSearchParams();
      params.set("page", String(page));
      params.set("page_size", String(PAGE_SIZE));
      if (startDate) params.set("start_date", startDate);
      if (endDate) params.set("end_date", endDate);
      if (symbolFilter) params.set("symbol", symbolFilter);
      if (directionFilter) params.set("direction", directionFilter);
      if (outcomeFilter) params.set("outcome", outcomeFilter);
      if (search.trim()) params.set("search", search.trim());

      try {
        const res = await fetch(`${API_BASE_URL}/history/trades?${params.toString()}`, {
          signal,
        });
        const json = await res.json();
        if (!isMountedRef.current || signal?.aborted || gen !== requestGenRef.current) {
          return;
        }
        if (!res.ok) {
          setError(json?.detail || json?.message || `Failed to load trade history (HTTP ${res.status}).`);
          return;
        }
        setData(json as HistoryApiResponse);
      } catch (err) {
        if (signal?.aborted || !isMountedRef.current || gen !== requestGenRef.current) {
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load MT5 trade history.");
      } finally {
        if (isMountedRef.current && !signal?.aborted && gen === requestGenRef.current) {
          setIsLoading(false);
        }
      }
    },
    [page, startDate, endDate, symbolFilter, directionFilter, outcomeFilter, search]
  );

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetchHistory(controller.signal);
    }, 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [fetchHistory]);

  const handleResetFilters = () => {
    setStartDate("");
    setEndDate("");
    setSymbolFilter("");
    setDirectionFilter("");
    setOutcomeFilter("");
    setSearch("");
    setPage(1);
  };

  const summary = data?.summary;
  const trades = data?.trades ?? [];
  const pagination = data?.pagination;
  const syncStatus = data?.sync_status;
  const availableSymbols = syncStatus?.available_symbols ?? [];

  return (
    <div className="min-h-screen bg-[#0a101d] text-slate-100 flex">
      <Sidebar />

      <main className="flex-1 ml-[250px] p-6 lg:p-8 max-w-[1600px]">
        {/* Header */}
        <header className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 pb-6 border-b border-slate-800">
          <div>
            <div className="flex items-center gap-3 flex-wrap">
              <h1 className="text-2xl font-bold tracking-tight text-white">
                MT5 Trade History
              </h1>
              <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-300 border border-emerald-500/25">
                Actual Closed Positions
              </span>
            </div>
            <p className="text-sm text-slate-400 mt-1">
              Historical closed MT5 positions aggregated from synchronized account deals (separate
              from open positions, execution instructions, and backtesting).
            </p>
          </div>

          <button
            type="button"
            onClick={() => fetchHistory()}
            disabled={isLoading}
            className="px-4 py-2 rounded-lg text-xs font-semibold bg-blue-600 text-white hover:bg-blue-500 disabled:opacity-50 transition self-start lg:self-auto"
          >
            {isLoading ? "Refreshing..." : "Refresh History"}
          </button>
        </header>

        {/* Data Sync Status */}
        <section className="mt-5 rounded-xl border border-slate-800 bg-[#111827] px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-4 text-slate-300">
            <span>
              Sync Status:{" "}
              <strong className={syncStatus?.last_sync_at ? "text-emerald-300" : "text-amber-300"}>
                {syncStatus?.last_sync_at ? "Synchronized" : "Awaiting MT5 EA Sync"}
              </strong>
            </span>
            <span className="text-slate-400">
              Last Sync:{" "}
              <span className="text-slate-200">{formatDateTime(syncStatus?.last_sync_at)}</span>
            </span>
            <span className="text-slate-400">
              Raw Deals:{" "}
              <span className="text-slate-200 font-mono">{syncStatus?.total_raw_deals ?? 0}</span>
            </span>
            <span className="text-slate-400">
              Closed Positions:{" "}
              <span className="text-slate-200 font-mono">
                {syncStatus?.closed_positions_count ?? 0}
              </span>
            </span>
            {(syncStatus?.open_or_partial_positions_count ?? 0) > 0 && (
              <span className="text-amber-300">
                Open / Partial Excluded: {syncStatus?.open_or_partial_positions_count}
              </span>
            )}
          </div>
        </section>

        {error && (
          <div className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
            {error}
          </div>
        )}

        {/* Summary Cards */}
        <section className="mt-6 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
            <div className="text-xs text-slate-400">Total Closed Trades</div>
            <div className="text-xl font-bold font-mono text-white mt-1">
              {summary ? summary.total_trades : "—"}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
            <div className="text-xs text-slate-400">Net Realized P/L</div>
            <div
              className={`text-xl font-bold font-mono mt-1 ${
                !summary
                  ? "text-slate-400"
                  : summary.net_profit > 0
                  ? "text-emerald-300"
                  : summary.net_profit < 0
                  ? "text-rose-300"
                  : "text-white"
              }`}
            >
              {summary ? formatMoney(summary.net_profit) : "—"}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
            <div className="text-xs text-slate-400">Winning Trades</div>
            <div className="text-xl font-bold font-mono text-emerald-300 mt-1">
              {summary ? summary.winning_trades : "—"}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
            <div className="text-xs text-slate-400">Losing Trades</div>
            <div className="text-xl font-bold font-mono text-rose-300 mt-1">
              {summary ? summary.losing_trades : "—"}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
            <div className="text-xs text-slate-400">Win Rate</div>
            <div className="text-xl font-bold font-mono text-white mt-1">
              {summary ? `${summary.win_rate.toFixed(1)}%` : "—"}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
            <div className="text-xs text-slate-400">Profit Factor</div>
            <div className="text-xl font-bold font-mono text-white mt-1">
              {summary && summary.profit_factor !== null
                ? summary.profit_factor.toFixed(2)
                : "—"}
            </div>
          </div>
        </section>

        {/* Filters */}
        <section className="mt-6 rounded-xl border border-slate-800 bg-[#111827] p-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-3 items-end">
            <div>
              <label className="block text-xs text-slate-400 mb-1">From Date</label>
              <input
                type="date"
                value={startDate}
                onChange={(e) => {
                  setStartDate(e.target.value);
                  setPage(1);
                }}
                className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
              />
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">To Date</label>
              <input
                type="date"
                value={endDate}
                onChange={(e) => {
                  setEndDate(e.target.value);
                  setPage(1);
                }}
                className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
              />
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Symbol</label>
              <select
                value={symbolFilter}
                onChange={(e) => {
                  setSymbolFilter(e.target.value);
                  setPage(1);
                }}
                className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
              >
                <option value="">All Symbols</option>
                {availableSymbols.map((sym) => (
                  <option key={sym} value={sym}>
                    {sym}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Direction</label>
              <select
                value={directionFilter}
                onChange={(e) => {
                  setDirectionFilter(e.target.value);
                  setPage(1);
                }}
                className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
              >
                <option value="">All</option>
                <option value="BUY">BUY</option>
                <option value="SELL">SELL</option>
              </select>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Outcome</label>
              <select
                value={outcomeFilter}
                onChange={(e) => {
                  setOutcomeFilter(e.target.value);
                  setPage(1);
                }}
                className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
              >
                <option value="">All</option>
                <option value="WIN">Win</option>
                <option value="LOSS">Loss</option>
                <option value="BREAKEVEN">Breakeven</option>
              </select>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Search</label>
              <input
                type="text"
                placeholder="Position ID, symbol, deal..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
              />
            </div>

            <div>
              <button
                type="button"
                onClick={handleResetFilters}
                className="w-full rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-700 transition"
              >
                Reset Filters
              </button>
            </div>
          </div>
        </section>

        {/* Trade History Table */}
        <section className="mt-6 rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-4">
          {isLoading && trades.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-800 bg-[#0a101d] p-10 text-center text-sm text-slate-400">
              Loading MT5 trade history...
            </div>
          ) : trades.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-800 bg-[#0a101d] p-10 text-center space-y-1">
              <div className="text-sm font-medium text-slate-300">
                No closed MT5 trades found
              </div>
              <div className="text-xs text-slate-400">
                {syncStatus?.total_raw_deals === 0
                  ? "No MT5 deals have been synchronized yet. Ensure DerivTradingBridge.mq5 is running on your MT5 terminal."
                  : "No closed positions match the selected filters."}
              </div>
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-slate-400 uppercase tracking-wider">
                    <tr>
                      <th className="py-2.5 pr-3">Position ID</th>
                      <th className="py-2.5 pr-3">Symbol</th>
                      <th className="py-2.5 pr-3">Direction</th>
                      <th className="py-2.5 pr-3">Volume</th>
                      <th className="py-2.5 pr-3">Entry Price</th>
                      <th className="py-2.5 pr-3">Exit Price</th>
                      <th className="py-2.5 pr-3 text-right">Net P/L</th>
                      <th className="py-2.5 pr-3">Outcome</th>
                      <th className="py-2.5 pr-3">Opening Time</th>
                      <th className="py-2.5 text-right">Closing Time</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {trades.map((trade) => (
                      <tr
                        key={trade.trade_id}
                        onClick={() => setSelectedTrade(trade)}
                        className="text-slate-200 hover:bg-slate-900/60 cursor-pointer transition"
                      >
                        <td className="py-3 pr-3 font-mono text-blue-300">
                          #{trade.position_id}
                        </td>
                        <td className="py-3 pr-3 font-medium text-white">{trade.symbol}</td>
                        <td className="py-3 pr-3">
                          <span
                            className={`px-2 py-0.5 rounded text-[11px] font-semibold ${
                              trade.direction === "BUY"
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-rose-500/15 text-rose-300"
                            }`}
                          >
                            {trade.direction}
                          </span>
                        </td>
                        <td className="py-3 pr-3 font-mono">{trade.volume.toFixed(2)} lot</td>
                        <td className="py-3 pr-3 font-mono">{formatPrice(trade.entry_price)}</td>
                        <td className="py-3 pr-3 font-mono">{formatPrice(trade.exit_price)}</td>
                        <td
                          className={`py-3 pr-3 text-right font-mono font-semibold ${
                            trade.net_profit > 0
                              ? "text-emerald-300"
                              : trade.net_profit < 0
                              ? "text-rose-300"
                              : "text-slate-200"
                          }`}
                        >
                          {formatMoney(trade.net_profit)}
                        </td>
                        <td className="py-3 pr-3">
                          <span
                            className={`px-2 py-0.5 rounded text-[11px] font-semibold ${
                              trade.outcome === "WIN"
                                ? "bg-emerald-500/15 text-emerald-300"
                                : trade.outcome === "LOSS"
                                ? "bg-rose-500/15 text-rose-300"
                                : "bg-slate-800 text-slate-300"
                            }`}
                          >
                            {trade.outcome}
                          </span>
                        </td>
                        <td className="py-3 pr-3 text-slate-400 whitespace-nowrap">
                          {formatDateTime(trade.open_time)}
                        </td>
                        <td className="py-3 text-right text-slate-400 whitespace-nowrap">
                          {formatDateTime(trade.close_time)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Pagination */}
              {pagination && (
                <div className="flex items-center justify-between pt-3 border-t border-slate-800 text-xs text-slate-400">
                  <div>
                    Showing page <strong className="text-slate-200">{pagination.page}</strong> of{" "}
                    <strong className="text-slate-200">{pagination.total_pages}</strong> (
                    {pagination.total_items} closed trades)
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={pagination.page <= 1 || isLoading}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      className="px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-800 text-slate-200 hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed transition"
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      disabled={pagination.page >= pagination.total_pages || isLoading}
                      onClick={() => setPage((p) => p + 1)}
                      className="px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-800 text-slate-200 hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed transition"
                    >
                      Next
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </section>
      </main>

      {/* Trade Details Drawer */}
      {selectedTrade && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs">
          <div className="w-full max-w-xl bg-[#111827] border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5">
            <div className="flex items-start justify-between border-b border-slate-800 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-lg font-bold text-white">
                    Position #{selectedTrade.position_id}
                  </h2>
                  <span
                    className={`px-2 py-0.5 rounded text-xs font-semibold ${
                      selectedTrade.outcome === "WIN"
                        ? "bg-emerald-500/15 text-emerald-300"
                        : selectedTrade.outcome === "LOSS"
                        ? "bg-rose-500/15 text-rose-300"
                        : "bg-slate-800 text-slate-300"
                    }`}
                  >
                    {selectedTrade.outcome}
                  </span>
                </div>
                <p className="text-xs text-slate-400 mt-1">
                  {selectedTrade.symbol} · {selectedTrade.direction} · Account{" "}
                  {selectedTrade.account_login} ({selectedTrade.account_server})
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedTrade(null)}
                className="px-2.5 py-1 rounded-lg border border-slate-700 bg-slate-800 text-xs text-slate-300 hover:bg-slate-700"
              >
                Close
              </button>
            </div>

            {/* Execution & Timing Summary */}
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-slate-400">Confirmed MT5 Volume</div>
                <div className="text-sm font-mono text-white mt-0.5">
                  {selectedTrade.volume.toFixed(2)} lot
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-slate-400">Duration</div>
                <div className="text-sm font-mono text-white mt-0.5">
                  {formatDuration(selectedTrade.duration_seconds)}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-slate-400">Weighted Entry Price</div>
                <div className="text-sm font-mono text-white mt-0.5">
                  {formatPrice(selectedTrade.entry_price)}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-slate-400">Weighted Exit Price</div>
                <div className="text-sm font-mono text-white mt-0.5">
                  {formatPrice(selectedTrade.exit_price)}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-slate-400">Opened</div>
                <div className="text-xs text-slate-200 mt-0.5">
                  {formatDateTime(selectedTrade.open_time)}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-slate-400">Closed</div>
                <div className="text-xs text-slate-200 mt-0.5">
                  {formatDateTime(selectedTrade.close_time)}
                </div>
              </div>
            </div>

            {/* Cost & P/L Breakdown */}
            <div className="rounded-xl border border-slate-800 bg-[#0a101d] p-4 space-y-2 text-xs">
              <div className="text-xs font-semibold text-slate-300 uppercase tracking-wider mb-2">
                P/L &amp; Cost Breakdown
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Gross P/L</span>
                <span className="font-mono text-white">
                  {formatMoney(selectedTrade.gross_profit)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Commission</span>
                <span className="font-mono text-slate-200">
                  {formatPlainMoney(selectedTrade.commission)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Swap</span>
                <span className="font-mono text-slate-200">
                  {formatPlainMoney(selectedTrade.swap)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Fees</span>
                <span className="font-mono text-slate-200">
                  {formatPlainMoney(selectedTrade.fee)}
                </span>
              </div>
              <div className="flex justify-between pt-2 border-t border-slate-800 font-semibold text-sm">
                <span className="text-slate-200">Net Realized P/L</span>
                <span
                  className={`font-mono ${
                    selectedTrade.net_profit > 0
                      ? "text-emerald-300"
                      : selectedTrade.net_profit < 0
                      ? "text-rose-300"
                      : "text-white"
                  }`}
                >
                  {formatMoney(selectedTrade.net_profit)}
                </span>
              </div>
            </div>

            {/* Metadata */}
            {(selectedTrade.magic !== null || selectedTrade.comment) && (
              <div className="rounded-xl border border-slate-800 bg-[#0a101d] p-4 text-xs space-y-1">
                {selectedTrade.magic !== null && (
                  <div className="text-slate-400">
                    Magic Number:{" "}
                    <span className="font-mono text-slate-200">{selectedTrade.magic}</span>
                  </div>
                )}
                {selectedTrade.comment && (
                  <div className="text-slate-400">
                    Comment: <span className="text-slate-200">{selectedTrade.comment}</span>
                  </div>
                )}
              </div>
            )}

            {/* Underlying MT5 Deals */}
            <div className="space-y-2">
              <div className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                Underlying MT5 Deals ({selectedTrade.deals.length})
              </div>
              <div className="overflow-x-auto rounded-lg border border-slate-800 bg-[#0a101d]">
                <table className="w-full text-left text-[11px]">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="p-2">Deal</th>
                      <th className="p-2">Entry</th>
                      <th className="p-2">Dir</th>
                      <th className="p-2">Vol</th>
                      <th className="p-2">Price</th>
                      <th className="p-2 text-right">Profit</th>
                      <th className="p-2 text-right">Comm/Fee</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {selectedTrade.deals.map((deal) => (
                      <tr key={deal.deal_ticket} className="text-slate-200">
                        <td className="p-2 font-mono">#{deal.deal_ticket}</td>
                        <td className="p-2">{deal.entry_type}</td>
                        <td className="p-2">{deal.deal_type}</td>
                        <td className="p-2 font-mono">{deal.volume.toFixed(2)} lot</td>
                        <td className="p-2 font-mono">{formatPrice(deal.price)}</td>
                        <td className="p-2 text-right font-mono">{formatMoney(deal.profit)}</td>
                        <td className="p-2 text-right font-mono">
                          {formatPlainMoney(deal.commission + deal.fee)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
