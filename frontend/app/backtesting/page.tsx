
"use client";

import { useState } from "react";
import Sidebar from "../components/Sidebar";

export default function BacktestingPage() {
  const [symbol, setSymbol] = useState("Volatility 25 Index");
  const [strategy, setStrategy] = useState("Multi-Timeframe SMC");
  const [timeframe, setTimeframe] = useState("M15");
  const [startDate, setStartDate] = useState("2026-11-01");
  const [endDate, setEndDate] = useState("2026-12-06");
  const [balance, setBalance] = useState("10000");
  const [lotSize, setLotSize] = useState("0.1");

  return (
    <div className="min-h-screen bg-[#080d18] text-white">
      <Sidebar />

      <main className="min-h-screen lg:ml-[250px]">
        <div className="border-b border-white/[0.07] px-6 py-5 lg:px-8">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-semibold">Backtesting</h1>
              <p className="mt-1 text-sm text-gray-400">
                Test trading strategies against historical market data
              </p>
            </div>
            <span className="rounded-full border border-amber-500/20 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-400">
              Engine integration pending
            </span>
          </div>
        </div>

        <div className="space-y-6 p-6 lg:p-8">
          {/* Configuration */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
            <div className="mb-5">
              <h2 className="text-base font-semibold">Backtest Configuration</h2>
              <p className="mt-1 text-sm text-gray-400">
                Configure the market and trading parameters for your test.
              </p>
            </div>

            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <label className="mb-2 block text-sm text-gray-400">Instrument</label>
                <select
                  value={symbol}
                  onChange={(e) => setSymbol(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500"
                >
                  {[
                    "Volatility 10 Index",
                    "Volatility 25 Index",
                    "Volatility 50 Index",
                    "Volatility 75 Index",
                    "Volatility 100 Index",
                  ].map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-2 block text-sm text-gray-400">Strategy</label>
                <select
                  value={strategy}
                  onChange={(e) => setStrategy(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500"
                >
                  <option>Multi-Timeframe SMC</option>
                  <option>Trend Following</option>
                  <option>Breakout Strategy</option>
                  <option>Scalping Strategy</option>
                </select>
              </div>

              <div>
                <label className="mb-2 block text-sm text-gray-400">Execution timeframe</label>
                <select
                  value={timeframe}
                  onChange={(e) => setTimeframe(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500"
                >
                  {["M1", "M5", "M15", "H1", "H4"].map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-2 block text-sm text-gray-400">Start date</label>
                <input
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="mb-2 block text-sm text-gray-400">End date</label>
                <input
                  type="date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="mb-2 block text-sm text-gray-400">Starting balance ($)</label>
                <input
                  type="number"
                  min="1"
                  value={balance}
                  onChange={(e) => setBalance(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="mb-2 block text-sm text-gray-400">Lot size</label>
                <input
                  type="number"
                  min="0.01"
                  step="0.01"
                  value={lotSize}
                  onChange={(e) => setLotSize(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500"
                />
              </div>
            </div>

            <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-white/[0.07] pt-5">
              <p className="max-w-xl text-xs leading-5 text-gray-500">
                Backtests will use historical MT5 candles and the same strategy
                logic as the trading engine. Historical execution and cost
                modelling are not connected yet.
              </p>
              <button
                disabled
                className="cursor-not-allowed rounded-lg bg-blue-600/40 px-5 py-3 text-sm font-medium text-white/60"
                title="Backtesting engine integration is pending"
              >
                Run Backtest
              </button>
            </div>
          </section>

          {/* Performance summary */}
          <section>
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-base font-semibold">Performance Overview</h2>
              <span className="text-xs text-gray-500">No backtest results yet</span>
            </div>

            <div className="grid grid-cols-2 gap-4 xl:grid-cols-5">
              {[
                { label: "Net Profit", value: "—", note: "Awaiting results" },
                { label: "Win Rate", value: "—", note: "Awaiting results" },
                { label: "Profit Factor", value: "—", note: "Awaiting results" },
                { label: "Max Drawdown", value: "—", note: "Awaiting results" },
                { label: "Total Trades", value: "—", note: "Awaiting results" },
              ].map((item) => (
                <div
                  key={item.label}
                  className="rounded-xl border border-white/[0.07] bg-[#101827] p-5"
                >
                  <p className="text-sm text-gray-400">{item.label}</p>
                  <p className="mt-3 text-2xl font-semibold">{item.value}</p>
                  <p className="mt-2 text-xs text-gray-500">{item.note}</p>
                </div>
              ))}
            </div>
          </section>

          {/* Chart placeholder */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
            <div className="mb-5">
              <h2 className="font-semibold">Historical Performance Chart</h2>
              <p className="mt-1 text-sm text-gray-400">
                Equity curve and trade entries will appear here after a backtest.
              </p>
            </div>

            <div className="flex h-[280px] flex-col items-center justify-center rounded-lg border border-dashed border-white/10 bg-[#080d18]">
              <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-blue-500/10 text-blue-400">
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  className="h-6 w-6"
                >
                  <path d="M3 3v18h18" />
                  <path d="m7 14 4-4 4 3 6-7" />
                </svg>
              </div>
              <p className="text-sm font-medium text-gray-300">
                Historical chart integration pending
              </p>
              <p className="mt-1 text-xs text-gray-500">
                No historical performance data is being displayed.
              </p>
            </div>
          </section>

          {/* Trade results */}
          <section className="overflow-hidden rounded-xl border border-white/[0.07] bg-[#101827]">
            <div className="border-b border-white/[0.07] p-5">
              <h2 className="font-semibold">Backtest Trade Results</h2>
              <p className="mt-1 text-sm text-gray-400">
                Completed historical trades will be listed here.
              </p>
            </div>

            <div className="flex min-h-[180px] flex-col items-center justify-center px-5 text-center">
              <p className="text-sm font-medium text-gray-300">
                No backtest trades available
              </p>
              <p className="mt-1 max-w-md text-xs leading-5 text-gray-500">
                Once the backtesting engine is connected, this table will show
                each trade's entry, exit, stop loss, take profit, duration and
                outcome.
              </p>
            </div>
          </section>

          <p className="text-xs text-gray-600">
            Configuration preview: {symbol} · {strategy} · {timeframe} ·{" "}
            {startDate} to {endDate} · ${balance} starting balance · {lotSize} lots
          </p>
        </div>
      </main>
    </div>
  );
}
