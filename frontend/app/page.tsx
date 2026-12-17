"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Sidebar from "./components/Sidebar";
import { usePlatformPreferences } from "./components/PlatformPreferencesProvider";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const DEFAULT_SYMBOL = "Volatility 25 Index";
const WATCHLIST_TIMEFRAME = "M15";
const STALE_THRESHOLD_SECONDS = 60;
const TICK_STALE_THRESHOLD_SECONDS = 30;

type HealthResponse = {
  status: string;
  service?: string;
};

type OpenPosition = {
  ticket?: number | string;
  symbol?: string;
  type?: number | string;
  direction?: string;
  volume?: number;
  price_open?: number;
  price_current?: number;
  sl?: number;
  tp?: number;
  profit?: number;
};

type AccountSnapshot = {
  symbol: string;
  account_mode: number;
  server: string;
  company: string;
  balance: number;
  equity: number;
  free_margin: number;
  currency: string;
  trade_allowed: boolean;
  bid: number;
  ask: number;
  open_positions: OpenPosition[];
  day_start_equity: number;
  daily_pnl: number;
  trades_today: number;
  timestamp: string;
};

type MarketTick = {
  symbol: string;
  bid: number;
  ask: number;
  last?: number | null;
  timestamp: string;
};

type MarketCandle = {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume: number;
  spread: number;
};

type ExecutionRecord = {
  instruction_id: string;
  symbol: string;
  direction: string;
  volume: number;
  entry_price: number;
  status: string;
  created_at: string;
  execution_result?: {
    message?: string;
    comment?: string;
    retcode?: number;
    ticket?: number;
    error?: string;
  } | null;
};

function parseTimestampMs(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const normalized =
    iso.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  const ms = new Date(normalized).getTime();
  return Number.isFinite(ms) ? ms : null;
}

function formatMoney(
  value: number | null | undefined,
  currency = ""
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  const sign = value < 0 ? "-" : "";
  const formatted = Math.abs(value).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency ? `${sign}${formatted} ${currency}` : `${sign}$${formatted}`;
}

function formatPrice(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return value.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 3,
  });
}

function getAccountModeLabel(mode: number | null | undefined): string {
  if (mode === 0) return "DEMO";
  if (mode === 1) return "CONTEST";
  if (mode === 2) return "LIVE";
  return "UNKNOWN";
}

function getPositionDirection(pos: OpenPosition): string {
  if (pos.direction) return pos.direction;
  if (pos.type === 0 || pos.type === "BUY") return "BUY";
  if (pos.type === 1 || pos.type === "SELL") return "SELL";
  return "—";
}

function getTickFreshness(
  timestamp: string | null | undefined,
  nowMs: number
): { ageSeconds: number | null; isFresh: boolean } {
  const tsMs = parseTimestampMs(timestamp);
  if (tsMs === null) {
    return { ageSeconds: null, isFresh: false };
  }
  const ageSeconds = Math.max(0, Math.floor((nowMs - tsMs) / 1000));
  return {
    ageSeconds,
    isFresh: ageSeconds <= TICK_STALE_THRESHOLD_SECONDS,
  };
}

export default function Home() {
  const { refreshIntervalMs, formatDateTime } = usePlatformPreferences();
  const [symbol, setSymbol] = useState(DEFAULT_SYMBOL);
  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);

  const [snapshot, setSnapshot] = useState<AccountSnapshot | null>(null);
  const [snapshotError, setSnapshotError] = useState<string | null>(null);

  const [tick, setTick] = useState<MarketTick | null>(null);
  const [allTicks, setAllTicks] = useState<Record<string, MarketTick>>({});
  const [candles, setCandles] = useState<MarketCandle[]>([]);
  const [executionHistory, setExecutionHistory] = useState<ExecutionRecord[]>(
    []
  );
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [lastRefreshed, setLastRefreshed] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState<number>(0);

  const mountedRef = useRef(true);
  const requestGenRef = useRef(0);

  useEffect(() => {
    setNowMs(Date.now());
  }, []);

  const fetchDashboardData = useCallback(
    async (activeSymbol: string, gen: number, signal: AbortSignal) => {
      const isStaleRequest = () =>
        !mountedRef.current || requestGenRef.current !== gen || signal.aborted;

      const encoded = encodeURIComponent(activeSymbol);
      const [
        healthRes,
        snapshotRes,
        tickRes,
        allTicksRes,
        candlesRes,
        historyRes,
      ] = await Promise.allSettled([
        fetch(`${API_BASE_URL}/health`, { cache: "no-store", signal }),
        fetch(`${API_BASE_URL}/account/snapshot/${encoded}`, {
          cache: "no-store",
          signal,
        }),
        fetch(`${API_BASE_URL}/market/tick/${encoded}`, {
          cache: "no-store",
          signal,
        }),
        fetch(`${API_BASE_URL}/market/ticks`, { cache: "no-store", signal }),
        fetch(
          `${API_BASE_URL}/market/candles/${encoded}/${WATCHLIST_TIMEFRAME}`,
          { cache: "no-store", signal }
        ),
        fetch(`${API_BASE_URL}/execution/history`, {
          cache: "no-store",
          signal,
        }),
      ]);

      if (isStaleRequest()) return;

      // 1. Backend health
      if (healthRes.status === "fulfilled" && healthRes.value.ok) {
        try {
          const healthData: HealthResponse = await healthRes.value.json();
          if (isStaleRequest()) return;
          setBackendHealthy(healthData.status === "healthy");
          setBackendError(null);
        } catch {
          if (isStaleRequest()) return;
          setBackendHealthy(false);
          setBackendError("Invalid backend health response");
        }
      } else {
        if (isStaleRequest()) return;
        setBackendHealthy(false);
        setBackendError("Backend API is unreachable");
      }

      // 2. Account snapshot
      if (snapshotRes.status === "fulfilled" && snapshotRes.value.ok) {
        try {
          const snapJson = await snapshotRes.value.json();
          if (isStaleRequest()) return;
          if (snapJson.success && snapJson.data) {
            setSnapshot(snapJson.data as AccountSnapshot);
            setSnapshotError(null);
          } else {
            setSnapshot(null);
            setSnapshotError(
              snapJson.message || "No MT5 account snapshot available"
            );
          }
        } catch {
          if (isStaleRequest()) return;
          setSnapshot(null);
          setSnapshotError("Invalid account snapshot response");
        }
      } else {
        if (isStaleRequest()) return;
        setSnapshot(null);
        setSnapshotError("Unable to fetch account snapshot");
      }

      // 3. Symbol tick
      if (tickRes.status === "fulfilled" && tickRes.value.ok) {
        try {
          const tickJson = await tickRes.value.json();
          if (isStaleRequest()) return;
          setTick(tickJson.success && tickJson.data ? tickJson.data : null);
        } catch {
          if (isStaleRequest()) return;
          setTick(null);
        }
      } else {
        if (isStaleRequest()) return;
        setTick(null);
      }

      // 4. All ticks for watchlist
      if (allTicksRes.status === "fulfilled" && allTicksRes.value.ok) {
        try {
          const ticksJson = await allTicksRes.value.json();
          if (isStaleRequest()) return;
          setAllTicks(
            ticksJson.success && ticksJson.data ? ticksJson.data : {}
          );
        } catch {
          if (isStaleRequest()) return;
          setAllTicks({});
        }
      } else {
        if (isStaleRequest()) return;
        setAllTicks({});
      }

      // 5. Recent candles (backend returns { success: true, data: { candles: [...] } })
      if (candlesRes.status === "fulfilled" && candlesRes.value.ok) {
        try {
          const candleJson = await candlesRes.value.json();
          if (isStaleRequest()) return;
          const nextCandles =
            candleJson.success &&
            candleJson.data &&
            Array.isArray(candleJson.data.candles)
              ? candleJson.data.candles
              : [];
          setCandles(nextCandles);
        } catch {
          if (isStaleRequest()) return;
          setCandles([]);
        }
      } else {
        if (isStaleRequest()) return;
        setCandles([]);
      }

      // 6. Execution history
      if (historyRes.status === "fulfilled" && historyRes.value.ok) {
        try {
          const histJson = await historyRes.value.json();
          if (isStaleRequest()) return;
          if (histJson.success && Array.isArray(histJson.history)) {
            setExecutionHistory(histJson.history.slice(0, 8));
            setHistoryError(null);
          } else {
            setExecutionHistory([]);
            setHistoryError("No execution history returned");
          }
        } catch {
          if (isStaleRequest()) return;
          setExecutionHistory([]);
          setHistoryError("Invalid execution history response");
        }
      } else {
        if (isStaleRequest()) return;
        setExecutionHistory([]);
        setHistoryError("Unable to fetch execution history");
      }

      if (isStaleRequest()) return;
      const now = Date.now();
      setNowMs(now);
      setLastRefreshed(formatDateTime(now));
      setLoading(false);
    },
    [formatDateTime]
  );

  useEffect(() => {
    mountedRef.current = true;
    const gen = ++requestGenRef.current;
    const controller = new AbortController();
    let cancelled = false;
    let timerId: ReturnType<typeof setTimeout> | null = null;

    const runLoop = async () => {
      await fetchDashboardData(symbol, gen, controller.signal);
      if (
        cancelled ||
        !mountedRef.current ||
        requestGenRef.current !== gen ||
        controller.signal.aborted
      ) {
        return;
      }
      timerId = setTimeout(() => {
        void runLoop();
      }, refreshIntervalMs);
    };

    void runLoop();

    return () => {
      cancelled = true;
      requestGenRef.current += 1;
      controller.abort();
      mountedRef.current = false;
      if (timerId !== null) {
        clearTimeout(timerId);
      }
    };
  }, [symbol, refreshIntervalMs, fetchDashboardData]);

  const snapshotAgeSeconds = useMemo(() => {
    if (!snapshot?.timestamp) return null;
    const tsMs = parseTimestampMs(snapshot.timestamp);
    if (tsMs === null) return null;
    return Math.max(0, Math.floor((nowMs - tsMs) / 1000));
  }, [snapshot, nowMs]);

  const isSnapshotFresh =
    snapshot !== null &&
    snapshotAgeSeconds !== null &&
    snapshotAgeSeconds <= STALE_THRESHOLD_SECONDS;

  const floatingPnl =
    snapshot !== null &&
    Number.isFinite(snapshot.equity) &&
    Number.isFinite(snapshot.balance)
      ? snapshot.equity - snapshot.balance
      : null;

  // In MT5, Equity = Margin + Free Margin => Used Margin = Equity - Free Margin.
  const usedMargin =
    snapshot !== null &&
    Number.isFinite(snapshot.equity) &&
    Number.isFinite(snapshot.free_margin) &&
    snapshot.equity >= snapshot.free_margin
      ? snapshot.equity - snapshot.free_margin
      : null;

  const candleChange = useMemo(() => {
    if (candles.length < 2) return null;
    const prev = candles[candles.length - 2];
    const curr = candles[candles.length - 1];
    if (!prev || !curr || prev.close <= 0) return null;
    const diff = curr.close - prev.close;
    const pct = (diff / prev.close) * 100;
    return { diff, pct, close: curr.close, timestamp: curr.timestamp };
  }, [candles]);

  const availableSymbols = useMemo(() => {
    const names = new Set<string>([DEFAULT_SYMBOL, ...Object.keys(allTicks)]);
    return Array.from(names);
  }, [allTicks]);

  const accountModeLabel = snapshot
    ? getAccountModeLabel(snapshot.account_mode)
    : "UNAVAILABLE";

  const spreadPoints =
    tick && Number.isFinite(tick.ask) && Number.isFinite(tick.bid)
      ? tick.ask - tick.bid
      : null;

  const tickFreshness = useMemo(
    () => (tick ? getTickFreshness(tick.timestamp, nowMs) : null),
    [tick, nowMs]
  );

  return (
    <main className="min-h-screen bg-[#090e19] text-slate-100">
      <Sidebar />

      <section className="lg:ml-[250px]">
        <header className="sticky top-0 z-10 flex min-h-[76px] flex-wrap items-center justify-between gap-3 border-b border-white/[0.07] bg-[#090e19]/95 px-5 py-3 backdrop-blur-xl md:px-8">
          <div>
            <p className="text-xs text-slate-500">Workspace / Overview</p>
            <h1 className="mt-1 text-lg font-semibold">Terminal Overview</h1>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <select
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              aria-label="Active symbol"
              className="rounded-lg border border-white/10 bg-[#111a29] px-3 py-2 text-xs text-slate-200 outline-none focus:border-blue-500"
            >
              {availableSymbols.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>

            <div
              className={`rounded-lg border px-3 py-2 text-[10px] font-semibold tracking-wide ${
                snapshot
                  ? accountModeLabel === "LIVE"
                    ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                    : "border-amber-400/20 bg-amber-400/[0.07] text-amber-400"
                  : "border-white/10 bg-white/[0.04] text-slate-400"
              }`}
            >
              {snapshot ? `${accountModeLabel} ACCOUNT` : "NO MT5 SNAPSHOT"}
            </div>
          </div>
        </header>

        <div className="space-y-6 p-5 md:p-8">
          {/* Status bar */}
          <div className="flex flex-col justify-between gap-3 md:flex-row md:items-center">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight">
                {snapshot ? `${snapshot.company} · ${snapshot.server}` : "Trading Terminal Overview"}
              </h2>
              <p className="mt-1 text-sm text-slate-400">
                Monitoring {symbol}
                {snapshot?.currency ? ` · Account Currency: ${snapshot.currency}` : ""}
                {lastRefreshed ? ` · Last polled: ${lastRefreshed}` : ""}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-2 rounded-lg border border-white/[0.08] bg-[#111a29] px-3 py-2 text-xs text-slate-300">
                <span
                  className={`h-2 w-2 rounded-full ${
                    backendHealthy === true
                      ? "bg-emerald-400"
                      : backendHealthy === false
                      ? "bg-red-400"
                      : "bg-amber-400"
                  }`}
                />
                {backendHealthy === true
                  ? "Backend API Online"
                  : backendHealthy === false
                  ? "Backend API Offline"
                  : "Checking API..."}
              </div>

              <div className="flex items-center gap-2 rounded-lg border border-white/[0.08] bg-[#111a29] px-3 py-2 text-xs text-slate-300">
                <span
                  className={`h-2 w-2 rounded-full ${
                    !snapshot
                      ? "bg-red-400"
                      : isSnapshotFresh
                      ? "bg-emerald-400"
                      : "bg-amber-400"
                  }`}
                />
                {!snapshot
                  ? "MT5 Snapshot Unavailable"
                  : isSnapshotFresh
                  ? `MT5 Fresh (${snapshotAgeSeconds}s ago)`
                  : `MT5 Stale (${snapshotAgeSeconds ?? "?"}s ago)`}
              </div>
            </div>
          </div>

          {(backendError || snapshotError) && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
              {backendError || snapshotError}
            </div>
          )}

          {/* Account Overview Cards */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <p className="text-xs text-slate-400">Account Balance</p>
              <p className="mt-3 text-2xl font-semibold tracking-tight">
                {snapshot
                  ? formatMoney(snapshot.balance, snapshot.currency)
                  : "—"}
              </p>
              <p className="mt-2 text-[11px] text-slate-500">
                {snapshot
                  ? `Day start equity: ${formatMoney(snapshot.day_start_equity, snapshot.currency)}`
                  : loading
                  ? "Loading snapshot..."
                  : "Awaiting MT5 snapshot"}
              </p>
            </div>

            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <p className="text-xs text-slate-400">Equity & Floating P&L</p>
              <p className="mt-3 text-2xl font-semibold tracking-tight">
                {snapshot
                  ? formatMoney(snapshot.equity, snapshot.currency)
                  : "—"}
              </p>
              <p
                className={`mt-2 text-[11px] ${
                  floatingPnl === null
                    ? "text-slate-500"
                    : floatingPnl >= 0
                    ? "text-emerald-400"
                    : "text-red-400"
                }`}
              >
                {floatingPnl !== null
                  ? `Floating: ${floatingPnl >= 0 ? "+" : ""}${formatMoney(floatingPnl, snapshot?.currency)}`
                  : "Awaiting MT5 snapshot"}
              </p>
            </div>

            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <p className="text-xs text-slate-400">Margin</p>
              <p className="mt-3 text-2xl font-semibold tracking-tight">
                {snapshot
                  ? formatMoney(snapshot.free_margin, snapshot.currency)
                  : "—"}
              </p>
              <p className="mt-2 text-[11px] text-slate-500">
                {usedMargin !== null
                  ? `Free margin · Used (derived): ${formatMoney(usedMargin, snapshot?.currency)}`
                  : "Awaiting MT5 snapshot"}
              </p>
            </div>

            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <p className="text-xs text-slate-400">Today&apos;s P&L & Activity</p>
              <p
                className={`mt-3 text-2xl font-semibold tracking-tight ${
                  snapshot
                    ? snapshot.daily_pnl >= 0
                      ? "text-emerald-400"
                      : "text-red-400"
                    : ""
                }`}
              >
                {snapshot
                  ? `${snapshot.daily_pnl >= 0 ? "+" : ""}${formatMoney(snapshot.daily_pnl, snapshot.currency)}`
                  : "—"}
              </p>
              <p className="mt-2 text-[11px] text-slate-500">
                {snapshot
                  ? `${snapshot.trades_today} trade(s) today · ${snapshot.open_positions.length} open`
                  : "Awaiting MT5 snapshot"}
              </p>
            </div>
          </div>

          {/* Market Overview + Account & Strategy Status */}
          <div className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="font-semibold">Market Overview</h3>
                  <p className="mt-1 text-xs text-slate-400">
                    {symbol} · Live tick & latest {WATCHLIST_TIMEFRAME} candle
                  </p>
                </div>
                <Link
                  href="/market"
                  className="rounded-md border border-white/10 px-3 py-1.5 text-xs text-blue-400 hover:bg-white/[0.04]"
                >
                  Open Market Chart
                </Link>
              </div>

              {tick || candles.length > 0 ? (
                <div className="mt-5 grid gap-4 sm:grid-cols-3">
                  <div className="rounded-lg border border-white/[0.06] bg-[#0c1422] p-4">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-xs text-slate-400">Bid / Ask</p>
                      {tick && tickFreshness && (
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                            tickFreshness.isFresh
                              ? "bg-emerald-500/15 text-emerald-400"
                              : "bg-amber-500/15 text-amber-300"
                          }`}
                        >
                          {tickFreshness.isFresh
                            ? `Fresh (${tickFreshness.ageSeconds}s)`
                            : `Stale (${tickFreshness.ageSeconds ?? "?"}s)`}
                        </span>
                      )}
                    </div>
                    <p className="mt-2 font-mono text-lg font-semibold text-white">
                      {tick ? `${formatPrice(tick.bid)} / ${formatPrice(tick.ask)}` : "—"}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-500">
                      {tick
                        ? `Tick: ${formatDateTime(tick.timestamp)}`
                        : "No tick data available"}
                    </p>
                  </div>

                  <div className="rounded-lg border border-white/[0.06] bg-[#0c1422] p-4">
                    <p className="text-xs text-slate-400">
                      Latest {WATCHLIST_TIMEFRAME} Close
                    </p>
                    <p className="mt-2 font-mono text-lg font-semibold text-white">
                      {candleChange
                        ? formatPrice(candleChange.close)
                        : candles.length > 0
                        ? formatPrice(candles[candles.length - 1].close)
                        : "—"}
                    </p>
                    <p
                      className={`mt-1 text-[11px] ${
                        !candleChange
                          ? "text-slate-500"
                          : candleChange.diff >= 0
                          ? "text-emerald-400"
                          : "text-red-400"
                      }`}
                    >
                      {candleChange
                        ? `${candleChange.diff >= 0 ? "+" : ""}${candleChange.pct.toFixed(2)}% vs prev ${WATCHLIST_TIMEFRAME}`
                        : `${candles.length} ${WATCHLIST_TIMEFRAME} candle(s) buffered`}
                    </p>
                  </div>

                  <div className="rounded-lg border border-white/[0.06] bg-[#0c1422] p-4">
                    <p className="text-xs text-slate-400">Spread (Price)</p>
                    <p className="mt-2 font-mono text-lg font-semibold text-white">
                      {spreadPoints !== null ? spreadPoints.toFixed(3) : "—"}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-500">
                      {candles.length > 0
                        ? `Last candle spread: ${candles[candles.length - 1].spread} pts`
                        : "Awaiting candle data"}
                    </p>
                  </div>
                </div>
              ) : (
                <div className="mt-5 flex h-[140px] flex-col items-center justify-center rounded-lg border border-dashed border-white/[0.10] bg-[#0c1422] text-center">
                  <p className="text-sm text-slate-300">
                    No market tick or {WATCHLIST_TIMEFRAME} candle data available
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    Waiting for MT5 bridge to post market data for {symbol}.
                  </p>
                </div>
              )}
            </div>

            {/* Connection, Account & Strategy Status (Monitoring Only) */}
            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <h3 className="font-semibold">Account & Strategy Status</h3>
              <p className="mt-1 text-xs text-slate-400">
                Read-only monitoring (no live execution controls)
              </p>

              <div className="mt-5 space-y-3 rounded-lg border border-white/[0.07] bg-[#0c1422] p-4 text-xs">
                <div className="flex justify-between">
                  <span className="text-slate-400">Account mode</span>
                  <span className="font-medium text-slate-200">
                    {accountModeLabel}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">MT5 trade_allowed</span>
                  <span
                    className={`font-medium ${
                      snapshot === null
                        ? "text-slate-500"
                        : snapshot.trade_allowed
                        ? "text-emerald-400"
                        : "text-red-400"
                    }`}
                  >
                    {snapshot === null
                      ? "Unavailable"
                      : snapshot.trade_allowed
                      ? "Allowed"
                      : "Disabled"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Snapshot freshness</span>
                  <span
                    className={`font-medium ${
                      !snapshot
                        ? "text-red-400"
                        : isSnapshotFresh
                        ? "text-emerald-400"
                        : "text-amber-400"
                    }`}
                  >
                    {!snapshot
                      ? "Missing"
                      : isSnapshotFresh
                      ? `Fresh (${snapshotAgeSeconds}s)`
                      : `Stale (${snapshotAgeSeconds ?? "?"}s)`}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Configured strategy</span>
                  <span className="text-slate-200">Multi-timeframe SMC</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Automated loop</span>
                  <span className="text-amber-300">Not running from UI</span>
                </div>
              </div>
            </div>
          </div>

          {/* Open Positions + Live Market Ticks */}
          <div className="grid gap-5 xl:grid-cols-2">
            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="font-semibold">Open MT5 Positions</h3>
                  <p className="mt-1 text-xs text-slate-400">
                    Reported in latest account snapshot
                  </p>
                </div>
                <span className="text-xs text-slate-400">
                  {snapshot ? `${snapshot.open_positions.length} open` : "—"}
                </span>
              </div>

              {!snapshot || snapshot.open_positions.length === 0 ? (
                <div className="flex h-[170px] flex-col items-center justify-center text-center">
                  <p className="text-sm text-slate-300">
                    {snapshot
                      ? "No open MT5 positions"
                      : "Open positions unavailable"}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    {snapshot
                      ? "Active positions will appear here when open."
                      : "Connect MT5 snapshot feed to inspect open positions."}
                  </p>
                </div>
              ) : (
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-white/[0.07] text-slate-400">
                      <tr>
                        <th className="py-2 pr-3 font-medium">Ticket</th>
                        <th className="py-2 pr-3 font-medium">Symbol</th>
                        <th className="py-2 pr-3 font-medium">Dir</th>
                        <th className="py-2 pr-3 font-medium">Vol</th>
                        <th className="py-2 pr-3 font-medium">Open</th>
                        <th className="py-2 font-medium">Profit</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05]">
                      {snapshot.open_positions.map((pos, idx) => (
                        <tr key={String(pos.ticket ?? idx)}>
                          <td className="py-2.5 pr-3 font-mono text-slate-300">
                            {pos.ticket ?? "—"}
                          </td>
                          <td className="py-2.5 pr-3 text-slate-200">
                            {pos.symbol || snapshot.symbol}
                          </td>
                          <td className="py-2.5 pr-3">
                            {getPositionDirection(pos)}
                          </td>
                          <td className="py-2.5 pr-3 text-slate-300">
                            {pos.volume !== undefined ? pos.volume.toFixed(2) : "—"}
                          </td>
                          <td className="py-2.5 pr-3 font-mono text-slate-300">
                            {formatPrice(pos.price_open)}
                          </td>
                          <td
                            className={`py-2.5 font-medium ${
                              pos.profit === undefined
                                ? "text-slate-400"
                                : pos.profit >= 0
                                ? "text-emerald-400"
                                : "text-red-400"
                            }`}
                          >
                            {pos.profit !== undefined
                              ? formatMoney(pos.profit, snapshot.currency)
                              : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Market Ticks Watchlist */}
            <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="font-semibold">Market Ticks</h3>
                  <p className="mt-1 text-xs text-slate-400">
                    Retained ticks via /market/ticks (fresh within {TICK_STALE_THRESHOLD_SECONDS}s)
                  </p>
                </div>
                <span className="text-xs text-slate-400">
                  {Object.keys(allTicks).length} active
                </span>
              </div>

              {Object.keys(allTicks).length === 0 ? (
                <div className="flex h-[170px] flex-col items-center justify-center text-center">
                  <p className="text-sm text-slate-300">
                    No market ticks received
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    Waiting for MT5 bridge tick updates.
                  </p>
                </div>
              ) : (
                <div className="mt-4 space-y-3">
                  {Object.values(allTicks).map((item) => {
                    const itemFreshness = getTickFreshness(
                      item.timestamp,
                      nowMs
                    );
                    return (
                      <div
                        key={item.symbol}
                        className="flex items-center justify-between border-b border-white/[0.05] pb-3 last:border-0 last:pb-0"
                      >
                        <div>
                          <div className="flex items-center gap-2">
                            <p className="text-sm font-medium text-slate-200">
                              {item.symbol}
                            </p>
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                                itemFreshness.isFresh
                                  ? "bg-emerald-500/15 text-emerald-400"
                                  : "bg-amber-500/15 text-amber-300"
                              }`}
                            >
                              {itemFreshness.isFresh
                                ? `Fresh (${itemFreshness.ageSeconds}s)`
                                : `Stale (${itemFreshness.ageSeconds ?? "?"}s)`}
                            </span>
                          </div>
                          <p className="mt-0.5 text-[11px] text-slate-500">
                            {formatDateTime(item.timestamp)}
                          </p>
                        </div>
                        <div className="text-right font-mono text-xs">
                          <p className="text-slate-200">
                            Bid {formatPrice(item.bid)}
                          </p>
                          <p className="mt-0.5 text-slate-400">
                            Ask {formatPrice(item.ask)}
                          </p>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Recent Execution Instructions History */}
          <div className="rounded-xl border border-white/[0.07] bg-[#111a29] p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="font-semibold">Recent Execution Instructions</h3>
                <p className="mt-1 text-xs text-slate-400">
                  Instruction audit log from /execution/history (not closed-trade win rate or P&L performance)
                </p>
              </div>
              <Link
                href="/history"
                className="text-xs text-blue-400 hover:underline"
              >
                View full history
              </Link>
            </div>

            {historyError ? (
              <p className="mt-4 text-xs text-amber-300">{historyError}</p>
            ) : executionHistory.length === 0 ? (
              <div className="flex h-[150px] flex-col items-center justify-center text-center">
                <p className="text-sm text-slate-300">
                  No execution instructions recorded yet
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  Execution instructions will appear here once claimed/reported by MT5.
                </p>
              </div>
            ) : (
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[720px] text-left text-xs">
                  <thead className="border-b border-white/[0.07] text-slate-400">
                    <tr>
                      <th className="py-2.5 pr-4 font-medium">Symbol</th>
                      <th className="py-2.5 pr-4 font-medium">Direction</th>
                      <th className="py-2.5 pr-4 font-medium">Volume</th>
                      <th className="py-2.5 pr-4 font-medium">Status</th>
                      <th className="py-2.5 pr-4 font-medium">Timestamp</th>
                      <th className="py-2.5 font-medium">Execution Result</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.05]">
                    {executionHistory.map((item) => {
                      const detail =
                        item.execution_result?.message ||
                        item.execution_result?.error ||
                        item.execution_result?.comment ||
                        (item.execution_result?.ticket
                          ? `Ticket #${item.execution_result.ticket}`
                          : "—");
                      return (
                        <tr key={item.instruction_id}>
                          <td className="py-2.5 pr-4 text-slate-200">
                            {item.symbol}
                          </td>
                          <td className="py-2.5 pr-4">
                            <span
                              className={`rounded px-2 py-0.5 font-medium ${
                                item.direction === "BUY"
                                  ? "bg-emerald-500/15 text-emerald-400"
                                  : "bg-red-500/15 text-red-400"
                              }`}
                            >
                              {item.direction}
                            </span>
                          </td>
                          <td className="py-2.5 pr-4 text-slate-300">
                            {item.volume.toFixed(2)}
                          </td>
                          <td className="py-2.5 pr-4">
                            <span
                              className={`rounded px-2 py-0.5 font-medium ${
                                item.status === "EXECUTED"
                                  ? "bg-emerald-500/15 text-emerald-400"
                                  : item.status === "FAILED" ||
                                    item.status === "REJECTED"
                                  ? "bg-red-500/15 text-red-400"
                                  : "bg-white/10 text-slate-300"
                              }`}
                            >
                              {item.status}
                            </span>
                          </td>
                          <td className="py-2.5 pr-4 text-slate-400">
                            {formatDateTime(item.created_at)}
                          </td>
                          <td className="py-2.5 text-slate-300">{detail}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
