
"use client";

import { useState } from "react";
import Sidebar from "../components/Sidebar";

const trades = [
  {
    id: "TRD-001",
    symbol: "Volatility 25 Index",
    direction: "BUY",
    strategy: "Multi-Timeframe SMC",
    entry: "3,050.50",
    exit: "3,062.50",
    stopLoss: "3,044.50",
    takeProfit: "3,062.50",
    profit: 12.00,
    result: "Win",
    date: "2026-12-05 10:35",
    duration: "18 min",
  },
  {
    id: "TRD-002",
    symbol: "Volatility 75 Index",
    direction: "SELL",
    strategy: "Trend Following",
    entry: "5,820.00",
    exit: "5,835.00",
    stopLoss: "5,835.00",
    takeProfit: "5,790.00",
    profit: -15.00,
    result: "Loss",
    date: "2026-12-05 09:20",
    duration: "12 min",
  },
  {
    id: "TRD-003",
    symbol: "Volatility 25 Index",
    direction: "BUY",
    strategy: "Multi-Timeframe SMC",
    entry: "3,040.00",
    exit: "3,040.00",
    stopLoss: "3,034.00",
    takeProfit: "3,052.00",
    profit: 0,
    result: "Breakeven",
    date: "2026-12-04 15:10",
    duration: "25 min",
  },
  {
    id: "TRD-004",
    symbol: "Volatility 100 Index",
    direction: "SELL",
    strategy: "Breakout Strategy",
    entry: "8,420.00",
    exit: "8,390.00",
    stopLoss: "8,440.00",
    takeProfit: "8,390.00",
    profit: 30.00,
    result: "Win",
    date: "2026-12-04 12:45",
    duration: "32 min",
  },
  {
    id: "TRD-005",
    symbol: "Volatility 50 Index",
    direction: "BUY",
    strategy: "Scalping Strategy",
    entry: "4,210.00",
    exit: "4,198.00",
    stopLoss: "4,198.00",
    takeProfit: "4,230.00",
    profit: -12.00,
    result: "Loss",
    date: "2026-12-03 11:05",
    duration: "8 min",
  },
];

const money = (value: number) =>
  `${value < 0 ? "-$" : "$"}${Math.abs(value).toFixed(2)}`;

export default function HistoryPage() {
  const [search, setSearch] = useState("");
  const [resultFilter, setResultFilter] = useState("All");
  const [directionFilter, setDirectionFilter] = useState("All");
  const [selectedTrade, setSelectedTrade] = useState<string | null>(null);

  const filteredTrades = trades.filter((trade) => {
    const matchesSearch =
      trade.symbol.toLowerCase().includes(search.toLowerCase()) ||
      trade.id.toLowerCase().includes(search.toLowerCase()) ||
      trade.strategy.toLowerCase().includes(search.toLowerCase());

    const matchesResult =
      resultFilter === "All" || trade.result === resultFilter;

    const matchesDirection =
      directionFilter === "All" || trade.direction === directionFilter;

    return matchesSearch && matchesResult && matchesDirection;
  });

  const totalProfit = trades.reduce((sum, trade) => sum + trade.profit, 0);
  const wins = trades.filter((trade) => trade.result === "Win").length;
  const losses = trades.filter((trade) => trade.result === "Loss").length;

  const selected = trades.find((trade) => trade.id === selectedTrade);

  return (
    <main className="min-h-screen bg-[#080d18] text-white">
      <Sidebar />

      <section className="min-h-screen lg:ml-[250px]">
        <header className="border-b border-white/[0.06] px-6 py-6 lg:px-10">
          <p className="text-sm text-gray-500">Trading activity</p>
          <h1 className="mt-1 text-2xl font-semibold">Trade History</h1>
          <p className="mt-2 text-sm text-gray-400">
            Review your executed trades and trading performance.
          </p>
        </header>

        <div className="space-y-6 p-6 lg:p-10">
          <div className="rounded-xl border border-amber-500/20 bg-amber-500/[0.06] p-4">
            <p className="text-sm font-medium text-amber-400">
              Demonstration data
            </p>
            <p className="mt-1 text-xs leading-5 text-gray-400">
              These are illustrative sample trades, not actual MT5 executions
              or verified trading results.
            </p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[
              {
                label: "Total sample trades",
                value: trades.length.toString(),
                color: "text-white",
              },
              {
                label: "Sample net P&L",
                value: money(totalProfit),
                color: totalProfit >= 0 ? "text-emerald-400" : "text-red-400",
              },
              {
                label: "Sample wins",
                value: wins.toString(),
                color: "text-emerald-400",
              },
              {
                label: "Sample losses",
                value: losses.toString(),
                color: "text-red-400",
              },
            ].map((stat) => (
              <div
                key={stat.label}
                className="rounded-xl border border-white/[0.08] bg-[#101827] p-5"
              >
                <p className="text-xs text-gray-500">{stat.label}</p>
                <p className={`mt-3 text-2xl font-semibold ${stat.color}`}>
                  {stat.value}
                </p>
              </div>
            ))}
          </div>

          <div className="rounded-2xl border border-white/[0.08] bg-[#101827] p-5 lg:p-6">
            <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
              <div>
                <h2 className="font-semibold">Executed trades</h2>
                <p className="mt-1 text-xs text-gray-500">
                  Search and filter your trade records.
                </p>
              </div>

              <div className="flex flex-col gap-3 sm:flex-row">
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search instrument or strategy..."
                  className="rounded-lg border border-white/[0.08] bg-[#0b1220] px-4 py-2.5 text-sm text-white outline-none placeholder:text-gray-600 focus:border-blue-500/50"
                />

                <select
                  value={resultFilter}
                  onChange={(event) => setResultFilter(event.target.value)}
                  className="rounded-lg border border-white/[0.08] bg-[#0b1220] px-3 py-2.5 text-sm text-gray-300 outline-none"
                >
                  <option value="All">All outcomes</option>
                  <option value="Win">Wins</option>
                  <option value="Loss">Losses</option>
                  <option value="Breakeven">Breakeven</option>
                </select>

                <select
                  value={directionFilter}
                  onChange={(event) => setDirectionFilter(event.target.value)}
                  className="rounded-lg border border-white/[0.08] bg-[#0b1220] px-3 py-2.5 text-sm text-gray-300 outline-none"
                >
                  <option value="All">All directions</option>
                  <option value="BUY">Buy</option>
                  <option value="SELL">Sell</option>
                </select>
              </div>
            </div>

            <div className="mt-6 overflow-x-auto">
              <table className="w-full min-w-[850px] text-left">
                <thead>
                  <tr className="border-b border-white/[0.07] text-xs text-gray-500">
                    <th className="px-3 py-4 font-medium">Trade ID</th>
                    <th className="px-3 py-4 font-medium">Instrument</th>
                    <th className="px-3 py-4 font-medium">Direction</th>
                    <th className="px-3 py-4 font-medium">Entry</th>
                    <th className="px-3 py-4 font-medium">Exit</th>
                    <th className="px-3 py-4 font-medium">P&L</th>
                    <th className="px-3 py-4 font-medium">Outcome</th>
                    <th className="px-3 py-4 font-medium">Details</th>
                  </tr>
                </thead>

                <tbody>
                  {filteredTrades.map((trade) => (
                    <tr
                      key={trade.id}
                      className="border-b border-white/[0.05] text-sm transition hover:bg-white/[0.02]"
                    >
                      <td className="px-3 py-4 text-gray-400">{trade.id}</td>
                      <td className="px-3 py-4 font-medium">
                        {trade.symbol}
                      </td>
                      <td className="px-3 py-4">
                        <span
                          className={
                            trade.direction === "BUY"
                              ? "text-emerald-400"
                              : "text-red-400"
                          }
                        >
                          {trade.direction}
                        </span>
                      </td>
                      <td className="px-3 py-4 text-gray-300">
                        {trade.entry}
                      </td>
                      <td className="px-3 py-4 text-gray-300">
                        {trade.exit}
                      </td>
                      <td
                        className={`px-3 py-4 font-medium ${
                          trade.profit > 0
                            ? "text-emerald-400"
                            : trade.profit < 0
                              ? "text-red-400"
                              : "text-gray-400"
                        }`}
                      >
                        {money(trade.profit)}
                      </td>
                      <td className="px-3 py-4">
                        <span
                          className={`rounded-full px-2.5 py-1 text-xs ${
                            trade.result === "Win"
                              ? "bg-emerald-500/10 text-emerald-400"
                              : trade.result === "Loss"
                                ? "bg-red-500/10 text-red-400"
                                : "bg-white/[0.07] text-gray-400"
                          }`}
                        >
                          {trade.result}
                        </span>
                      </td>
                      <td className="px-3 py-4">
                        <button
                          onClick={() => setSelectedTrade(trade.id)}
                          className="text-xs text-blue-400 hover:text-blue-300"
                        >
                          View details →
                        </button>
                      </td>
                    </tr>
                  ))}

                  {filteredTrades.length === 0 && (
                    <tr>
                      <td
                        colSpan={8}
                        className="px-3 py-12 text-center text-sm text-gray-500"
                      >
                        No trades match your filters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <p className="mt-4 text-xs text-gray-600">
              Showing {filteredTrades.length} of {trades.length} sample trades
            </p>
          </div>
        </div>
      </section>

      {/* Trade details drawer */}
      {selected && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm"
          onClick={() => setSelectedTrade(null)}
        >
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="Trade details"
            onClick={(event) => event.stopPropagation()}
            className="h-full w-full max-w-lg overflow-y-auto border-l border-white/[0.08] bg-[#101827] shadow-2xl"
          >
            {/* Drawer header */}
            <div className="sticky top-0 z-10 flex items-center justify-between border-b border-white/[0.08] bg-[#101827] px-6 py-6">
              <div>
                <p className="text-xs font-medium tracking-wider text-blue-400">
                  TRADE DETAILS
                </p>
                <h2 className="mt-1 text-lg font-semibold">{selected.id}</h2>
              </div>

              <button
                onClick={() => setSelectedTrade(null)}
                className="rounded-lg border border-white/[0.08] px-3 py-2 text-xs text-gray-400 transition hover:bg-white/[0.05] hover:text-white"
              >
                Close ✕
              </button>
            </div>

            {/* Drawer content */}
            <div className="space-y-6 p-6">
              <div className="rounded-xl border border-white/[0.08] bg-[#0b1220] p-5">
                <p className="text-xs text-gray-500">Instrument</p>
                <h3 className="mt-2 text-lg font-semibold">
                  {selected.symbol}
                </h3>

                <div className="mt-4 flex items-center justify-between">
                  <span
                    className={`text-sm font-medium ${
                      selected.direction === "BUY"
                        ? "text-emerald-400"
                        : "text-red-400"
                    }`}
                  >
                    {selected.direction}
                  </span>

                  <span
                    className={`rounded-full px-3 py-1 text-xs ${
                      selected.result === "Win"
                        ? "bg-emerald-500/10 text-emerald-400"
                        : selected.result === "Loss"
                          ? "bg-red-500/10 text-red-400"
                          : "bg-white/[0.07] text-gray-400"
                    }`}
                  >
                    {selected.result}
                  </span>
                </div>

                <div className="mt-5 border-t border-white/[0.07] pt-4">
                  <p className="text-xs text-gray-500">Profit / Loss</p>
                  <p
                    className={`mt-2 text-3xl font-semibold ${
                      selected.profit > 0
                        ? "text-emerald-400"
                        : selected.profit < 0
                          ? "text-red-400"
                          : "text-gray-300"
                    }`}
                  >
                    {money(selected.profit)}
                  </p>
                </div>
              </div>

              <div>
                <h3 className="mb-4 text-sm font-semibold text-white">
                  Trade information
                </h3>

                <div className="grid gap-4 sm:grid-cols-2">
                  {[
                    ["Strategy", selected.strategy],
                    ["Entry price", selected.entry],
                    ["Exit price", selected.exit],
                    ["Stop loss", selected.stopLoss],
                    ["Take profit", selected.takeProfit],
                    ["Duration", selected.duration],
                    ["Date", selected.date],
                    ["Outcome", selected.result],
                  ].map(([label, value]) => (
                    <div
                      key={label}
                      className="rounded-lg border border-white/[0.07] bg-white/[0.02] p-4"
                    >
                      <p className="text-xs text-gray-500">{label}</p>
                      <p className="mt-2 break-words text-sm font-medium text-gray-200">
                        {value}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </aside>
        </div>
      )}
    </main>
  );
}
