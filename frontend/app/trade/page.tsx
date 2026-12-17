"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Sidebar from "../components/Sidebar";
import { usePlatformPreferences } from "../components/PlatformPreferencesProvider";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const DEFAULT_SYMBOL = "Volatility 25 Index";
const FRESHNESS_THRESHOLD_SECONDS = 15;

interface OpenPosition {
  ticket?: number | string;
  symbol?: string;
  type?: string | number;
  direction?: string;
  volume?: number;
  price_open?: number;
  open_price?: number;
  price_current?: number;
  current_price?: number;
  sl?: number;
  tp?: number;
  profit?: number;
  time?: string | number;
  open_time?: string | number;
  comment?: string;
}

interface AccountSnapshot {
  symbol?: string;
  balance?: number;
  equity?: number;
  free_margin?: number;
  margin?: number;
  currency?: string;
  account_mode?: number | string;
  trade_allowed?: boolean;
  daily_pnl?: number;
  trades_today?: number;
  open_positions?: OpenPosition[];
  timestamp?: string | number;
}

interface MarketTick {
  symbol?: string;
  bid?: number;
  ask?: number;
  last?: number;
  timestamp?: string | number;
}

interface ExecutionInstructionRecord {
  instruction_id?: string;
  id?: string | number;
  symbol?: string;
  direction?: string;
  action?: string;
  volume?: number;
  status?: string;
  created_at?: string;
  updated_at?: string;
  timestamp?: string;
  execution_result?: string | Record<string, unknown>;
  error_message?: string;
  message?: string;
}

function parseTimestampMs(raw: string | number | undefined | null): number | null {
  if (raw === undefined || raw === null || raw === "") return null;
  if (typeof raw === "number") {
    if (!Number.isFinite(raw)) return null;
    return raw < 1e12 ? raw * 1000 : raw;
  }
  const numeric = Number(raw);
  if (!Number.isNaN(numeric) && raw.trim() !== "") {
    return numeric < 1e12 ? numeric * 1000 : numeric;
  }
  const parsed = Date.parse(raw);
  return Number.isNaN(parsed) ? null : parsed;
}

function formatAgeSeconds(ms: number | null, nowMs: number | null): string {
  if (ms === null || nowMs === null) return "—";
  const diffSec = Math.max(0, Math.round((nowMs - ms) / 1000));
  if (diffSec < 60) return `${diffSec}s ago`;
  const mins = Math.floor(diffSec / 60);
  const secs = diffSec % 60;
  if (mins < 60) return `${mins}m ${secs}s ago`;
  const hours = Math.floor(mins / 60);
  return `${hours}h ${mins % 60}m ago`;
}

function formatNumber(val: unknown, decimals = 2): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function formatSignedCurrency(val: number | null, currency: string): string {
  if (val === null || !Number.isFinite(val)) return "—";
  const sign = val > 0 ? "+" : val < 0 ? "-" : "";
  return `${sign}${formatNumber(Math.abs(val))} ${currency}`;
}

function formatPrice(val: unknown): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toFixed(5).replace(/\.?0+$/, (m) => (m.startsWith(".") ? ".00" : ""));
}

function getAccountModeLabel(mode: number | string | undefined): {
  label: string;
  tone: "green" | "amber" | "red" | "slate";
} {
  if (mode === 0 || mode === "0" || String(mode).toUpperCase() === "DEMO") {
    return { label: "DEMO", tone: "green" };
  }
  if (mode === 1 || mode === "1" || String(mode).toUpperCase() === "CONTEST") {
    return { label: "CONTEST", tone: "amber" };
  }
  if (mode === 2 || mode === "2" || String(mode).toUpperCase() === "LIVE") {
    return { label: "LIVE", tone: "red" };
  }
  return { label: "UNAVAILABLE", tone: "slate" };
}

function normalizePositionDirection(pos: OpenPosition): string {
  if (pos.direction) return String(pos.direction).toUpperCase();
  if (pos.type === 0 || String(pos.type).toUpperCase() === "BUY") return "BUY";
  if (pos.type === 1 || String(pos.type).toUpperCase() === "SELL") return "SELL";
  return pos.type !== undefined ? String(pos.type) : "—";
}

function formatDetailValue(val: unknown): string {
  if (val === null || val === undefined || val === "") return "—";
  if (typeof val === "string" || typeof val === "number" || typeof val === "boolean") {
    return String(val);
  }
  if (typeof val === "object") {
    const obj = val as Record<string, unknown>;
    if (typeof obj.message === "string" && obj.message.trim() !== "") {
      return obj.mode ? `[${String(obj.mode)}] ${obj.message}` : obj.message;
    }
    if (typeof obj.reason === "string" && obj.reason.trim() !== "") {
      return obj.reason;
    }
    try {
      return JSON.stringify(obj);
    } catch {
      return "Details available";
    }
  }
  return String(val);
}

export default function TradePage() {
  const { refreshIntervalMs, formatDateTime } = usePlatformPreferences();
  const [selectedSymbol, setSelectedSymbol] = useState<string>(DEFAULT_SYMBOL);
  const [availableSymbols, setAvailableSymbols] = useState<string[]>([DEFAULT_SYMBOL]);
  const [isMonitoring, setIsMonitoring] = useState<boolean>(true);

  const [isInitialLoading, setIsInitialLoading] = useState<boolean>(true);
  const [lastUpdatedMs, setLastUpdatedMs] = useState<number | null>(null);
  const [nowMs, setNowMs] = useState<number | null>(null);

  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
  const [feedError, setFeedError] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<AccountSnapshot | null>(null);
  const [snapshotError, setSnapshotError] = useState<string | null>(null);
  const [tick, setTick] = useState<MarketTick | null>(null);
  const [tickError, setTickError] = useState<string | null>(null);
  const [executionHistory, setExecutionHistory] = useState<ExecutionInstructionRecord[]>([]);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const requestGenRef = useRef<number>(0);
  const isMountedRef = useRef<boolean>(true);

  useEffect(() => {
    isMountedRef.current = true;
    const initTimer = setTimeout(() => {
      setNowMs(Date.now());
    }, 0);
    const ticker = setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => {
      isMountedRef.current = false;
      clearTimeout(initTimer);
      clearInterval(ticker);
    };
  }, []);

  const fetchMonitoringFeeds = useCallback(
    async (symbol: string, signal: AbortSignal, gen: number) => {
      const encodedSymbol = encodeURIComponent(symbol);
      try {
        const [healthRes, ticksRes, tickRes, snapRes, historyRes] = await Promise.allSettled([
          fetch(`${API_BASE_URL}/health`, { signal }),
          fetch(`${API_BASE_URL}/market/ticks`, { signal }),
          fetch(`${API_BASE_URL}/market/tick/${encodedSymbol}`, { signal }),
          fetch(`${API_BASE_URL}/account/snapshot/${encodedSymbol}`, { signal }),
          fetch(`${API_BASE_URL}/execution/history`, { signal }),
        ]);

        if (!isMountedRef.current || signal.aborted || gen !== requestGenRef.current) {
          return;
        }

        if (healthRes.status === "fulfilled" && healthRes.value.ok) {
          setBackendHealthy(true);
          setFeedError(null);
        } else {
          setBackendHealthy(false);
          setFeedError("FastAPI backend is unreachable or unhealthy.");
        }

        if (ticksRes.status === "fulfilled" && ticksRes.value.ok) {
          try {
            const ticksJson = await ticksRes.value.json();
            const symbolsFromTicks =
              ticksJson?.data && typeof ticksJson.data === "object"
                ? Object.keys(ticksJson.data)
                : [];
            const merged = Array.from(new Set([DEFAULT_SYMBOL, ...symbolsFromTicks]));
            setAvailableSymbols(merged);
          } catch {
            // Keep existing symbol list
          }
        }

        if (tickRes.status === "fulfilled" && tickRes.value.ok) {
          const tickJson = await tickRes.value.json();
          if (tickJson?.success && tickJson?.data) {
            setTick(tickJson.data);
            setTickError(null);
          } else {
            setTick(null);
            setTickError(tickJson?.message || "Market tick unavailable.");
          }
        } else {
          setTick(null);
          setTickError("Failed to fetch market tick.");
        }

        if (snapRes.status === "fulfilled" && snapRes.value.ok) {
          const snapJson = await snapRes.value.json();
          if (snapJson?.success && snapJson?.data) {
            setSnapshot(snapJson.data);
            setSnapshotError(null);
          } else {
            setSnapshot(null);
            setSnapshotError(snapJson?.message || "Account snapshot unavailable.");
          }
        } else {
          setSnapshot(null);
          setSnapshotError("Failed to fetch account snapshot.");
        }

        if (historyRes.status === "fulfilled" && historyRes.value.ok) {
          const histJson = await historyRes.value.json();
          if (histJson?.success && Array.isArray(histJson?.history)) {
            setExecutionHistory(histJson.history);
            setHistoryError(null);
          } else {
            setExecutionHistory([]);
            setHistoryError(histJson?.message || "Execution activity unavailable.");
          }
        } else {
          setHistoryError("Failed to fetch execution activity.");
        }

        setLastUpdatedMs(Date.now());
      } catch (err) {
        if (signal.aborted || !isMountedRef.current || gen !== requestGenRef.current) return;
        setBackendHealthy(false);
        setFeedError(err instanceof Error ? err.message : "Network error while polling feeds.");
      } finally {
        if (isMountedRef.current && !signal.aborted && gen === requestGenRef.current) {
          setIsInitialLoading(false);
        }
      }
    },
    []
  );

  // Sequential 5s polling loop with AbortController & request-generation protection
  useEffect(() => {
    const gen = ++requestGenRef.current;
    const controller = new AbortController();
    let timeoutId: ReturnType<typeof setTimeout> | null = null;

    if (!isMonitoring) {
      return () => {
        controller.abort();
      };
    }

    const runLoop = async () => {
      await fetchMonitoringFeeds(selectedSymbol, controller.signal, gen);
      if (isMountedRef.current && !controller.signal.aborted && gen === requestGenRef.current) {
        timeoutId = setTimeout(runLoop, refreshIntervalMs);
      }
    };

    runLoop();

    return () => {
      controller.abort();
      if (timeoutId) clearTimeout(timeoutId);
    };
  }, [selectedSymbol, isMonitoring, refreshIntervalMs, fetchMonitoringFeeds]);

  const tickMs = parseTimestampMs(tick?.timestamp);
  const tickAgeSec = tickMs !== null && nowMs !== null ? Math.max(0, (nowMs - tickMs) / 1000) : null;
  const isTickFresh = tickAgeSec !== null && tickAgeSec <= FRESHNESS_THRESHOLD_SECONDS;

  const accountMs = parseTimestampMs(snapshot?.timestamp);
  const accountAgeSec =
    accountMs !== null && nowMs !== null ? Math.max(0, (nowMs - accountMs) / 1000) : null;
  const isAccountFresh = accountAgeSec !== null && accountAgeSec <= FRESHNESS_THRESHOLD_SECONDS;

  const accountMode = getAccountModeLabel(snapshot?.account_mode);
  const currency = snapshot?.currency || "USD";

  const floatingPnl = useMemo(() => {
    if (
      typeof snapshot?.equity === "number" &&
      Number.isFinite(snapshot.equity) &&
      typeof snapshot?.balance === "number" &&
      Number.isFinite(snapshot.balance)
    ) {
      return snapshot.equity - snapshot.balance;
    }
    return null;
  }, [snapshot]);

  const usedMargin = useMemo(() => {
    if (typeof snapshot?.margin === "number" && Number.isFinite(snapshot.margin)) {
      return snapshot.margin;
    }
    if (
      typeof snapshot?.equity === "number" &&
      Number.isFinite(snapshot.equity) &&
      typeof snapshot?.free_margin === "number" &&
      Number.isFinite(snapshot.free_margin)
    ) {
      return Math.max(0, snapshot.equity - snapshot.free_margin);
    }
    return null;
  }, [snapshot]);

  const dailyPnl =
    typeof snapshot?.daily_pnl === "number" && Number.isFinite(snapshot.daily_pnl)
      ? snapshot.daily_pnl
      : null;

  const spreadPoints = useMemo(() => {
    if (
      typeof tick?.ask === "number" &&
      typeof tick?.bid === "number" &&
      Number.isFinite(tick.ask) &&
      Number.isFinite(tick.bid)
    ) {
      return tick.ask - tick.bid;
    }
    return null;
  }, [tick]);

  const openPositions = useMemo(
    () => (Array.isArray(snapshot?.open_positions) ? snapshot.open_positions : []),
    [snapshot]
  );

  return (
    <div className="min-h-screen bg-[#0a101d] text-slate-100 flex">
      <Sidebar />

      <main className="flex-1 ml-[250px] p-6 lg:p-8 max-w-[1600px]">
        {/* Header */}
        <header className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 pb-6 border-b border-slate-800">
          <div>
            <div className="flex items-center gap-3 flex-wrap">
              <h1 className="text-2xl font-bold tracking-tight text-white">
                Trade Account Monitor
              </h1>
              <span
                className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                  accountMode.tone === "green"
                    ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                    : accountMode.tone === "amber"
                    ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
                    : accountMode.tone === "red"
                    ? "bg-rose-500/15 text-rose-300 border-rose-500/30"
                    : "bg-slate-800 text-slate-300 border-slate-700"
                }`}
              >
                {accountMode.label}
              </span>
              <span
                className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                  isMonitoring
                    ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                    : "bg-slate-800 text-slate-300 border-slate-700"
                }`}
              >
                {isMonitoring ? "Monitoring Active" : "Monitoring Stopped"}
              </span>
              <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-blue-500/10 text-blue-300 border border-blue-500/25">
                Monitoring Only
              </span>
            </div>
            <p className="text-sm text-slate-400 mt-1">
              Live MT5 account balances, open positions, market quotes, and recent execution activity.
            </p>
          </div>

          <div className="flex items-center gap-3 flex-wrap">
            <div className="flex items-center gap-2">
              <label htmlFor="symbol-select" className="text-xs text-slate-400">
                Symbol
              </label>
              <select
                id="symbol-select"
                value={selectedSymbol}
                onChange={(e) => {
                  setSelectedSymbol(e.target.value);
                  setIsInitialLoading(true);
                }}
                className="rounded-lg border border-slate-700 bg-[#111827] px-3 py-1.5 text-sm text-white focus:outline-none focus:border-blue-500"
              >
                {availableSymbols.map((sym) => (
                  <option key={sym} value={sym}>
                    {sym}
                  </option>
                ))}
              </select>
            </div>
            <div className="text-xs text-slate-400">
              {lastUpdatedMs
                ? `Updated ${formatAgeSeconds(lastUpdatedMs, nowMs)}`
                : !isMonitoring
                ? "Monitoring stopped"
                : isInitialLoading
                ? "Connecting..."
                : "Not updated yet"}
            </div>
            {isMonitoring ? (
              <button
                type="button"
                onClick={() => setIsMonitoring(false)}
                className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-rose-600/20 text-rose-300 border border-rose-500/40 hover:bg-rose-600/30 transition"
              >
                Stop Monitoring
              </button>
            ) : (
              <button
                type="button"
                onClick={() => {
                  setIsInitialLoading(true);
                  setIsMonitoring(true);
                }}
                className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600 text-white hover:bg-emerald-500 transition"
              >
                Start Monitoring
              </button>
            )}
          </div>
        </header>

        {feedError && (
          <div className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
            {feedError}
          </div>
        )}

        {/* MT5-Style Account Overview */}
        <section className="mt-6 rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div>
              <h2 className="text-base font-semibold text-white">Account Overview</h2>
              <p className="text-xs text-slate-400">
                Currency: <span className="text-slate-200 font-medium">{snapshot ? currency : "—"}</span>
                {" · "}
                Trading:{" "}
                <span
                  className={
                    snapshot?.trade_allowed
                      ? "text-emerald-300 font-medium"
                      : "text-rose-300 font-medium"
                  }
                >
                  {snapshot
                    ? snapshot.trade_allowed
                      ? "Allowed"
                      : "Disabled"
                    : "Unavailable"}
                </span>
              </p>
            </div>
            {snapshotError && (
              <span className="text-xs text-rose-300">{snapshotError}</span>
            )}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3.5">
              <div className="text-xs text-slate-400">Balance</div>
              <div className="text-lg font-semibold font-mono text-white mt-1">
                {snapshot ? `${formatNumber(snapshot.balance)} ${currency}` : "—"}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3.5">
              <div className="text-xs text-slate-400">Equity</div>
              <div className="text-lg font-semibold font-mono text-white mt-1">
                {snapshot ? `${formatNumber(snapshot.equity)} ${currency}` : "—"}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3.5">
              <div className="text-xs text-slate-400">Floating P/L</div>
              <div
                className={`text-lg font-semibold font-mono mt-1 ${
                  floatingPnl === null
                    ? "text-slate-400"
                    : floatingPnl > 0
                    ? "text-emerald-300"
                    : floatingPnl < 0
                    ? "text-rose-300"
                    : "text-white"
                }`}
              >
                {formatSignedCurrency(floatingPnl, currency)}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3.5">
              <div className="text-xs text-slate-400">Used Margin</div>
              <div className="text-lg font-semibold font-mono text-white mt-1">
                {usedMargin !== null ? `${formatNumber(usedMargin)} ${currency}` : "—"}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3.5">
              <div className="text-xs text-slate-400">Free Margin</div>
              <div className="text-lg font-semibold font-mono text-white mt-1">
                {snapshot ? `${formatNumber(snapshot.free_margin)} ${currency}` : "—"}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3.5">
              <div className="text-xs text-slate-400">Daily P/L</div>
              <div
                className={`text-lg font-semibold font-mono mt-1 ${
                  dailyPnl === null
                    ? "text-slate-400"
                    : dailyPnl > 0
                    ? "text-emerald-300"
                    : dailyPnl < 0
                    ? "text-rose-300"
                    : "text-white"
                }`}
              >
                {formatSignedCurrency(dailyPnl, currency)}
              </div>
            </div>
          </div>
        </section>

        {/* Market & Connection Status */}
        <section className="mt-6 rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 className="text-base font-semibold text-white">
              Market &amp; Connection Status — {selectedSymbol}
            </h2>
            {tickError && <span className="text-xs text-rose-300">{tickError}</span>}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
              <div className="text-xs text-slate-400">Bid</div>
              <div className="text-base font-mono font-semibold text-emerald-300 mt-0.5">
                {formatPrice(tick?.bid)}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
              <div className="text-xs text-slate-400">Ask</div>
              <div className="text-base font-mono font-semibold text-rose-300 mt-0.5">
                {formatPrice(tick?.ask)}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
              <div className="text-xs text-slate-400">Spread</div>
              <div className="text-base font-mono font-semibold text-white mt-0.5">
                {spreadPoints !== null ? spreadPoints.toFixed(5) : "—"}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
              <div className="text-xs text-slate-400">Tick Freshness</div>
              <div
                className={`text-sm font-semibold mt-1 ${
                  !tick
                    ? "text-slate-400"
                    : isTickFresh
                    ? "text-emerald-300"
                    : "text-amber-300"
                }`}
              >
                {tick
                  ? isTickFresh
                    ? `Fresh (${formatAgeSeconds(tickMs, nowMs)})`
                    : `Stale (${formatAgeSeconds(tickMs, nowMs)})`
                  : "Unavailable"}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
              <div className="text-xs text-slate-400">Backend API</div>
              <div
                className={`text-sm font-semibold mt-1 ${
                  backendHealthy === true
                    ? "text-emerald-300"
                    : backendHealthy === false
                    ? "text-rose-300"
                    : "text-slate-400"
                }`}
              >
                {backendHealthy === true
                  ? "Connected"
                  : backendHealthy === false
                  ? "Offline"
                  : "Checking..."}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
              <div className="text-xs text-slate-400">MT5 Account Data</div>
              <div
                className={`text-sm font-semibold mt-1 ${
                  !snapshot
                    ? "text-rose-300"
                    : isAccountFresh
                    ? "text-emerald-300"
                    : "text-amber-300"
                }`}
              >
                {snapshot
                  ? isAccountFresh
                    ? `Fresh (${formatAgeSeconds(accountMs, nowMs)})`
                    : `Stale (${formatAgeSeconds(accountMs, nowMs)})`
                  : "Unavailable"}
              </div>
            </div>
          </div>
        </section>

        {/* Open Positions — Most Important Section */}
        <section className="mt-6 rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div>
              <h2 className="text-lg font-semibold text-white">
                Open Positions ({openPositions.length})
              </h2>
              <p className="text-xs text-slate-400">
                Live MT5 positions reported by the account snapshot, refreshed every 5 seconds.
              </p>
            </div>
            {floatingPnl !== null && (
              <div className="text-sm font-mono">
                <span className="text-slate-400 mr-2">Total Floating P/L:</span>
                <span
                  className={
                    floatingPnl > 0
                      ? "text-emerald-300 font-semibold"
                      : floatingPnl < 0
                      ? "text-rose-300 font-semibold"
                      : "text-white font-semibold"
                  }
                >
                  {formatSignedCurrency(floatingPnl, currency)}
                </span>
              </div>
            )}
          </div>

          {openPositions.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-800 bg-[#0a101d] p-8 text-center text-sm text-slate-400">
              {snapshot ? "No open MT5 positions." : "Waiting for MT5 account snapshot..."}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400 uppercase tracking-wider">
                  <tr>
                    <th className="py-2.5 pr-3">Symbol</th>
                    <th className="py-2.5 pr-3">Direction</th>
                    <th className="py-2.5 pr-3">Volume</th>
                    <th className="py-2.5 pr-3">Entry Price</th>
                    <th className="py-2.5 pr-3">Current Price</th>
                    <th className="py-2.5 pr-3">Stop Loss</th>
                    <th className="py-2.5 pr-3">Take Profit</th>
                    <th className="py-2.5 pr-3 text-right">Floating P/L</th>
                    <th className="py-2.5 text-right">Opened / Duration</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {openPositions.map((pos, idx) => {
                    const dir = normalizePositionDirection(pos);
                    const entry = pos.price_open ?? pos.open_price;
                    const current = pos.price_current ?? pos.current_price;
                    const openedRaw = pos.open_time ?? pos.time;
                    const openedMs = parseTimestampMs(openedRaw);
                    const profit =
                      typeof pos.profit === "number" && Number.isFinite(pos.profit)
                        ? pos.profit
                        : null;
                    return (
                      <tr key={String(pos.ticket ?? idx)} className="text-slate-200 hover:bg-slate-900/40">
                        <td className="py-3 pr-3 font-medium text-white">
                          {pos.symbol || selectedSymbol}
                        </td>
                        <td className="py-3 pr-3">
                          <span
                            className={`px-2 py-0.5 rounded text-[11px] font-semibold ${
                              dir === "BUY"
                                ? "bg-emerald-500/15 text-emerald-300"
                                : dir === "SELL"
                                ? "bg-rose-500/15 text-rose-300"
                                : "bg-slate-800 text-slate-300"
                            }`}
                          >
                            {dir}
                          </span>
                        </td>
                        <td className="py-3 pr-3 font-mono">
                          {typeof pos.volume === "number" ? `${pos.volume.toFixed(2)} lot` : "—"}
                        </td>
                        <td className="py-3 pr-3 font-mono">{formatPrice(entry)}</td>
                        <td className="py-3 pr-3 font-mono">{formatPrice(current)}</td>
                        <td className="py-3 pr-3 font-mono text-rose-300/90">
                          {formatPrice(pos.sl)}
                        </td>
                        <td className="py-3 pr-3 font-mono text-emerald-300/90">
                          {formatPrice(pos.tp)}
                        </td>
                        <td
                          className={`py-3 pr-3 text-right font-mono font-semibold ${
                            profit === null
                              ? "text-slate-400"
                              : profit > 0
                              ? "text-emerald-300"
                              : profit < 0
                              ? "text-rose-300"
                              : "text-white"
                          }`}
                        >
                          {profit !== null ? formatSignedCurrency(profit, currency) : "—"}
                        </td>
                        <td className="py-3 text-right text-slate-400 whitespace-nowrap">
                          {openedMs !== null
                            ? `${formatDateTime(openedRaw)} (${formatAgeSeconds(openedMs, nowMs)})`
                            : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Recent Execution Activity */}
        <section className="mt-6 rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-3">
          <div>
            <h2 className="text-base font-semibold text-white">Recent Execution Activity</h2>
            <p className="text-xs text-slate-400">
              Instruction records from <code className="text-slate-300">GET /execution/history</code>{" "}
              (execution activity only, not a closed-trade profit/loss ledger).
            </p>
          </div>

          {historyError && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
              {historyError}
            </div>
          )}

          {executionHistory.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-800 bg-[#0a101d] p-6 text-center text-sm text-slate-400">
              No execution instructions recorded yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Symbol</th>
                    <th className="py-2 pr-3">Direction</th>
                    <th className="py-2 pr-3">Volume</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Details</th>
                    <th className="py-2 text-right">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {executionHistory.slice(0, 10).map((item, idx) => {
                    const status = String(item.status || "UNKNOWN").toUpperCase();
                    const dir = String(item.direction || item.action || "—").toUpperCase();
                    return (
                      <tr key={String(item.instruction_id ?? item.id ?? idx)} className="text-slate-200">
                        <td className="py-2.5 pr-3 font-medium">{item.symbol || "—"}</td>
                        <td className="py-2.5 pr-3">{dir}</td>
                        <td className="py-2.5 pr-3 font-mono">
                          {typeof item.volume === "number" ? `${item.volume.toFixed(2)} lot` : "—"}
                        </td>
                        <td className="py-2.5 pr-3">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[11px] font-semibold ${
                              status === "EXECUTED"
                                ? "bg-emerald-500/15 text-emerald-300"
                                : status === "DRY_RUN"
                                ? "bg-blue-500/15 text-blue-300"
                                : status === "FAILED" || status === "REJECTED"
                                ? "bg-rose-500/15 text-rose-300"
                                : "bg-amber-500/15 text-amber-300"
                            }`}
                          >
                            {status}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3 text-slate-400 max-w-[260px] truncate">
                          {formatDetailValue(
                            item.error_message || item.execution_result || item.message
                          )}
                        </td>
                        <td className="py-2.5 text-right text-slate-400 whitespace-nowrap">
                          {formatDateTime(item.updated_at || item.created_at || item.timestamp)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
