"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Sidebar from "../components/Sidebar";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const DEFAULT_SYMBOL = "Volatility 25 Index";
const STRATEGY_TIMEFRAMES = ["M1", "M5", "M15", "H1", "H4"] as const;
const REQUIRED_CANDLES = 50;
const FRESHNESS_THRESHOLD_SECONDS = 15;
const POLL_INTERVAL_MS = 5000;

const DEFAULT_RISK_CONFIG = {
  risk_per_trade: 1.0,
  risk_reward_ratio: 2.0,
  max_daily_loss: 3.0,
  max_open_trades: 2,
  max_trades_per_day: 5,
};

const AVAILABLE_STRATEGIES = [
  {
    id: "smc_multi_timeframe",
    name: "Multi-timeframe SMC",
    decisionTimeframe: "M1",
    requiredTimeframes: ["M1", "M5", "M15", "H1", "H4"],
    description:
      "Hierarchical H4/H1 bias, M15 setup, M5 confirmation, and M1 entry via backend strategy engine.",
  },
] as const;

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
  day_start_equity?: number;
  currency?: string;
  account_mode?: number | string;
  trade_allowed?: boolean;
  daily_pnl?: number;
  trades_today?: number;
  open_positions?: OpenPosition[];
  timestamp?: string | number;
  history_timestamp?: string | number;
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
  entry_price?: number;
  stop_loss?: number;
  take_profit?: number;
  risk_amount?: number;
  created_at?: string;
  updated_at?: string;
  timestamp?: string;
  execution_result?: string | Record<string, unknown>;
  error_message?: string;
  message?: string;
}

interface RiskAssessment {
  status?: string;
  reason?: string;
  entry_price?: number;
  stop_loss?: number;
  take_profit?: number;
  risk_reward_ratio?: number;
  volume?: number;
  risk_amount?: number;
  risk_per_trade?: number;
  [key: string]: unknown;
}

interface StrategyBlock {
  success?: boolean;
  symbol?: string;
  market_bias?: Record<string, unknown> | string | null;
  m15_setup?: Record<string, unknown> | string | null;
  m5_confirmation?: Record<string, unknown> | string | null;
  m1_entry?: Record<string, unknown> | string | null;
  trade_signal?: {
    direction?: string;
    signal?: string;
    entry_price?: number;
    stop_loss?: number;
    take_profit?: number;
    reason?: string;
    [key: string]: unknown;
  } | null;
  message?: string;
}

interface AnalyzeResponse {
  success?: boolean;
  status?: string;
  stage?: string;
  symbol?: string;
  account_mode?: number | string;
  strategy?: StrategyBlock;
  risk_assessment?: RiskAssessment;
  execution_instruction?: Record<string, unknown>;
  message?: string;
  tick_age_seconds?: number;
  account_age_seconds?: number;
  history_age_seconds?: number;
  candles_available?: Record<string, number> | number;
  candles_required?: number;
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

function formatTimestamp(raw: string | number | undefined | null): string {
  const ms = parseTimestampMs(raw);
  if (ms === null) return "—";
  return new Date(ms).toLocaleString();
}

function formatNumber(val: unknown, decimals = 2): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function formatPrice(val: unknown): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toFixed(5).replace(/\.?0+$/, (m) => (m.startsWith(".") ? ".00" : ""));
}

function getAccountModeLabel(mode: number | string | undefined): {
  label: string;
  isDemo: boolean;
  tone: "green" | "amber" | "red" | "slate";
} {
  if (mode === 0 || mode === "0" || String(mode).toUpperCase() === "DEMO") {
    return { label: "DEMO", isDemo: true, tone: "green" };
  }
  if (mode === 1 || mode === "1" || String(mode).toUpperCase() === "CONTEST") {
    return { label: "CONTEST", isDemo: false, tone: "amber" };
  }
  if (mode === 2 || mode === "2" || String(mode).toUpperCase() === "LIVE") {
    return { label: "LIVE", isDemo: false, tone: "red" };
  }
  return { label: "UNAVAILABLE", isDemo: false, tone: "slate" };
}

function normalizePositionDirection(pos: OpenPosition): string {
  if (pos.direction) return String(pos.direction).toUpperCase();
  if (pos.type === 0 || String(pos.type).toUpperCase() === "BUY") return "BUY";
  if (pos.type === 1 || String(pos.type).toUpperCase() === "SELL") return "SELL";
  return pos.type !== undefined ? String(pos.type) : "—";
}

function summarizeStageValue(val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "string" || typeof val === "number" || typeof val === "boolean") {
    return String(val);
  }
  if (typeof val === "object") {
    const obj = val as Record<string, unknown>;
    const parts: string[] = [];
    for (const key of ["bias", "direction", "status", "signal", "setup", "confirmed", "valid", "reason", "message"]) {
      if (obj[key] !== undefined && obj[key] !== null && obj[key] !== "") {
        parts.push(`${key}: ${String(obj[key])}`);
      }
    }
    if (parts.length > 0) return parts.join(" · ");
    try {
      return JSON.stringify(obj);
    } catch {
      return "Available";
    }
  }
  return String(val);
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
  const [selectedSymbol, setSelectedSymbol] = useState<string>(DEFAULT_SYMBOL);
  const [availableSymbols, setAvailableSymbols] = useState<string[]>([DEFAULT_SYMBOL]);
  const [selectedStrategyId, setSelectedStrategyId] = useState<string>(AVAILABLE_STRATEGIES[0].id);
  const [activeChartTimeframe, setActiveChartTimeframe] = useState<string>("M1");

  // Risk configuration state initialized from backend DEFAULT_RISK_CONFIG
  const [riskPerTrade, setRiskPerTrade] = useState<string>(String(DEFAULT_RISK_CONFIG.risk_per_trade));
  const [riskRewardRatio, setRiskRewardRatio] = useState<string>(String(DEFAULT_RISK_CONFIG.risk_reward_ratio));
  const [maxDailyLoss, setMaxDailyLoss] = useState<string>(String(DEFAULT_RISK_CONFIG.max_daily_loss));
  const [maxOpenTrades, setMaxOpenTrades] = useState<string>(String(DEFAULT_RISK_CONFIG.max_open_trades));
  const [maxTradesPerDay, setMaxTradesPerDay] = useState<string>(String(DEFAULT_RISK_CONFIG.max_trades_per_day));

  // Monitoring lifecycle (UI polling)
  const [isMonitoring, setIsMonitoring] = useState<boolean>(true);
  const [isInitialLoading, setIsInitialLoading] = useState<boolean>(true);
  const [lastUpdatedMs, setLastUpdatedMs] = useState<number | null>(null);
  const [nowMs, setNowMs] = useState<number | null>(null);

  // Backend feed state
  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
  const [feedError, setFeedError] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<AccountSnapshot | null>(null);
  const [snapshotError, setSnapshotError] = useState<string | null>(null);
  const [tick, setTick] = useState<MarketTick | null>(null);
  const [tickError, setTickError] = useState<string | null>(null);
  const [candleCounts, setCandleCounts] = useState<Record<string, number | null>>({
    M1: null,
    M5: null,
    M15: null,
    H1: null,
    H4: null,
  });
  const [pendingInstructions, setPendingInstructions] = useState<ExecutionInstructionRecord[]>([]);
  const [pendingError, setPendingError] = useState<string | null>(null);
  const [executionHistory, setExecutionHistory] = useState<ExecutionInstructionRecord[]>([]);
  const [historyError, setHistoryError] = useState<string | null>(null);

  // Explicit strategy analysis trigger state (POST /trade/analyze/{symbol})
  const [showAnalyzeConfirm, setShowAnalyzeConfirm] = useState<boolean>(false);
  const [isAnalyzing, setIsAnalyzing] = useState<boolean>(false);
  const [analysisResult, setAnalysisResult] = useState<AnalyzeResponse | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [analysisUpdatedMs, setAnalysisUpdatedMs] = useState<number | null>(null);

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

  const selectedStrategy = useMemo(
    () => AVAILABLE_STRATEGIES.find((s) => s.id === selectedStrategyId) ?? AVAILABLE_STRATEGIES[0],
    [selectedStrategyId]
  );

  // Validate risk inputs against backend risk_manager.validate_risk_config bounds
  const riskValidationErrors = useMemo(() => {
    const errors: string[] = [];
    const rpt = Number(riskPerTrade);
    const rr = Number(riskRewardRatio);
    const mdl = Number(maxDailyLoss);
    const mot = Number(maxOpenTrades);
    const mtpd = Number(maxTradesPerDay);

    if (!Number.isFinite(rpt) || rpt <= 0 || rpt > 1.0) {
      errors.push("Risk per trade must be > 0% and <= 1.0% (backend hard cap).");
    }
    if (!Number.isFinite(rr) || rr <= 0) {
      errors.push("Risk/Reward ratio must be > 0.");
    }
    if (!Number.isFinite(mdl) || mdl <= 0 || mdl > 3.0) {
      errors.push("Max daily loss must be > 0% and <= 3.0% (backend hard cap).");
    }
    if (!Number.isInteger(mot) || mot < 1) {
      errors.push("Max open trades must be a whole number >= 1.");
    }
    if (!Number.isInteger(mtpd) || mtpd < 1) {
      errors.push("Max trades per day must be a whole number >= 1.");
    }
    return errors;
  }, [riskPerTrade, riskRewardRatio, maxDailyLoss, maxOpenTrades, maxTradesPerDay]);

  const riskDiffersFromServerDefault = useMemo(() => {
    return (
      Number(riskPerTrade) !== DEFAULT_RISK_CONFIG.risk_per_trade ||
      Number(riskRewardRatio) !== DEFAULT_RISK_CONFIG.risk_reward_ratio ||
      Number(maxDailyLoss) !== DEFAULT_RISK_CONFIG.max_daily_loss ||
      Number(maxOpenTrades) !== DEFAULT_RISK_CONFIG.max_open_trades ||
      Number(maxTradesPerDay) !== DEFAULT_RISK_CONFIG.max_trades_per_day
    );
  }, [riskPerTrade, riskRewardRatio, maxDailyLoss, maxOpenTrades, maxTradesPerDay]);

  const handleResetRiskDefaults = () => {
    setRiskPerTrade(String(DEFAULT_RISK_CONFIG.risk_per_trade));
    setRiskRewardRatio(String(DEFAULT_RISK_CONFIG.risk_reward_ratio));
    setMaxDailyLoss(String(DEFAULT_RISK_CONFIG.max_daily_loss));
    setMaxOpenTrades(String(DEFAULT_RISK_CONFIG.max_open_trades));
    setMaxTradesPerDay(String(DEFAULT_RISK_CONFIG.max_trades_per_day));
  };

  const fetchMonitoringFeeds = useCallback(
    async (symbol: string, signal: AbortSignal, gen: number) => {
      const encodedSymbol = encodeURIComponent(symbol);
      try {
        const [healthRes, ticksRes, tickRes, snapRes, pendingRes, historyRes, ...candleResponses] =
          await Promise.allSettled([
            fetch(`${API_BASE_URL}/health`, { signal }),
            fetch(`${API_BASE_URL}/market/ticks`, { signal }),
            fetch(`${API_BASE_URL}/market/tick/${encodedSymbol}`, { signal }),
            fetch(`${API_BASE_URL}/account/snapshot/${encodedSymbol}`, { signal }),
            fetch(`${API_BASE_URL}/execution/pending/${encodedSymbol}`, { signal }),
            fetch(`${API_BASE_URL}/execution/history`, { signal }),
            ...STRATEGY_TIMEFRAMES.map((tf) =>
              fetch(`${API_BASE_URL}/market/candles/${encodedSymbol}/${tf}`, { signal })
            ),
          ]);

        if (!isMountedRef.current || signal.aborted || gen !== requestGenRef.current) {
          return;
        }

        // Health
        if (healthRes.status === "fulfilled" && healthRes.value.ok) {
          setBackendHealthy(true);
          setFeedError(null);
        } else {
          setBackendHealthy(false);
          setFeedError("FastAPI backend is unreachable or unhealthy.");
        }

        // Available symbols from /market/ticks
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

        // Market tick for selected symbol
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

        // Account snapshot for selected symbol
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

        // Pending execution instructions for selected symbol
        if (pendingRes.status === "fulfilled" && pendingRes.value.ok) {
          const pendingJson = await pendingRes.value.json();
          if (pendingJson?.success && Array.isArray(pendingJson?.instructions)) {
            setPendingInstructions(pendingJson.instructions);
            setPendingError(null);
          } else {
            setPendingInstructions([]);
            setPendingError(pendingJson?.message || "Pending instructions unavailable.");
          }
        } else {
          setPendingInstructions([]);
          setPendingError("Failed to fetch pending execution instructions.");
        }

        // Execution history
        if (historyRes.status === "fulfilled" && historyRes.value.ok) {
          const histJson = await historyRes.value.json();
          if (histJson?.success && Array.isArray(histJson?.history)) {
            setExecutionHistory(histJson.history);
            setHistoryError(null);
          } else {
            setExecutionHistory([]);
            setHistoryError(histJson?.message || "Execution history unavailable.");
          }
        } else {
          setHistoryError("Failed to fetch execution history.");
        }

        // Candle counts across M1, M5, M15, H1, H4
        const nextCounts: Record<string, number | null> = {
          M1: null,
          M5: null,
          M15: null,
          H1: null,
          H4: null,
        };
        await Promise.all(
          STRATEGY_TIMEFRAMES.map(async (tf, idx) => {
            const res = candleResponses[idx];
            if (res?.status === "fulfilled" && res.value.ok) {
              try {
                const cJson = await res.value.json();
                if (cJson?.success && Array.isArray(cJson?.data?.candles)) {
                  nextCounts[tf] = cJson.data.candles.length;
                } else if (typeof cJson?.data?.count === "number") {
                  nextCounts[tf] = cJson.data.count;
                }
              } catch {
                nextCounts[tf] = null;
              }
            }
          })
        );

        if (!isMountedRef.current || signal.aborted || gen !== requestGenRef.current) {
          return;
        }
        setCandleCounts(nextCounts);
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

  // Sequential polling loop when monitoring is active + immediate fetch on symbol change
  useEffect(() => {
    const gen = ++requestGenRef.current;
    const controller = new AbortController();
    let timeoutId: ReturnType<typeof setTimeout> | null = null;

    const runLoop = async () => {
      await fetchMonitoringFeeds(selectedSymbol, controller.signal, gen);
      if (
        isMonitoring &&
        isMountedRef.current &&
        !controller.signal.aborted &&
        gen === requestGenRef.current
      ) {
        timeoutId = setTimeout(runLoop, POLL_INTERVAL_MS);
      }
    };

    runLoop();

    return () => {
      controller.abort();
      if (timeoutId) clearTimeout(timeoutId);
    };
  }, [selectedSymbol, isMonitoring, fetchMonitoringFeeds]);

  const handleRunAnalysis = async () => {
    if (isAnalyzing) return;
    setShowAnalyzeConfirm(false);
    setIsAnalyzing(true);
    setAnalysisError(null);
    const targetSymbol = selectedSymbol;
    const genAtStart = requestGenRef.current;

    try {
      const res = await fetch(
        `${API_BASE_URL}/trade/analyze/${encodeURIComponent(targetSymbol)}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        }
      );
      const data: AnalyzeResponse = await res.json();
      if (!isMountedRef.current || genAtStart !== requestGenRef.current) return;
      setAnalysisResult(data);
      setAnalysisUpdatedMs(Date.now());
      if (!res.ok) {
        setAnalysisError(data?.message || `Analysis request failed (HTTP ${res.status}).`);
      }
      // Refresh feeds immediately so any queued instruction or updated snapshot appears
      const refreshController = new AbortController();
      await fetchMonitoringFeeds(targetSymbol, refreshController.signal, requestGenRef.current);
    } catch (err) {
      if (!isMountedRef.current || genAtStart !== requestGenRef.current) return;
      setAnalysisError(err instanceof Error ? err.message : "Failed to run strategy analysis.");
    } finally {
      if (isMountedRef.current) {
        setIsAnalyzing(false);
      }
    }
  };

  // Derived account & market metrics
  const tickMs = parseTimestampMs(tick?.timestamp);
  const tickAgeSec = tickMs !== null && nowMs !== null ? Math.max(0, (nowMs - tickMs) / 1000) : null;
  const isTickFresh = tickAgeSec !== null && tickAgeSec <= FRESHNESS_THRESHOLD_SECONDS;

  const accountMs = parseTimestampMs(snapshot?.timestamp);
  const accountAgeSec =
    accountMs !== null && nowMs !== null ? Math.max(0, (nowMs - accountMs) / 1000) : null;
  const isAccountFresh = accountAgeSec !== null && accountAgeSec <= FRESHNESS_THRESHOLD_SECONDS;

  const historyMs = parseTimestampMs(snapshot?.history_timestamp);
  const historyAgeSec =
    historyMs !== null && nowMs !== null ? Math.max(0, (nowMs - historyMs) / 1000) : null;
  const isHistoryFresh = historyAgeSec !== null && historyAgeSec <= FRESHNESS_THRESHOLD_SECONDS;

  const accountMode = getAccountModeLabel(snapshot?.account_mode);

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

  // Explicit readiness & blocking reasons matching backend /trade/analyze/{symbol}
  const blockingReasons = useMemo(() => {
    const reasons: string[] = [];
    if (backendHealthy === false) {
      reasons.push("Backend API is unreachable.");
    }
    if (!tick) {
      reasons.push(tickError || "Market tick is unavailable.");
    } else if (!isTickFresh) {
      reasons.push(
        `Market tick is stale (${Math.round(tickAgeSec ?? 0)}s old; max ${FRESHNESS_THRESHOLD_SECONDS}s).`
      );
    }

    if (!snapshot) {
      reasons.push(snapshotError || "MT5 account snapshot is unavailable.");
    } else {
      if (!accountMode.isDemo) {
        reasons.push(`Account mode is ${accountMode.label}; backend requires DEMO mode.`);
      }
      if (!snapshot.trade_allowed) {
        reasons.push("MT5 trade_allowed is false.");
      }
      if (!isAccountFresh) {
        reasons.push(
          `Account snapshot is stale (${accountAgeSec !== null ? `${Math.round(accountAgeSec)}s` : "unknown age"}; max ${FRESHNESS_THRESHOLD_SECONDS}s).`
        );
      }
      if (!isHistoryFresh) {
        reasons.push(
          `Account history snapshot is stale (${historyAgeSec !== null ? `${Math.round(historyAgeSec)}s` : "unknown age"}; max ${FRESHNESS_THRESHOLD_SECONDS}s).`
        );
      }
      const dailyPnl =
        typeof snapshot.daily_pnl === "number" && Number.isFinite(snapshot.daily_pnl)
          ? snapshot.daily_pnl
          : null;
      const dayStartEquity =
        typeof snapshot.day_start_equity === "number" &&
        Number.isFinite(snapshot.day_start_equity) &&
        snapshot.day_start_equity > 0
          ? snapshot.day_start_equity
          : null;
      const maxLossPct = Number(maxDailyLoss);

      if (dayStartEquity === null) {
        reasons.push(
          "Account day_start_equity is missing or non-positive; daily loss readiness is unavailable."
        );
      } else if (dailyPnl === null) {
        reasons.push("Account daily_pnl is missing or invalid; daily loss readiness is unavailable.");
      } else if (Number.isFinite(maxLossPct)) {
        const dailyLossPercentage = Math.max(0, (-dailyPnl / dayStartEquity) * 100);
        if (dailyLossPercentage >= maxLossPct) {
          reasons.push(
            `Daily loss limit reached (${dailyLossPercentage.toFixed(2)}% >= ${maxLossPct.toFixed(2)}% limit).`
          );
        }
      }
      const maxOpen = Number(maxOpenTrades);
      if (Number.isInteger(maxOpen) && openPositions.length >= maxOpen) {
        reasons.push(`Max open positions reached (${openPositions.length}/${maxOpen}).`);
      }
      const tradesToday = typeof snapshot.trades_today === "number" ? snapshot.trades_today : null;
      const maxDaily = Number(maxTradesPerDay);
      if (tradesToday !== null && Number.isInteger(maxDaily) && tradesToday >= maxDaily) {
        reasons.push(`Max trades per day reached (${tradesToday}/${maxDaily}).`);
      }
    }

    const missingTimeframes = STRATEGY_TIMEFRAMES.filter((tf) => {
      const count = candleCounts[tf];
      return count === null || count < REQUIRED_CANDLES;
    });
    if (missingTimeframes.length > 0) {
      reasons.push(
        `Insufficient candles (< ${REQUIRED_CANDLES}) on: ${missingTimeframes
          .map((tf) => `${tf} (${candleCounts[tf] ?? 0})`)
          .join(", ")}.`
      );
    }

    if (riskValidationErrors.length > 0) {
      reasons.push(...riskValidationErrors);
    }

    return reasons;
  }, [
    backendHealthy,
    tick,
    tickError,
    isTickFresh,
    tickAgeSec,
    snapshot,
    snapshotError,
    accountMode,
    isAccountFresh,
    accountAgeSec,
    isHistoryFresh,
    historyAgeSec,
    maxDailyLoss,
    maxOpenTrades,
    openPositions.length,
    maxTradesPerDay,
    candleCounts,
    riskValidationErrors,
  ]);

  const strategyStatusBadge = useMemo(() => {
    if (!isMonitoring) {
      return { label: "STOPPED", classes: "bg-slate-800 text-slate-300 border-slate-700" };
    }
    if (blockingReasons.length > 0) {
      return { label: "BLOCKED", classes: "bg-rose-500/15 text-rose-300 border-rose-500/30" };
    }
    if (isMonitoring) {
      return { label: "READY · MONITORING", classes: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" };
    }
    return { label: "MONITORING", classes: "bg-blue-500/15 text-blue-300 border-blue-500/30" };
  }, [isMonitoring, blockingReasons.length]);

  const currency = snapshot?.currency || "USD";

  return (
    <div className="min-h-screen bg-[#0a101d] text-slate-100 flex">
      <Sidebar />

      <main className="flex-1 ml-[250px] p-6 lg:p-8 max-w-[1600px]">
        {/* Header */}
        <header className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 pb-6 border-b border-slate-800">
          <div>
            <div className="flex items-center gap-3 flex-wrap">
              <h1 className="text-2xl font-bold tracking-tight text-white">
                Trade Control Centre
              </h1>
              <span
                className={`px-2.5 py-1 text-xs font-semibold rounded-full border ${strategyStatusBadge.classes}`}
              >
                {strategyStatusBadge.label}
              </span>
              <span className="px-2.5 py-1 text-xs font-medium rounded-full bg-amber-500/10 text-amber-300 border border-amber-500/25">
                MT5 EA Execution Controlled Externally
              </span>
            </div>
            <p className="text-sm text-slate-400 mt-1">
              Configure, monitor readiness, and run strategy analysis for {selectedSymbol}.
            </p>
          </div>

          <div className="flex items-center gap-3 flex-wrap">
            <div className="text-xs text-slate-400 mr-2">
              {lastUpdatedMs
                ? `Last poll: ${formatAgeSeconds(lastUpdatedMs, nowMs)}`
                : isInitialLoading
                ? "Connecting..."
                : "Not polled yet"}
            </div>
            {isMonitoring ? (
              <button
                type="button"
                onClick={() => setIsMonitoring(false)}
                className="px-4 py-2 rounded-lg text-sm font-semibold bg-rose-600/20 text-rose-300 border border-rose-500/40 hover:bg-rose-600/30 transition"
              >
                Stop Monitoring
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setIsMonitoring(true)}
                className="px-4 py-2 rounded-lg text-sm font-semibold bg-emerald-600 text-white hover:bg-emerald-500 transition"
              >
                Start Monitoring
              </button>
            )}

            <button
              type="button"
              onClick={() => setShowAnalyzeConfirm(true)}
              disabled={isAnalyzing}
              className="px-4 py-2 rounded-lg text-sm font-semibold bg-blue-600 text-white hover:bg-blue-500 disabled:opacity-50 disabled:cursor-not-allowed transition"
            >
              {isAnalyzing ? "Analyzing..." : "Analyze & Queue Approved Trade"}
            </button>
          </div>
        </header>

        {showAnalyzeConfirm && (
          <section className="mt-5 rounded-xl border border-amber-500/40 bg-amber-950/25 p-4 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
              <div className="space-y-1">
                <h2 className="text-sm font-semibold text-amber-300">
                  Confirm Strategy Analysis for {selectedSymbol}
                </h2>
                <p className="text-xs text-slate-200">
                  This sends{" "}
                  <code className="text-amber-200">POST /trade/analyze/{selectedSymbol}</code>{" "}
                  using backend DEMO-only and <code className="text-amber-200">DEFAULT_RISK_CONFIG</code>{" "}
                  checks. If the strategy and risk assessment approve a setup, it will create a{" "}
                  <strong className="text-amber-200">PENDING</strong> execution instruction in{" "}
                  <code className="text-amber-200">execution.db</code>. Creating a PENDING
                  instruction does <strong>not</strong> itself place a broker order (actual order
                  placement is governed separately by MT5 EA{" "}
                  <code className="text-amber-200">EnableTradeExecution</code>).
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => setShowAnalyzeConfirm(false)}
                  disabled={isAnalyzing}
                  className="px-3 py-1.5 rounded-lg text-xs font-medium border border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700 disabled:opacity-50 transition"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleRunAnalysis}
                  disabled={isAnalyzing}
                  className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-blue-600 text-white hover:bg-blue-500 disabled:opacity-50 disabled:cursor-not-allowed transition"
                >
                  {isAnalyzing ? "Running..." : "Confirm & Run Analysis"}
                </button>
              </div>
            </div>
          </section>
        )}

        {/* Honest Capability & Safety Notice */}
        <section className="mt-5 rounded-xl border border-blue-500/25 bg-blue-950/20 p-4 text-xs text-slate-300 space-y-1">
          <div className="font-semibold text-blue-300">
            Monitoring &amp; Analysis Scope
          </div>
          <p>
            <strong>Start / Stop Monitoring</strong> controls live frontend polling of MT5 account,
            market tick, candle, pending instruction, and execution history feeds — the backend
            does not expose an automated strategy daemon start/stop endpoint.{" "}
            <strong>Analyze &amp; Queue Approved Trade</strong> calls{" "}
            <code className="text-blue-200">POST /trade/analyze/{selectedSymbol}</code> after
            explicit confirmation; if the backend returns{" "}
            <code className="text-emerald-300">APPROVED</code>, it queues a{" "}
            <code className="text-slate-200">PENDING</code> instruction in{" "}
            <code className="text-slate-200">execution.db</code> (MT5 EA{" "}
            <code className="text-slate-200">EnableTradeExecution</code> governs actual broker order
            placement).
          </p>
        </section>

        {feedError && (
          <div className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
            {feedError}
          </div>
        )}

        {/* Main Grid: Configuration + Account & Market Readiness */}
        <div className="mt-6 grid grid-cols-1 xl:grid-cols-12 gap-6">
          {/* Section A: Strategy Configuration */}
          <section className="xl:col-span-5 rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-white">Strategy Configuration</h2>
              <button
                type="button"
                onClick={handleResetRiskDefaults}
                className="text-xs text-blue-400 hover:text-blue-300 transition"
              >
                Reset Backend Defaults
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1.5">
                  Instrument
                </label>
                <select
                  value={selectedSymbol}
                  onChange={(e) => {
                    setSelectedSymbol(e.target.value);
                    setIsInitialLoading(true);
                    setShowAnalyzeConfirm(false);
                    setAnalysisResult(null);
                    setAnalysisError(null);
                  }}
                  className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                >
                  {availableSymbols.map((sym) => (
                    <option key={sym} value={sym}>
                      {sym}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1.5">
                  Strategy
                </label>
                <select
                  value={selectedStrategyId}
                  onChange={(e) => setSelectedStrategyId(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                >
                  {AVAILABLE_STRATEGIES.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3 space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">Active Chart Timeframe</span>
                <div className="flex gap-1.5">
                  {STRATEGY_TIMEFRAMES.map((tf) => (
                    <button
                      key={tf}
                      type="button"
                      onClick={() => setActiveChartTimeframe(tf)}
                      className={`px-2 py-0.5 rounded text-xs font-medium transition ${
                        activeChartTimeframe === tf
                          ? "bg-blue-600 text-white"
                          : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                      }`}
                    >
                      {tf}
                    </button>
                  ))}
                </div>
              </div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">Required Strategy Timeframes</span>
                <span className="text-slate-200 font-mono">
                  {selectedStrategy.requiredTimeframes.join(" · ")} (Decision:{" "}
                  {selectedStrategy.decisionTimeframe})
                </span>
              </div>
              <p className="text-xs text-slate-400">{selectedStrategy.description}</p>
            </div>

            {/* Risk Management Settings */}
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Risk / Trade (%)</label>
                <input
                  type="number"
                  min="0.01"
                  max="1"
                  step="0.05"
                  value={riskPerTrade}
                  onChange={(e) => setRiskPerTrade(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Risk / Reward</label>
                <input
                  type="number"
                  min="0.1"
                  step="0.1"
                  value={riskRewardRatio}
                  onChange={(e) => setRiskRewardRatio(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Max Daily Loss (%)</label>
                <input
                  type="number"
                  min="0.01"
                  max="3"
                  step="0.01"
                  value={maxDailyLoss}
                  onChange={(e) => setMaxDailyLoss(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Max Open Trades</label>
                <input
                  type="number"
                  min="1"
                  step="1"
                  value={maxOpenTrades}
                  onChange={(e) => setMaxOpenTrades(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Max Trades / Day</label>
                <input
                  type="number"
                  min="1"
                  step="1"
                  value={maxTradesPerDay}
                  onChange={(e) => setMaxTradesPerDay(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-[#0a101d] px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                />
              </div>
            </div>

            {riskDiffersFromServerDefault && (
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                Note: <code className="text-amber-100">POST /trade/analyze/{selectedSymbol}</code>{" "}
                enforces backend <code className="text-amber-100">DEFAULT_RISK_CONFIG</code> (1.0%
                risk, 2.0 R:R, 3.0% max daily loss, 2 max open, 5/day). Local edits update
                readiness checks below but are not sent to the analysis endpoint.
              </div>
            )}

            {riskValidationErrors.length > 0 && (
              <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300 space-y-1">
                {riskValidationErrors.map((err) => (
                  <div key={err}>• {err}</div>
                ))}
              </div>
            )}
          </section>

          {/* Section B: Account & Market Readiness */}
          <section className="xl:col-span-7 rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-4">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h2 className="text-base font-semibold text-white">
                Account &amp; Market Readiness
              </h2>
              <div className="flex items-center gap-2 flex-wrap">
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
                    snapshot?.trade_allowed
                      ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                      : "bg-rose-500/15 text-rose-300 border-rose-500/30"
                  }`}
                >
                  {snapshot
                    ? snapshot.trade_allowed
                      ? "Trading Allowed"
                      : "Trading Disabled"
                    : "Permission Unknown"}
                </span>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-xs text-slate-400">Balance</div>
                <div className="text-base font-semibold text-white mt-0.5">
                  {snapshot ? `${formatNumber(snapshot.balance)} ${currency}` : "—"}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-xs text-slate-400">Equity</div>
                <div className="text-base font-semibold text-white mt-0.5">
                  {snapshot ? `${formatNumber(snapshot.equity)} ${currency}` : "—"}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-xs text-slate-400">Free Margin</div>
                <div className="text-base font-semibold text-white mt-0.5">
                  {snapshot ? `${formatNumber(snapshot.free_margin)} ${currency}` : "—"}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-xs text-slate-400">Used Margin</div>
                <div className="text-base font-semibold text-white mt-0.5">
                  {usedMargin !== null ? `${formatNumber(usedMargin)} ${currency}` : "—"}
                </div>
              </div>

              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-xs text-slate-400">Current Bid</div>
                <div className="text-base font-mono font-semibold text-emerald-300 mt-0.5">
                  {formatPrice(tick?.bid)}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                <div className="text-xs text-slate-400">Current Ask</div>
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
                <div className="text-xs text-slate-400">Snapshot Freshness</div>
                <div
                  className={`text-sm font-semibold mt-1 ${
                    isAccountFresh && isTickFresh ? "text-emerald-300" : "text-amber-300"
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

            {/* Candle Buffers */}
            <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
              <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
                <span>Timeframe Candle Buffers (Min {REQUIRED_CANDLES} required)</span>
                <span>
                  Daily P&amp;L:{" "}
                  <strong className="text-slate-200">
                    {snapshot ? `${formatNumber(snapshot.daily_pnl)} ${currency}` : "—"}
                  </strong>{" "}
                  · Trades Today:{" "}
                  <strong className="text-slate-200">{snapshot?.trades_today ?? "—"}</strong>
                </span>
              </div>
              <div className="grid grid-cols-5 gap-2">
                {STRATEGY_TIMEFRAMES.map((tf) => {
                  const count = candleCounts[tf];
                  const ok = count !== null && count >= REQUIRED_CANDLES;
                  return (
                    <div
                      key={tf}
                      className={`rounded-md border px-2.5 py-1.5 text-center ${
                        ok
                          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                          : "border-slate-700 bg-slate-900 text-slate-400"
                      }`}
                    >
                      <div className="text-xs font-semibold">{tf}</div>
                      <div className="text-xs font-mono">{count ?? "—"}</div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Readiness / Blocking Reasons */}
            {blockingReasons.length > 0 ? (
              <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3.5 space-y-1">
                <div className="text-xs font-semibold text-rose-300 uppercase tracking-wider">
                  Strategy Blocked — {blockingReasons.length} issue(s)
                </div>
                <ul className="text-xs text-rose-200 space-y-1 list-disc list-inside">
                  {blockingReasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </div>
            ) : (
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-300">
                All readiness checks passed: DEMO account, fresh tick/snapshot (&le;{" "}
                {FRESHNESS_THRESHOLD_SECONDS}s), sufficient candles, and valid risk configuration.
              </div>
            )}
          </section>
        </div>

        {/* Section C: Strategy Analysis */}
        <section className="mt-6 rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-white">Latest Strategy Analysis</h2>
              <p className="text-xs text-slate-400">
                Direct output from <code className="text-slate-300">POST /trade/analyze/{selectedSymbol}</code>
                {analysisUpdatedMs ? ` · Updated ${formatAgeSeconds(analysisUpdatedMs, nowMs)}` : ""}
              </p>
            </div>
            {analysisResult && (
              <span
                className={`px-3 py-1 rounded-full text-xs font-semibold border self-start ${
                  analysisResult.status === "APPROVED"
                    ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                    : analysisResult.status === "NO_TRADE"
                    ? "bg-slate-800 text-slate-300 border-slate-700"
                    : "bg-rose-500/15 text-rose-300 border-rose-500/30"
                }`}
              >
                {analysisResult.status || analysisResult.stage || "RESULT"}
              </span>
            )}
          </div>

          {analysisError && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
              {analysisError}
            </div>
          )}

          {!analysisResult ? (
            <div className="rounded-lg border border-dashed border-slate-700 bg-[#0a101d] p-6 text-center text-sm text-slate-400">
              Click <strong>Analyze &amp; Queue Approved Trade</strong> above to evaluate{" "}
              <span className="text-slate-200">{selectedSymbol}</span> using the backend SMC
              strategy engine.
            </div>
          ) : (
            <div className="space-y-4">
              {analysisResult.message && (
                <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3 text-sm text-slate-200">
                  <span className="text-xs uppercase tracking-wider text-slate-400 mr-2">
                    Message:
                  </span>
                  {analysisResult.message}
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
                <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                  <div className="text-xs text-slate-400">H4/H1 Market Bias</div>
                  <div className="text-xs text-slate-200 mt-1 break-words">
                    {summarizeStageValue(analysisResult.strategy?.market_bias)}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                  <div className="text-xs text-slate-400">M15 Setup</div>
                  <div className="text-xs text-slate-200 mt-1 break-words">
                    {summarizeStageValue(analysisResult.strategy?.m15_setup)}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                  <div className="text-xs text-slate-400">M5 Confirmation</div>
                  <div className="text-xs text-slate-200 mt-1 break-words">
                    {summarizeStageValue(analysisResult.strategy?.m5_confirmation)}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                  <div className="text-xs text-slate-400">M1 Entry</div>
                  <div className="text-xs text-slate-200 mt-1 break-words">
                    {summarizeStageValue(analysisResult.strategy?.m1_entry)}
                  </div>
                </div>
              </div>

              {(analysisResult.strategy?.trade_signal || analysisResult.risk_assessment) && (
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                  <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                    <div className="text-xs text-slate-400">Direction</div>
                    <div className="text-sm font-semibold text-white mt-0.5">
                      {analysisResult.strategy?.trade_signal?.direction ||
                        analysisResult.strategy?.trade_signal?.signal ||
                        "—"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                    <div className="text-xs text-slate-400">Entry Price</div>
                    <div className="text-sm font-mono text-white mt-0.5">
                      {formatPrice(
                        analysisResult.risk_assessment?.entry_price ??
                          analysisResult.strategy?.trade_signal?.entry_price
                      )}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                    <div className="text-xs text-slate-400">Stop Loss</div>
                    <div className="text-sm font-mono text-rose-300 mt-0.5">
                      {formatPrice(
                        analysisResult.risk_assessment?.stop_loss ??
                          analysisResult.strategy?.trade_signal?.stop_loss
                      )}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                    <div className="text-xs text-slate-400">Take Profit</div>
                    <div className="text-sm font-mono text-emerald-300 mt-0.5">
                      {formatPrice(
                        analysisResult.risk_assessment?.take_profit ??
                          analysisResult.strategy?.trade_signal?.take_profit
                      )}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                    <div className="text-xs text-slate-400">Risk / Reward</div>
                    <div className="text-sm font-mono text-white mt-0.5">
                      {analysisResult.risk_assessment?.risk_reward_ratio !== undefined
                        ? `1 : ${analysisResult.risk_assessment.risk_reward_ratio}`
                        : "—"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-[#0a101d] p-3">
                    <div className="text-xs text-slate-400">Lot / Risk Amount</div>
                    <div className="text-sm font-mono text-white mt-0.5">
                      {analysisResult.risk_assessment?.volume !== undefined
                        ? `${analysisResult.risk_assessment.volume} lots`
                        : "—"}{" "}
                      {analysisResult.risk_assessment?.risk_amount !== undefined
                        ? `($${formatNumber(analysisResult.risk_assessment.risk_amount)})`
                        : ""}
                    </div>
                  </div>
                </div>
              )}

              {analysisResult.risk_assessment?.reason && (
                <div className="text-xs text-amber-300">
                  Risk Assessment Note: {String(analysisResult.risk_assessment.reason)}
                </div>
              )}
            </div>
          )}
        </section>

        {/* Pending Execution Instructions */}
        <section className="mt-6 rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-3">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div>
              <h2 className="text-base font-semibold text-white">
                Pending Execution Instructions ({pendingInstructions.length})
              </h2>
              <p className="text-xs text-slate-400">
                Queued <code className="text-slate-300">PENDING</code> instructions for{" "}
                <span className="text-slate-200">{selectedSymbol}</span> from{" "}
                <code className="text-slate-300">GET /execution/pending/{selectedSymbol}</code>.
                In-flight <code className="text-slate-300">EXECUTING</code> instructions are not
                listed because the backend does not expose a listing endpoint for them.
              </p>
            </div>
          </div>

          {pendingError && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
              {pendingError}
            </div>
          )}

          {isInitialLoading && pendingInstructions.length === 0 && !pendingError ? (
            <div className="rounded-lg border border-dashed border-slate-800 bg-[#0a101d] p-6 text-center text-sm text-slate-400">
              Loading pending instructions...
            </div>
          ) : pendingInstructions.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-800 bg-[#0a101d] p-6 text-center text-sm text-slate-400">
              No pending execution instructions for {selectedSymbol}.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Instruction ID</th>
                    <th className="py-2 pr-3">Dir</th>
                    <th className="py-2 pr-3">Vol</th>
                    <th className="py-2 pr-3">Entry</th>
                    <th className="py-2 pr-3">SL / TP</th>
                    <th className="py-2 pr-3">Risk</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 text-right">Created</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {pendingInstructions.map((item, idx) => {
                    const dir = String(item.direction || item.action || "—").toUpperCase();
                    return (
                      <tr
                        key={String(item.instruction_id ?? item.id ?? idx)}
                        className="text-slate-200"
                      >
                        <td className="py-2.5 pr-3 font-mono text-slate-300">
                          {item.instruction_id ?? item.id ?? "—"}
                        </td>
                        <td className="py-2.5 pr-3">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[11px] font-semibold ${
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
                        <td className="py-2.5 pr-3 font-mono">{item.volume ?? "—"}</td>
                        <td className="py-2.5 pr-3 font-mono">{formatPrice(item.entry_price)}</td>
                        <td className="py-2.5 pr-3 font-mono text-slate-400">
                          {formatPrice(item.stop_loss)} / {formatPrice(item.take_profit)}
                        </td>
                        <td className="py-2.5 pr-3 font-mono">
                          {item.risk_amount !== undefined
                            ? `$${formatNumber(item.risk_amount)}`
                            : "—"}
                        </td>
                        <td className="py-2.5 pr-3">
                          <span className="px-1.5 py-0.5 rounded text-[11px] font-semibold bg-amber-500/15 text-amber-300">
                            PENDING
                          </span>
                        </td>
                        <td className="py-2.5 text-right text-slate-400 whitespace-nowrap">
                          {formatTimestamp(item.created_at || item.timestamp)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Section E & F: Open MT5 Positions & Execution Activity */}
        <div className="mt-6 grid grid-cols-1 xl:grid-cols-2 gap-6">
          {/* Open Positions */}
          <section className="rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold text-white">Open MT5 Positions</h2>
                <p className="text-xs text-slate-400">
                  Live positions reported by the MT5 account snapshot ({openPositions.length})
                </p>
              </div>
            </div>

            {openPositions.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-800 bg-[#0a101d] p-6 text-center text-sm text-slate-400">
                No open MT5 positions.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-2 pr-3">Symbol</th>
                      <th className="py-2 pr-3">Dir</th>
                      <th className="py-2 pr-3">Vol</th>
                      <th className="py-2 pr-3">Entry</th>
                      <th className="py-2 pr-3">Current</th>
                      <th className="py-2 pr-3">SL / TP</th>
                      <th className="py-2 pr-3 text-right">Float P&amp;L</th>
                      <th className="py-2 text-right">Opened</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {openPositions.map((pos, idx) => {
                      const dir = normalizePositionDirection(pos);
                      const entry = pos.price_open ?? pos.open_price;
                      const current = pos.price_current ?? pos.current_price;
                      const openedMs = parseTimestampMs(pos.open_time ?? pos.time);
                      const profit = typeof pos.profit === "number" ? pos.profit : null;
                      return (
                        <tr key={String(pos.ticket ?? idx)} className="text-slate-200">
                          <td className="py-2.5 pr-3 font-medium">{pos.symbol || selectedSymbol}</td>
                          <td className="py-2.5 pr-3">
                            <span
                              className={`px-1.5 py-0.5 rounded text-[11px] font-semibold ${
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
                          <td className="py-2.5 pr-3 font-mono">{pos.volume ?? "—"}</td>
                          <td className="py-2.5 pr-3 font-mono">{formatPrice(entry)}</td>
                          <td className="py-2.5 pr-3 font-mono">{formatPrice(current)}</td>
                          <td className="py-2.5 pr-3 font-mono text-slate-400">
                            {formatPrice(pos.sl)} / {formatPrice(pos.tp)}
                          </td>
                          <td
                            className={`py-2.5 pr-3 text-right font-mono font-semibold ${
                              profit === null
                                ? "text-slate-400"
                                : profit >= 0
                                ? "text-emerald-300"
                                : "text-rose-300"
                            }`}
                          >
                            {profit !== null ? formatNumber(profit) : "—"}
                          </td>
                          <td className="py-2.5 text-right text-slate-400">
                            {openedMs !== null ? formatAgeSeconds(openedMs, nowMs) : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Execution Activity */}
          <section className="rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold text-white">Execution Instructions</h2>
                <p className="text-xs text-slate-400">
                  Recent instruction records from <code className="text-slate-300">execution.db</code>{" "}
                  (distinct from closed-trade P&amp;L history)
                </p>
              </div>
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
                      <th className="py-2 pr-3">Dir</th>
                      <th className="py-2 pr-3">Vol</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2 pr-3">Details</th>
                      <th className="py-2 text-right">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {executionHistory.slice(0, 15).map((item, idx) => {
                      const status = String(item.status || "UNKNOWN").toUpperCase();
                      const dir = String(item.direction || item.action || "—").toUpperCase();
                      return (
                        <tr key={String(item.instruction_id ?? item.id ?? idx)} className="text-slate-200">
                          <td className="py-2.5 pr-3 font-medium">{item.symbol || "—"}</td>
                          <td className="py-2.5 pr-3">{dir}</td>
                          <td className="py-2.5 pr-3 font-mono">{item.volume ?? "—"}</td>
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
                          <td className="py-2.5 pr-3 text-slate-400 max-w-[200px] truncate">
                            {formatDetailValue(
                              item.error_message || item.execution_result || item.message
                            )}
                          </td>
                          <td className="py-2.5 text-right text-slate-400 whitespace-nowrap">
                            {formatTimestamp(item.updated_at || item.created_at || item.timestamp)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}
