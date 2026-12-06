
"use client";

import { useState } from "react";
import Sidebar from "../components/Sidebar";

const instruments = [
  { name: "Volatility 10 Index", category: "Volatility", symbol: "V10" },
  { name: "Volatility 25 Index", category: "Volatility", symbol: "V25" },
  { name: "Volatility 50 Index", category: "Volatility", symbol: "V50" },
  { name: "Volatility 75 Index", category: "Volatility", symbol: "V75" },
  { name: "Volatility 100 Index", category: "Volatility", symbol: "V100" },
];

export default function MarketPage() {
  const [selected, setSelected] = useState<string[]>([
    "Volatility 25 Index",
  ]);
  const [activeInstrument, setActiveInstrument] = useState(
    "Volatility 25 Index",
  );
  const [timeframe, setTimeframe] = useState("M15");

  function toggleInstrument(name: string) {
    setSelected((current) => {
      if (current.includes(name)) {
        const next = current.filter((item) => item !== name);

        if (activeInstrument === name && next.length > 0) {
          setActiveInstrument(next[0]);
        }

        return next;
      }

      return [...current, name];
    });
  }

  const activeName = selected.includes(activeInstrument)
    ? activeInstrument
    : selected[0] ?? "No instrument selected";

  return (
    <main className="min-h-screen bg-[#090e19] text-slate-100">
      <Sidebar />

      <section className="lg:ml-[250px]">
        <header className="sticky top-0 z-10 flex h-[76px] items-center justify-between border-b border-white/[0.07] bg-[#090e19]/95 px-5 backdrop-blur-xl md:px-8">
          <div>
            <p className="text-xs text-slate-500">Workspace / Market</p>
            <h1 className="mt-1 text-lg font-semibold">Market</h1>
          </div>

          <div className="rounded-lg border border-amber-400/20 bg-amber-400/[0.07] px-3 py-2 text-[10px] font-semibold tracking-wide text-amber-400">
            DEMO PREVIEW
          </div>
        </header>

        <div className="space-y-7 p-5 md:p-8">
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">
              Market Watch
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Select the synthetic indices you want the trading platform to
              monitor.
            </p>
          </div>

          <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="font-semibold">Available Instruments</h3>
                <p className="mt-1 text-xs text-slate-500">
                  Choose one or multiple instruments.
                </p>
              </div>

              <span className="rounded-md bg-blue-500/10 px-3 py-1.5 text-xs text-blue-400">
                {selected.length} selected
              </span>
            </div>

            <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {instruments.map((instrument) => {
                const isSelected = selected.includes(instrument.name);

                return (
                  <button
                    key={instrument.name}
                    onClick={() => toggleInstrument(instrument.name)}
                    className={`rounded-lg border p-4 text-left transition ${
                      isSelected
                        ? "border-blue-400/40 bg-blue-500/[0.08]"
                        : "border-white/[0.07] bg-[#0c1422] hover:border-white/20"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-slate-400">
                        {instrument.symbol}
                      </span>

                      <span
                        className={`flex h-5 w-5 items-center justify-center rounded border text-xs ${
                          isSelected
                            ? "border-blue-400 bg-blue-500 text-white"
                            : "border-slate-600 text-transparent"
                        }`}
                      >
                        ✓
                      </span>
                    </div>

                    <p className="mt-4 text-sm font-medium">
                      {instrument.name}
                    </p>
                    <p className="mt-1 text-xs text-slate-500">
                      {instrument.category} market
                    </p>

                    <p
                      className={`mt-4 text-[10px] font-medium ${
                        isSelected ? "text-blue-400" : "text-slate-500"
                      }`}
                    >
                      {isSelected ? "SELECTED FOR MONITORING" : "NOT SELECTED"}
                    </p>
                  </button>
                );
              })}
            </div>

            <div className="mt-5 rounded-lg border border-white/[0.06] bg-[#0c1422] p-4">
              <p className="text-xs font-medium text-slate-300">
                Selected instruments
              </p>

              {selected.length > 0 ? (
                <div className="mt-3 flex flex-wrap gap-2">
                  {selected.map((name) => (
                    <span
                      key={name}
                      className="rounded-md border border-blue-400/20 bg-blue-500/10 px-3 py-2 text-xs text-blue-300"
                    >
                      {name}
                    </span>
                  ))}
                </div>
              ) : (
                <p className="mt-2 text-xs text-slate-500">
                  No instruments selected. Choose an instrument above.
                </p>
              )}
            </div>
          </div>

          <div className="grid gap-5 xl:grid-cols-[1.7fr_1fr]">
            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="font-semibold">Price Chart</h3>
                  <p className="mt-1 text-xs text-slate-500">
                    {activeName}
                  </p>
                </div>

                <select
                  value={timeframe}
                  onChange={(event) => setTimeframe(event.target.value)}
                  className="rounded-lg border border-white/[0.1] bg-[#0c1422] px-3 py-2 text-xs text-slate-300 outline-none"
                >
                  {["M1", "M5", "M15", "H1", "H4"].map((period) => (
                    <option key={period} value={period}>
                      {period}
                    </option>
                  ))}
                </select>
              </div>

              <div className="mt-5 flex h-[280px] items-center justify-center rounded-lg border border-dashed border-white/[0.10] bg-[#0c1422]">
                <div className="text-center">
                  <div className="mb-3 text-3xl text-slate-600">⌁</div>
                  <p className="text-sm text-slate-400">
                    Historical and live chart
                  </p>
                  <p className="mt-1 text-xs text-slate-600">
                    MT5 market data integration pending
                  </p>
                </div>
              </div>

              <p className="mt-4 text-xs text-slate-500">
                Timeframe:{" "}
                <strong className="text-slate-300">{timeframe}</strong>
              </p>
            </div>

            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <h3 className="font-semibold">Instrument Details</h3>
              <p className="mt-1 text-xs text-slate-500">
                Selected market information
              </p>

              <div className="mt-5 space-y-4">
                <div className="border-b border-white/[0.06] pb-3">
                  <p className="text-xs text-slate-500">Active instrument</p>
                  <p className="mt-1 text-sm font-medium">{activeName}</p>
                </div>

                <div className="border-b border-white/[0.06] pb-3">
                  <p className="text-xs text-slate-500">Selected instruments</p>
                  <p className="mt-1 text-sm font-medium">{selected.length}</p>
                </div>

                <div className="border-b border-white/[0.06] pb-3">
                  <p className="text-xs text-slate-500">Market price</p>
                  <p className="mt-1 text-sm font-medium">Awaiting MT5 data</p>
                </div>

                <div className="border-b border-white/[0.06] pb-3">
                  <p className="text-xs text-slate-500">Market connection</p>
                  <p className="mt-1 text-sm text-amber-400">
                    Not connected
                  </p>
                </div>

                <div>
                  <p className="text-xs text-slate-500">Trading status</p>
                  <p className="mt-1 text-sm text-slate-400">
                    Configuration only
                  </p>
                </div>
              </div>
            </div>
          </div>

          <footer className="border-t border-white/[0.07] pt-5 text-[11px] text-slate-600">
            Deriv Trading Platform · Market configuration preview
          </footer>
        </div>
      </section>
    </main>
  );
}
