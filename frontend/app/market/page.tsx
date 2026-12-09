
"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Sidebar from "../components/Sidebar";
import MarketChart from "./MarketChart";

const API_URL = "http://127.0.0.1:8000";
const TIMEFRAMES = ["M1", "M5", "M15", "H1", "H4"];

type Candle = {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume: number;
  spread: number;
};

type CandleSet = {
  symbol: string;
  timeframe: string;
  count: number;
  candles: Candle[];
};

type MarketTick = {
  bid: number;
  ask: number;
  last?: number | null;
  timestamp: string;
};

type Instrument = {
  name: string;
  category: string;
};

function formatPrice(value: number | null | undefined) {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }

  return value.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 3,
  });
}

function getCategory(name: string) {
  if (name.toLowerCase().includes("volatility")) return "Volatility";
  if (name.toLowerCase().includes("boom")) return "Boom";
  if (name.toLowerCase().includes("crash")) return "Crash";
  if (name.toLowerCase().includes("jump")) return "Jump";
  if (name.toLowerCase().includes("step")) return "Step";
  if (name.toLowerCase().includes("range")) return "Range";
  return "Synthetic";
}


export default function MarketPage() {
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [activeInstrument, setActiveInstrument] = useState(
    "Volatility 25 Index",
  );
  const [timeframe, setTimeframe] = useState("M15");

  const [candleSets, setCandleSets] = useState<Record<string, CandleSet>>({});
  const [tick, setTick] = useState<MarketTick | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);

  const loadMarketData = useCallback(async () => {
    try {
      const response = await fetch(`${API_URL}/market/candles`, {
        cache: "no-store",
      });

      if (!response.ok) {
        throw new Error(`Market API returned HTTP ${response.status}`);
      }

      const result = await response.json();

      if (!result.success || !result.data) {
        throw new Error("The backend did not return market candle data.");
      }

      const nextSets: Record<string, CandleSet> = result.data;
      const discoveredInstruments = Array.from(
        new Set(
          Object.values(nextSets)
            .filter((set) => set.candles?.length)
            .map((set) => set.symbol),
        ),
      ).map((name) => ({
        name,
        category: getCategory(name),
      }));

      setCandleSets(nextSets);
      setInstruments(discoveredInstruments);

      setSelected((current) => {
        if (current.length) {
          const stillAvailable = current.filter((name) =>
            discoveredInstruments.some((instrument) => instrument.name === name),
          );

          if (stillAvailable.length) return stillAvailable;
        }

        const defaultInstrument = discoveredInstruments.find(
          (instrument) => instrument.name === "Volatility 25 Index",
        );

        return defaultInstrument
          ? [defaultInstrument.name]
          : discoveredInstruments.slice(0, 1).map((item) => item.name);
      });

      setError("");
      setLastUpdated(new Date().toLocaleTimeString());
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to load market data.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadMarketData();

    const interval = window.setInterval(loadMarketData, 5000);

    return () => window.clearInterval(interval);
  }, [loadMarketData]);

  const activeName = selected.includes(activeInstrument)
    ? activeInstrument
    : selected[0] ?? "No instrument selected";

  const activeCandles = useMemo(() => {
    return candleSets[`${activeName}:${timeframe}`]?.candles ?? [];
  }, [candleSets, activeName, timeframe]);

  useEffect(() => {
    if (!activeName || activeName === "No instrument selected") {
      setTick(null);
      return;
    }

    let cancelled = false;

    async function loadTick() {
      try {
        const response = await fetch(
          `${API_URL}/market/tick/${encodeURIComponent(activeName)}`,
          { cache: "no-store" },
        );

        if (!response.ok) return;

        const result = await response.json();

        if (!cancelled && result.success && result.data) {
          setTick(result.data);
        } else if (!cancelled) {
          setTick(null);
        }
      } catch {
        if (!cancelled) setTick(null);
      }
    }

    loadTick();
    const interval = window.setInterval(loadTick, 5000);

    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [activeName]);

  function toggleInstrument(name: string) {
    setSelected((current) => {
      if (current.includes(name)) {
        const next = current.filter((item) => item !== name);

        if (activeInstrument === name && next.length > 0) {
          setActiveInstrument(next[0]);
        }

        return next;
      }

      if (current.length === 0) setActiveInstrument(name);

      return [...current, name];
    });
  }

  const latestCandle = activeCandles[activeCandles.length - 1];
  const marketPrice =
    tick?.last && tick.last > 0
      ? tick.last
      : tick?.bid && tick.bid > 0
        ? tick.bid
        : latestCandle?.close ?? null;

  const marketPriceLabel =
    tick?.last && tick.last > 0
      ? "Latest MT5 price"
      : tick?.bid && tick.bid > 0
        ? "Live MT5 bid price"
        : "Latest candle close";

  const marketConnected = Boolean(tick || latestCandle);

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
            DEMO MODE
          </div>
        </header>

        <div className="space-y-7 p-5 md:p-8">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight">
                Market Watch
              </h2>
              <p className="mt-1 text-sm text-slate-500">
                Monitor the synthetic indices received from your MT5 terminal.
              </p>
            </div>

            <div className="text-right">
              <p className="text-xs text-slate-500">Last updated</p>
              <p className="mt-1 text-xs text-slate-300">
                {lastUpdated ?? "Waiting for data"}
              </p>
            </div>
          </div>

          {error && (
            <div className="rounded-lg border border-rose-400/20 bg-rose-500/[0.07] p-4 text-sm text-rose-300">
              {error}
              <button
                onClick={loadMarketData}
                className="ml-3 font-semibold underline"
              >
                Retry
              </button>
            </div>
          )}

          <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="font-semibold">Available Instruments</h3>
                <p className="mt-1 text-xs text-slate-500">
                  Instruments are discovered from the MT5 market data received
                  by your backend.
                </p>
              </div>

              <span className="rounded-md bg-blue-500/10 px-3 py-1.5 text-xs text-blue-400">
                {selected.length} selected
              </span>
            </div>

            {loading ? (
              <div className="mt-5 rounded-lg border border-white/[0.06] bg-[#0c1422] p-8 text-center text-sm text-slate-500">
                Loading instruments from MT5...
              </div>
            ) : instruments.length === 0 ? (
              <div className="mt-5 rounded-lg border border-white/[0.06] bg-[#0c1422] p-8 text-center text-sm text-slate-500">
                No instruments have sent candle data yet. Check that MT5 and
                the trading bridge are running.
              </div>
            ) : (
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
                          {instrument.category.toUpperCase()}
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
            )}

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
                  <p className="mt-1 text-xs text-slate-500">{activeName}</p>
                </div>

                <select
                  value={timeframe}
                  onChange={(event) => setTimeframe(event.target.value)}
                  className="rounded-lg border border-white/[0.1] bg-[#0c1422] px-3 py-2 text-xs text-slate-300 outline-none"
                >
                  {TIMEFRAMES.map((period) => (
                    <option key={period} value={period}>
                      {period}
                    </option>
                  ))}
                </select>
              </div>

              <div className="mt-5">
                <MarketChart
                  key={`${activeName}:${timeframe}`}
                  candles={activeCandles}
                  marketPrice={marketPrice}
                />
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                <span>
                  Timeframe:{" "}
                  <strong className="text-slate-300">{timeframe}</strong>
                </span>
                <span>
                  {activeCandles.length} candles loaded
                </span>
              </div>
            </div>

            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <h3 className="font-semibold">Instrument Details</h3>
              <p className="mt-1 text-xs text-slate-500">
                Live market information from MT5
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
                  <p className="mt-1 text-lg font-semibold tabular-nums">
                    {formatPrice(marketPrice)}
                  </p>
                  <p className="mt-1 text-[10px] text-slate-500">
                    {marketPriceLabel}
                  </p>
                </div>

                <div className="border-b border-white/[0.06] pb-3">
                  <p className="text-xs text-slate-500">Bid / Ask</p>
                  <p className="mt-1 text-sm font-medium tabular-nums">
                    {tick
                      ? `${formatPrice(tick.bid)} / ${formatPrice(tick.ask)}`
                      : "Waiting for tick data"}
                  </p>
                </div>

                <div className="border-b border-white/[0.06] pb-3">
                  <p className="text-xs text-slate-500">Market connection</p>
                  <p
                    className={`mt-1 text-sm ${
                      marketConnected ? "text-emerald-400" : "text-amber-400"
                    }`}
                  >
                    {tick
                      ? "Live tick received"
                      : latestCandle
                        ? "Candle data received"
                        : "Waiting for MT5 data"}
                  </p>
                </div>

                <div>
                  <p className="text-xs text-slate-500">Trading status</p>
                  <p className="mt-1 text-sm text-slate-400">
                    Monitoring only — no orders placed from this page
                  </p>
                </div>
              </div>
            </div>
          </div>

          <footer className="border-t border-white/[0.07] pt-5 text-[11px] text-slate-600">
            Deriv Trading Platform · MT5 market data
          </footer>
        </div>
      </section>
    </main>
  );
}
