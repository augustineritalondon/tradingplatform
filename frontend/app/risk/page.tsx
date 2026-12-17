"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Sidebar from "../components/Sidebar";
import { usePlatformPreferences } from "../components/PlatformPreferencesProvider";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const DEFAULT_SYMBOL = "Volatility 25 Index";
const FRESHNESS_THRESHOLD_SECONDS = 15;

interface RiskConfig {
  risk_per_trade: number;
  risk_reward_ratio: number;
  max_daily_loss: number;
  max_open_trades: number;
  max_trades_per_day: number;
  sizing_mode?: "RISK_BASED" | "FIXED_LOT";
  fixed_lot_size?: number | null;
}

interface RiskConfigResponse {
  success: boolean;
  config: RiskConfig;
  defaults: RiskConfig;
  is_default: boolean;
  updated_at: string | null;
}

interface AccountSnapshot {
  symbol?: string;
  balance?: number;
  equity?: number;
  day_start_equity?: number;
  daily_pnl?: number;
  trades_today?: number;
  open_positions?: unknown[];
  currency?: string;
  account_mode?: number | string;
  timestamp?: string | number;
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

export default function RiskManagementPage() {
  const { refreshIntervalMs, formatDateTime } = usePlatformPreferences();
  const [selectedSymbol, setSelectedSymbol] = useState<string>(DEFAULT_SYMBOL);
  const [availableSymbols, setAvailableSymbols] = useState<string[]>([DEFAULT_SYMBOL]);

  // Saved backend risk config & form state (null until loaded from backend)
  const [savedConfig, setSavedConfig] = useState<RiskConfig | null>(null);
  const [backendDefaults, setBackendDefaults] = useState<RiskConfig | null>(null);
  const [isDefaultConfig, setIsDefaultConfig] = useState<boolean>(true);
  const [configUpdatedAt, setConfigUpdatedAt] = useState<string | null>(null);

  const [riskPerTrade, setRiskPerTrade] = useState<string>("");
  const [riskRewardRatio, setRiskRewardRatio] = useState<string>("");
  const [maxDailyLoss, setMaxDailyLoss] = useState<string>("");
  const [maxOpenTrades, setMaxOpenTrades] = useState<string>("");
  const [maxTradesPerDay, setMaxTradesPerDay] = useState<string>("");
  const [sizingMode, setSizingMode] = useState<"RISK_BASED" | "FIXED_LOT">("RISK_BASED");
  const [fixedLotSize, setFixedLotSize] = useState<string>("0.5");

  const [isLoadingConfig, setIsLoadingConfig] = useState<boolean>(true);
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [configError, setConfigError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);

  // Live account risk context
  const [snapshot, setSnapshot] = useState<AccountSnapshot | null>(null);
  const [snapshotError, setSnapshotError] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState<number | null>(null);

  const isMountedRef = useRef<boolean>(true);

  useEffect(() => {
    isMountedRef.current = true;
    const initTimer = setTimeout(() => setNowMs(Date.now()), 0);
    const ticker = setInterval(() => setNowMs(Date.now()), 1000);
    return () => {
      isMountedRef.current = false;
      clearTimeout(initTimer);
      clearInterval(ticker);
    };
  }, []);

  const applyLoadedConfig = useCallback((payload: RiskConfigResponse) => {
    setSavedConfig(payload.config);
    setBackendDefaults(payload.defaults);
    setIsDefaultConfig(payload.is_default);
    setConfigUpdatedAt(payload.updated_at);
    setRiskPerTrade(String(payload.config.risk_per_trade));
    setRiskRewardRatio(String(payload.config.risk_reward_ratio));
    setMaxDailyLoss(String(payload.config.max_daily_loss));
    setMaxOpenTrades(String(payload.config.max_open_trades));
    setMaxTradesPerDay(String(payload.config.max_trades_per_day));
    setSizingMode(
      payload.config.sizing_mode === "FIXED_LOT" ? "FIXED_LOT" : "RISK_BASED"
    );
    if (
      typeof payload.config.fixed_lot_size === "number" &&
      Number.isFinite(payload.config.fixed_lot_size)
    ) {
      setFixedLotSize(String(payload.config.fixed_lot_size));
    }
  }, []);

  const fetchRiskConfig = useCallback(
    async (signal?: AbortSignal) => {
      setConfigError(null);
      try {
        const res = await fetch(`${API_BASE_URL}/risk/config`, { signal });
        const json = await res.json();
        if (!isMountedRef.current || signal?.aborted) return;
        if (!res.ok || !json?.success) {
          setConfigError(json?.detail || json?.message || "Failed to load saved risk configuration.");
          return;
        }
        applyLoadedConfig(json as RiskConfigResponse);
      } catch (err) {
        if (signal?.aborted || !isMountedRef.current) return;
        setConfigError(
          err instanceof Error ? err.message : "Failed to connect to backend risk configuration API."
        );
      } finally {
        if (isMountedRef.current && !signal?.aborted) {
          setIsLoadingConfig(false);
        }
      }
    },
    [applyLoadedConfig]
  );

  const fetchAccountContext = useCallback(async (symbol: string, signal?: AbortSignal) => {
    try {
      const [ticksRes, snapRes] = await Promise.allSettled([
        fetch(`${API_BASE_URL}/market/ticks`, { signal }),
        fetch(`${API_BASE_URL}/account/snapshot/${encodeURIComponent(symbol)}`, { signal }),
      ]);
      if (!isMountedRef.current || signal?.aborted) return;

      if (ticksRes.status === "fulfilled" && ticksRes.value.ok) {
        try {
          const ticksJson = await ticksRes.value.json();
          const syms =
            ticksJson?.data && typeof ticksJson.data === "object"
              ? Object.keys(ticksJson.data)
              : [];
          setAvailableSymbols(Array.from(new Set([DEFAULT_SYMBOL, ...syms])));
        } catch {
          // keep current symbols
        }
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
        setSnapshotError("Failed to fetch MT5 account snapshot.");
      }
    } catch (err) {
      if (signal?.aborted || !isMountedRef.current) return;
      setSnapshot(null);
      setSnapshotError(err instanceof Error ? err.message : "Network error fetching account snapshot.");
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetchRiskConfig(controller.signal);
    }, 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [fetchRiskConfig]);

  useEffect(() => {
    const controller = new AbortController();
    let timeoutId: ReturnType<typeof setTimeout> | null = null;

    const runLoop = async () => {
      await fetchAccountContext(selectedSymbol, controller.signal);
      if (isMountedRef.current && !controller.signal.aborted) {
        timeoutId = setTimeout(runLoop, refreshIntervalMs);
      }
    };
    runLoop();

    return () => {
      controller.abort();
      if (timeoutId) clearTimeout(timeoutId);
    };
  }, [selectedSymbol, refreshIntervalMs, fetchAccountContext]);

  const validationErrors = useMemo(() => {
    if (isLoadingConfig || savedConfig === null) return [];
    const errors: string[] = [];
    const rpt = Number(riskPerTrade);
    const rr = Number(riskRewardRatio);
    const mdl = Number(maxDailyLoss);
    const mot = Number(maxOpenTrades);
    const mtpd = Number(maxTradesPerDay);

    if (!Number.isFinite(rpt) || rpt <= 0 || rpt > 1.0) {
      errors.push("Risk per trade must be greater than 0% and at most 1.0%.");
    }
    if (!Number.isFinite(rr) || rr <= 0) {
      errors.push("Risk/reward ratio must be greater than 0.");
    }
    if (!Number.isFinite(mdl) || mdl <= 0 || mdl > 3.0) {
      errors.push("Maximum daily loss must be greater than 0% and at most 3.0%.");
    }
    if (!Number.isInteger(mot) || mot < 1) {
      errors.push("Maximum open trades must be an integer of at least 1.");
    }
    if (!Number.isInteger(mtpd) || mtpd < 1) {
      errors.push("Maximum trades per day must be an integer of at least 1.");
    }
    if (sizingMode === "FIXED_LOT") {
      const fls = Number(fixedLotSize);
      if (!Number.isFinite(fls) || fls <= 0) {
        errors.push("Fixed lot size must be a finite positive number.");
      }
    }
    return errors;
  }, [
    isLoadingConfig,
    savedConfig,
    riskPerTrade,
    riskRewardRatio,
    maxDailyLoss,
    maxOpenTrades,
    maxTradesPerDay,
    sizingMode,
    fixedLotSize,
  ]);

  const hasUnsavedChanges = useMemo(() => {
    if (!savedConfig) return false;
    const savedMode = savedConfig.sizing_mode === "FIXED_LOT" ? "FIXED_LOT" : "RISK_BASED";
    const savedLot = savedConfig.fixed_lot_size ?? null;
    const currentLot = sizingMode === "FIXED_LOT" ? Number(fixedLotSize) : savedLot;
    return (
      Number(riskPerTrade) !== savedConfig.risk_per_trade ||
      Number(riskRewardRatio) !== savedConfig.risk_reward_ratio ||
      Number(maxDailyLoss) !== savedConfig.max_daily_loss ||
      Number(maxOpenTrades) !== savedConfig.max_open_trades ||
      Number(maxTradesPerDay) !== savedConfig.max_trades_per_day ||
      sizingMode !== savedMode ||
      (sizingMode === "FIXED_LOT" && currentLot !== savedLot)
    );
  }, [
    savedConfig,
    riskPerTrade,
    riskRewardRatio,
    maxDailyLoss,
    maxOpenTrades,
    maxTradesPerDay,
    sizingMode,
    fixedLotSize,
  ]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSaving || validationErrors.length > 0 || savedConfig === null) return;
    setIsSaving(true);
    setConfigError(null);
    setSaveSuccess(null);

    try {
      const res = await fetch(`${API_BASE_URL}/risk/config`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          risk_per_trade: Number(riskPerTrade),
          risk_reward_ratio: Number(riskRewardRatio),
          max_daily_loss: Number(maxDailyLoss),
          max_open_trades: Number(maxOpenTrades),
          max_trades_per_day: Number(maxTradesPerDay),
          sizing_mode: sizingMode,
          fixed_lot_size:
            sizingMode === "FIXED_LOT" ? Number(fixedLotSize) : null,
        }),
      });
      const json = await res.json();
      if (!isMountedRef.current) return;
      if (!res.ok || !json?.success) {
        setConfigError(json?.detail || json?.message || "Failed to save risk configuration.");
        return;
      }
      applyLoadedConfig(json as RiskConfigResponse);
      setSaveSuccess("Risk settings saved to backend and active for subsequent risk assessments.");
    } catch (err) {
      if (!isMountedRef.current) return;
      setConfigError(err instanceof Error ? err.message : "Network error saving risk configuration.");
    } finally {
      if (isMountedRef.current) setIsSaving(false);
    }
  };

  const handleResetDefaults = async () => {
    if (isSaving) return;
    setIsSaving(true);
    setConfigError(null);
    setSaveSuccess(null);

    try {
      const res = await fetch(`${API_BASE_URL}/risk/config/reset`, {
        method: "POST",
      });
      const json = await res.json();
      if (!isMountedRef.current) return;
      if (!res.ok || !json?.success) {
        setConfigError(json?.detail || json?.message || "Failed to restore backend defaults.");
        return;
      }
      applyLoadedConfig(json as RiskConfigResponse);
      setSaveSuccess("Restored official backend DEFAULT_RISK_CONFIG.");
    } catch (err) {
      if (!isMountedRef.current) return;
      setConfigError(err instanceof Error ? err.message : "Network error restoring defaults.");
    } finally {
      if (isMountedRef.current) setIsSaving(false);
    }
  };

  // Account risk derivations
  const currency = snapshot?.currency || "USD";
  const accountMs = parseTimestampMs(snapshot?.timestamp);
  const accountAgeSec =
    accountMs !== null && nowMs !== null ? Math.max(0, (nowMs - accountMs) / 1000) : null;
  const isAccountFresh = accountAgeSec !== null && accountAgeSec <= FRESHNESS_THRESHOLD_SECONDS;

  const dayStartEquity =
    typeof snapshot?.day_start_equity === "number" &&
    Number.isFinite(snapshot.day_start_equity) &&
    snapshot.day_start_equity > 0
      ? snapshot.day_start_equity
      : null;

  const dailyPnl =
    typeof snapshot?.daily_pnl === "number" && Number.isFinite(snapshot.daily_pnl)
      ? snapshot.daily_pnl
      : null;

  const dailyLossPct =
    dayStartEquity !== null && dailyPnl !== null
      ? Math.max(0, (-dailyPnl / dayStartEquity) * 100)
      : null;

  const openPositionsCount = Array.isArray(snapshot?.open_positions)
    ? snapshot.open_positions.length
    : null;
  const tradesToday =
    typeof snapshot?.trades_today === "number" && Number.isFinite(snapshot.trades_today)
      ? snapshot.trades_today
      : null;

  return (
    <div className="min-h-screen bg-[#080d18] text-white flex">
      <Sidebar />

      <main className="flex-1 lg:ml-[250px] p-6 lg:p-8 max-w-[1600px] space-y-6">
        <header className="border-b border-white/[0.07] pb-5 flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-3 flex-wrap">
              <h1 className="text-2xl font-semibold">Risk Management</h1>
              <span
                className={`rounded-full border px-3 py-1 text-xs font-medium ${
                  savedConfig
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                    : "border-slate-700 bg-slate-800 text-slate-300"
                }`}
              >
                {savedConfig
                  ? isDefaultConfig
                    ? "Backend Defaults Active"
                    : "Custom Saved Config Active"
                  : "Loading Backend Config..."}
              </span>
            </div>
            <p className="mt-1 text-sm text-gray-400">
              Persistent backend risk limits used by position sizing and trade risk assessment.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="risk-symbol" className="text-xs text-gray-400">
              Account Context Symbol
            </label>
            <select
              id="risk-symbol"
              value={selectedSymbol}
              onChange={(e) => setSelectedSymbol(e.target.value)}
              className="rounded-lg border border-white/10 bg-[#101827] px-3 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
            >
              {availableSymbols.map((sym) => (
                <option key={sym} value={sym}>
                  {sym}
                </option>
              ))}
            </select>
          </div>
        </header>

        {/* 1. Account Risk Overview */}
        <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-white">1. Account Risk Overview</h2>
              <p className="text-xs text-gray-400">
                Live MT5 account risk context from{" "}
                <code className="text-gray-300">GET /account/snapshot/{selectedSymbol}</code>
              </p>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                !snapshot
                  ? "border-rose-500/30 bg-rose-500/10 text-rose-300"
                  : isAccountFresh
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border-amber-500/30 bg-amber-500/10 text-amber-300"
              }`}
            >
              {!snapshot
                ? snapshotError || "Snapshot Unavailable"
                : isAccountFresh
                ? `Fresh (${Math.round(accountAgeSec ?? 0)}s ago)`
                : `Stale (${accountAgeSec !== null ? `${Math.round(accountAgeSec)}s ago` : "unknown"})`}
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-3">
            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-3">
              <div className="text-xs text-gray-400">Balance</div>
              <div className="text-base font-mono font-semibold mt-1">
                {snapshot ? `${formatNumber(snapshot.balance)} ${currency}` : "—"}
              </div>
            </div>
            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-3">
              <div className="text-xs text-gray-400">Equity</div>
              <div className="text-base font-mono font-semibold mt-1">
                {snapshot ? `${formatNumber(snapshot.equity)} ${currency}` : "—"}
              </div>
            </div>
            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-3">
              <div className="text-xs text-gray-400">Day-Start Equity</div>
              <div className="text-base font-mono font-semibold mt-1">
                {dayStartEquity !== null ? `${formatNumber(dayStartEquity)} ${currency}` : "—"}
              </div>
            </div>
            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-3">
              <div className="text-xs text-gray-400">Daily P/L</div>
              <div
                className={`text-base font-mono font-semibold mt-1 ${
                  dailyPnl === null
                    ? "text-gray-400"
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
            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-3">
              <div className="text-xs text-gray-400">Daily Loss %</div>
              <div className="text-base font-mono font-semibold mt-1">
                {dailyLossPct !== null ? `${dailyLossPct.toFixed(2)}%` : "—"}
              </div>
            </div>
            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-3">
              <div className="text-xs text-gray-400">Open Positions</div>
              <div className="text-base font-mono font-semibold mt-1">
                {openPositionsCount !== null
                  ? `${openPositionsCount} / ${savedConfig?.max_open_trades ?? "—"}`
                  : "—"}
              </div>
            </div>
            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-3">
              <div className="text-xs text-gray-400">Trades Today</div>
              <div className="text-base font-mono font-semibold mt-1">
                {tradesToday !== null
                  ? `${tradesToday} / ${savedConfig?.max_trades_per_day ?? "—"}`
                  : "—"}
              </div>
            </div>
          </div>
        </section>

        {/* 2. Global Risk Settings */}
        <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6 space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-white">2. Global Risk Settings</h2>
              <p className="text-xs text-gray-400 mt-0.5">
                Last saved:{" "}
                <span className="text-gray-200">
                  {configUpdatedAt ? formatDateTime(configUpdatedAt) : "Default (not yet customized)"}
                </span>
              </p>
            </div>
            <button
              type="button"
              onClick={handleResetDefaults}
              disabled={isLoadingConfig || isSaving}
              className="rounded-lg border border-white/10 bg-[#080d18] px-3.5 py-1.5 text-xs font-medium text-gray-200 hover:bg-white/5 disabled:opacity-40 transition"
            >
              Restore Backend Defaults
            </button>
          </div>

          {configError && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
              {configError}
            </div>
          )}

          {saveSuccess && (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-300">
              {saveSuccess}
            </div>
          )}

          {isLoadingConfig || savedConfig === null ? (
            <div className="rounded-lg border border-dashed border-white/10 bg-[#080d18] p-8 text-center text-sm text-gray-400">
              Loading saved risk configuration from backend...
            </div>
          ) : (
            <form onSubmit={handleSave} className="space-y-5">
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-2">
                  <label className="block text-xs font-medium text-gray-200">
                    Position Sizing Mode
                  </label>
                  <select
                    value={sizingMode}
                    onChange={(e) => {
                      setSizingMode(
                        e.target.value === "FIXED_LOT" ? "FIXED_LOT" : "RISK_BASED"
                      );
                      setSaveSuccess(null);
                    }}
                    className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                  >
                    <option value="RISK_BASED">Risk-Based Sizing (%)</option>
                    <option value="FIXED_LOT">Fixed Lot Size</option>
                  </select>
                  <p className="text-[11px] text-gray-400">
                    Active:{" "}
                    <strong className="text-blue-300">
                      {sizingMode === "FIXED_LOT"
                        ? `Fixed Lot (${fixedLotSize || "—"} lot)`
                        : `Risk-Based (${riskPerTrade || "—"}%)`}
                    </strong>
                    . Applied to both backtesting and trade analysis.
                  </p>
                </div>

                {sizingMode === "FIXED_LOT" && (
                  <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-2">
                    <label className="block text-xs font-medium text-gray-200">
                      Fixed Lot Size (lots)
                    </label>
                    <input
                      type="number"
                      min="0.01"
                      step="0.01"
                      value={fixedLotSize}
                      onChange={(e) => {
                        setFixedLotSize(e.target.value);
                        setSaveSuccess(null);
                      }}
                      className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-2 text-sm font-mono text-white focus:outline-none focus:border-blue-500"
                    />
                    <p className="text-[11px] text-gray-400">
                      Must align with symbol MT5 min, max, and volume step. Never silently
                      adjusted.
                    </p>
                  </div>
                )}

                <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-2">
                  <label className="block text-xs font-medium text-gray-200">
                    Risk per Trade (%)
                  </label>
                  <input
                    type="number"
                    min="0.01"
                    max="1"
                    step="0.05"
                    value={riskPerTrade}
                    onChange={(e) => {
                      setRiskPerTrade(e.target.value);
                      setSaveSuccess(null);
                    }}
                    className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-2 text-sm font-mono text-white focus:outline-none focus:border-blue-500"
                  />
                  <p className="text-[11px] text-gray-400">
                    Percentage of account balance risked per trade (0 &lt; x &le; 1.0%). Backend
                    default: {backendDefaults?.risk_per_trade ?? 1}%.
                  </p>
                </div>

                <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-2">
                  <label className="block text-xs font-medium text-gray-200">
                    Risk / Reward Ratio
                  </label>
                  <input
                    type="number"
                    min="0.1"
                    step="0.1"
                    value={riskRewardRatio}
                    onChange={(e) => {
                      setRiskRewardRatio(e.target.value);
                      setSaveSuccess(null);
                    }}
                    className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-2 text-sm font-mono text-white focus:outline-none focus:border-blue-500"
                  />
                  <p className="text-[11px] text-gray-400">
                    Target reward multiple relative to stop-loss distance (&gt; 0). Backend default:{" "}
                    {backendDefaults?.risk_reward_ratio ?? 2}.
                  </p>
                </div>

                <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-2">
                  <label className="block text-xs font-medium text-gray-200">
                    Maximum Daily Loss (%)
                  </label>
                  <input
                    type="number"
                    min="0.01"
                    max="3"
                    step="0.01"
                    value={maxDailyLoss}
                    onChange={(e) => {
                      setMaxDailyLoss(e.target.value);
                      setSaveSuccess(null);
                    }}
                    className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-2 text-sm font-mono text-white focus:outline-none focus:border-blue-500"
                  />
                  <p className="text-[11px] text-gray-400">
                    Daily loss percentage of day-start equity at which new trades are blocked (0 &lt;
                    x &le; 3.0%). Backend default: {backendDefaults?.max_daily_loss ?? 3}%.
                  </p>
                </div>

                <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-2">
                  <label className="block text-xs font-medium text-gray-200">
                    Maximum Open Trades
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="1"
                    value={maxOpenTrades}
                    onChange={(e) => {
                      setMaxOpenTrades(e.target.value);
                      setSaveSuccess(null);
                    }}
                    className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-2 text-sm font-mono text-white focus:outline-none focus:border-blue-500"
                  />
                  <p className="text-[11px] text-gray-400">
                    Maximum concurrent open MT5 positions allowed (integer &ge; 1). Backend default:{" "}
                    {backendDefaults?.max_open_trades ?? 2}.
                  </p>
                </div>

                <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-2">
                  <label className="block text-xs font-medium text-gray-200">
                    Maximum Trades per Day
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="1"
                    value={maxTradesPerDay}
                    onChange={(e) => {
                      setMaxTradesPerDay(e.target.value);
                      setSaveSuccess(null);
                    }}
                    className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-2 text-sm font-mono text-white focus:outline-none focus:border-blue-500"
                  />
                  <p className="text-[11px] text-gray-400">
                    Maximum trades allowed per server trading day (integer &ge; 1). Backend default:{" "}
                    {backendDefaults?.max_trades_per_day ?? 5}.
                  </p>
                </div>
              </div>

              {validationErrors.length > 0 && (
                <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300 space-y-1">
                  {validationErrors.map((err) => (
                    <div key={err}>• {err}</div>
                  ))}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-white/[0.07]">
                <div className="text-xs text-gray-400">
                  Broker min/max volume and volume step are sourced dynamically from MT5 symbol
                  specifications during trade assessment.
                </div>
                <button
                  type="submit"
                  disabled={isSaving || validationErrors.length > 0 || !hasUnsavedChanges}
                  className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-40 disabled:cursor-not-allowed transition"
                >
                  {isSaving ? "Saving..." : "Save Risk Settings"}
                </button>
              </div>
            </form>
          )}
        </section>

        {/* 3. Protection Limits & Current Status */}
        <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6 space-y-4">
          <h2 className="text-base font-semibold text-white">
            3. Protection Limits &amp; Current Status
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-medium text-gray-200">Daily Loss Protection</span>
                <span
                  className={`px-2 py-0.5 rounded font-semibold ${
                    dailyLossPct === null || !savedConfig
                      ? "bg-slate-800 text-slate-300"
                      : dailyLossPct >= savedConfig.max_daily_loss
                      ? "bg-rose-500/15 text-rose-300"
                      : "bg-emerald-500/15 text-emerald-300"
                  }`}
                >
                  {dailyLossPct === null || !savedConfig
                    ? "UNAVAILABLE"
                    : dailyLossPct >= savedConfig.max_daily_loss
                    ? "LIMIT REACHED"
                    : "OK"}
                </span>
              </div>
              <div className="text-gray-400">
                Current:{" "}
                <span className="font-mono text-white">
                  {dailyLossPct !== null ? `${dailyLossPct.toFixed(2)}%` : "—"}
                </span>{" "}
                / Limit:{" "}
                <span className="font-mono text-white">
                  {savedConfig ? `${savedConfig.max_daily_loss}%` : "—"}
                </span>
              </div>
            </div>

            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-medium text-gray-200">Open Positions Limit</span>
                <span
                  className={`px-2 py-0.5 rounded font-semibold ${
                    openPositionsCount === null || !savedConfig
                      ? "bg-slate-800 text-slate-300"
                      : openPositionsCount >= savedConfig.max_open_trades
                      ? "bg-rose-500/15 text-rose-300"
                      : "bg-emerald-500/15 text-emerald-300"
                  }`}
                >
                  {openPositionsCount === null || !savedConfig
                    ? "UNAVAILABLE"
                    : openPositionsCount >= savedConfig.max_open_trades
                    ? "LIMIT REACHED"
                    : "OK"}
                </span>
              </div>
              <div className="text-gray-400">
                Current:{" "}
                <span className="font-mono text-white">{openPositionsCount ?? "—"}</span> / Limit:{" "}
                <span className="font-mono text-white">
                  {savedConfig ? savedConfig.max_open_trades : "—"}
                </span>
              </div>
            </div>

            <div className="rounded-lg border border-white/[0.07] bg-[#080d18] p-4 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-medium text-gray-200">Daily Trade Count Limit</span>
                <span
                  className={`px-2 py-0.5 rounded font-semibold ${
                    tradesToday === null || !savedConfig
                      ? "bg-slate-800 text-slate-300"
                      : tradesToday >= savedConfig.max_trades_per_day
                      ? "bg-rose-500/15 text-rose-300"
                      : "bg-emerald-500/15 text-emerald-300"
                  }`}
                >
                  {tradesToday === null || !savedConfig
                    ? "UNAVAILABLE"
                    : tradesToday >= savedConfig.max_trades_per_day
                    ? "LIMIT REACHED"
                    : "OK"}
                </span>
              </div>
              <div className="text-gray-400">
                Current: <span className="font-mono text-white">{tradesToday ?? "—"}</span> / Limit:{" "}
                <span className="font-mono text-white">
                  {savedConfig ? savedConfig.max_trades_per_day : "—"}
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* 4. Planned Advanced Protections */}
        <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6 space-y-3">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 className="text-base font-semibold text-white">
              4. Planned Advanced Protections
            </h2>
            <span className="rounded-full border border-slate-700 bg-slate-800 px-2.5 py-0.5 text-[11px] text-slate-300">
              Not Yet Implemented in Backend
            </span>
          </div>
          <p className="text-xs text-gray-400">
            The following controls are not currently enforced by the backend risk engine and are
            excluded from active editing to avoid misleading configuration state:
          </p>
          <ul className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs text-gray-400">
            <li className="rounded-lg border border-white/[0.05] bg-[#080d18] p-3">
              <strong className="text-gray-200 block mb-1">Consecutive Loss Limit</strong>
              Planned cooldown/pause after consecutive losing trades. Not enforced yet.
            </li>
            <li className="rounded-lg border border-white/[0.05] bg-[#080d18] p-3">
              <strong className="text-gray-200 block mb-1">Per-Instrument Risk Overrides</strong>
              Planned symbol-specific risk % and max position overrides. Global limits apply to all
              symbols.
            </li>
            <li className="rounded-lg border border-white/[0.05] bg-[#080d18] p-3">
              <strong className="text-gray-200 block mb-1">Emergency Kill Switch</strong>
              Planned backend-enforced execution halt. Broker execution remains disabled via MT5 EA{" "}
              <code className="text-gray-300">EnableTradeExecution=false</code>.
            </li>
          </ul>
        </section>
      </main>
    </div>
  );
}
