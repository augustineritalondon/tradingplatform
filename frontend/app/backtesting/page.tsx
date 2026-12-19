"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Sidebar from "../components/Sidebar";
import MarketReplayChart, {
  type ActiveTradeLevel,
  type ReplayCandle,
  type ReplayTradeMarker,
} from "./MarketReplayChart";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

type StrategyOption = {
  strategy_id: string;
  display_name: string;
  required_timeframes: string[];
  decision_timeframe: string;
  supported_entry_timeframes?: string[];
  default_entry_timeframe?: string;
  supported_range_filters?: string[];
  default_range_filter?: string;
};

type SymbolSpec = {
  point_size: number;
  tick_size: number;
  tick_value: number;
  min_volume: number;
  max_volume: number;
  volume_step: number;
};

type InstrumentOption = {
  symbol: string;
  timeframes: string[];
  date_bounds: {
    start: string | null;
    end: string | null;
  };
  symbol_spec: SymbolSpec;
};

type MetadataResponse = {
  strategies: StrategyOption[];
  instruments: InstrumentOption[];
  risk_defaults: {
    initial_balance: number;
    commission_per_lot: number;
    risk_per_trade: number;
    risk_reward_ratio: number;
    max_daily_loss: number;
    max_open_trades: number;
    max_trades_per_day: number;
    sizing_mode?: "RISK_BASED" | "FIXED_LOT";
    fixed_lot_size?: number | null;
  };
};

type RunStatus = {
  run_id: string;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED";
  processed_candles: number;
  total_candles: number;
  progress_pct: number;
  elapsed_seconds: number;
  error: string | null;
};

type TradeActivityEvent = {
  event_type: "ENTRY" | "EXIT";
  trade_id: string;
  symbol: string;
  direction: "BUY" | "SELL";
  price: number;
  stop_loss: number | null;
  take_profit: number | null;
  volume: number | null;
  timestamp: string | null;
  exit_reason: string | null;
  realized_pnl: number | null;
};

type RunProgress = RunStatus & {
  current_timestamp: string | null;
  balance: number | null;
  equity: number | null;
  unrealized_pnl: number;
  current_drawdown: number;
  current_drawdown_pct: number;
  max_drawdown: number;
  max_drawdown_pct: number;
  closed_trades: number;
  winning_trades: number;
  losing_trades: number;
  win_rate: number;
  open_trades_count: number;
  active_positions: ActiveTradeLevel[];
  candles: ReplayCandle[];
  recent_events: TradeActivityEvent[];
};

type TradeRecord = {
  trade_id: string;
  strategy_id: string;
  symbol: string;
  direction: "BUY" | "SELL";
  signal_timestamp: string | null;
  entry_timestamp: string | null;
  entry_price: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  exit_timestamp: string | null;
  exit_price: number | null;
  exit_reason: string | null;
  spread_points: number | null;
  status: string;
  rejection_reason: string | null;
  volume?: number | null;
  risk_amount?: number | null;
  commission?: number | null;
  realized_pnl?: number | null;
  exit_mode?: string | null;
  swing_type?: string | null;
  h4_ema9?: number | null;
  h4_ema21?: number | null;
  h4_atr14?: number | null;
  separation_atr?: number | null;
  ema21_slope_atr?: number | null;
  filter_classification?: string | null;
  r_multiple?: number | null;
  mae?: number | null;
  mfe?: number | null;
  holding_seconds?: number | null;
  spread_at_entry?: number | null;
  spread_at_exit?: number | null;
  swing_center_timestamp?: string | null;
  swing_confirmation_timestamp?: string | null;
};

type BacktestResults = {
  mode: string;
  run_id: string;
  decision_count: number;
  processed_candles: number;
  elapsed_seconds: number;
  performance: {
    total_trades: number;
    winning_trades: number;
    losing_trades: number;
    breakeven_trades: number;
    win_rate: number;
    gross_profit: number;
    gross_loss: number;
    profit_factor: number | null;
    net_profit: number;
    total_return_pct: number;
    max_drawdown: number;
    max_drawdown_pct: number;
  };
  account: {
    initial_balance: number;
    balance: number;
    equity: number;
    unrealized_pnl: number;
    peak_equity: number;
    max_drawdown: number;
    max_drawdown_pct: number;
  };
  counts: {
    closed_trades: number;
    open_trades: number;
    pending_signals: number;
    rejected_trades: number;
    filtered_signals?: number;
    skipped_signals?: number;
  };
  signal_stats?: {
    total_strong_signals: number;
    buy_signals: number;
    sell_signals: number;
    accepted_signals: number;
    blocked_signals: number;
    range_blocked: number;
    uncertain_blocked: number;
    slope_conflict_blocked: number;
    skipped_open_position: number;
    rejected_invalid_data: number;
  };
  swing_stats?: {
    count: number;
    sl_exits: number;
    tp_exits: number;
    opposite_crossover_exits: number;
    win_rate: number;
    net_r: number;
    average_r: number;
    profit_factor_r: number | null;
  };
  no_swing_stats?: {
    count: number;
    buy_count: number;
    sell_count: number;
    winning_count: number;
    losing_count: number;
    opposite_crossover_exits: number;
    net_price_movement: number;
    average_price_movement: number;
    largest_loss: number;
    max_mae: number;
    average_mae: number;
    max_mfe: number;
    average_holding_seconds: number;
    longest_holding_seconds: number;
    open_at_end: number;
  };
  filtered_signals?: Array<Record<string, unknown>>;
  skipped_signals?: Array<Record<string, unknown>>;
  closed_trades: TradeRecord[];
  open_trades: TradeRecord[];
  pending_signals: TradeRecord[];
  rejected_trades: TradeRecord[];
  candles: ReplayCandle[];
  config?: {
    strategy_id?: string;
    entry_timeframe?: string | null;
    range_filter?: string | null;
    decision_timeframe?: string;
    [key: string]: unknown;
  };
};

type TradeTab = "closed" | "open" | "swing" | "no_swing" | "pending" | "rejected";

type EMAFlowReplayPoint = {
  timestamp: string;
  allowed_direction: string;
  flow: {
    flow_state: string;
    ema20?: number | null;
    ema50?: number | null;
    atr14?: number | null;
    separation_atr?: number | null;
    last_closed_candle_timestamp?: string | null;
  };
  entry_context: {
    status: string;
    timeframe: string;
    indicators?: {
      ema9?: number | null;
      ema20?: number | null;
      ema50?: number | null;
    };
    last_closed_candle_timestamp?: string | null;
  };
};

type EMAFlowReplayResult = {
  success: boolean;
  strategy: string;
  mode: string;
  trade_simulation: boolean;
  performance_metrics_available: boolean;
  symbol: string;
  entry_timeframe: string;
  start_date: string;
  end_date: string;
  decision_count: number;
  returned_points: number;
  flow_summary: {
    flow_state: string | null;
    allowed_direction: string;
    last_closed_h4_timestamp: string | null;
  };
  points: EMAFlowReplayPoint[];
};

function toDateInputValue(iso: string | null | undefined): string {
  if (!iso) return "";
  return iso.slice(0, 10);
}

function formatMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  const sign = value < 0 ? "-" : "";
  return `${sign}$${Math.abs(value).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatNumber(
  value: number | null | undefined,
  decimals = 3
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return value.toFixed(decimals);
}

function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  return iso.replace("T", " ").slice(0, 19);
}

export default function BacktestingPage() {
  const [metadata, setMetadata] = useState<MetadataResponse | null>(null);
  const [metadataLoading, setMetadataLoading] = useState(true);
  const [metadataError, setMetadataError] = useState<string | null>(null);

  const [strategyId, setStrategyId] = useState("");
  const isEMAFlowSelected = strategyId === "ema_flow";
  const isIndicatorEMACrossoverSelected = strategyId === "indicator_ema_crossover";
  const [entryTimeframe, setEntryTimeframe] = useState("M5");
  const [rangeFilter, setRangeFilter] = useState("BASELINE");
  const [emaFlowReplay, setEmaFlowReplay] = useState<EMAFlowReplayResult | null>(null);
  const [emaFlowReplayLoading, setEmaFlowReplayLoading] = useState(false);
  const [emaFlowReplayError, setEmaFlowReplayError] = useState<string | null>(null);
  const [symbol, setSymbol] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [initialBalance, setInitialBalance] = useState("10000");
  const [riskPerTrade, setRiskPerTrade] = useState("1");
  const [riskRewardRatio, setRiskRewardRatio] = useState("2");
  const [maxDailyLoss, setMaxDailyLoss] = useState("3");
  const [maxOpenTrades, setMaxOpenTrades] = useState("2");
  const [maxTradesPerDay, setMaxTradesPerDay] = useState("5");
  const [commissionPerLot, setCommissionPerLot] = useState("0");
  const [sizingMode, setSizingMode] = useState<"RISK_BASED" | "FIXED_LOT">("RISK_BASED");
  const [fixedLotSize, setFixedLotSize] = useState("0.5");

  const [runStatus, setRunStatus] = useState<RunStatus | null>(null);
  const [progressData, setProgressData] = useState<RunProgress | null>(null);
  const [results, setResults] = useState<BacktestResults | null>(null);
  const [candleWindow, setCandleWindow] = useState<{
    candles: ReplayCandle[];
    offset: number;
    limit: number;
    totalCandles: number;
  } | null>(null);
  const [candleWindowLoading, setCandleWindowLoading] = useState(false);
  const [selectedTrade, setSelectedTrade] = useState<TradeRecord | null>(null);
  const [resultsLoading, setResultsLoading] = useState(false);
  const [resultsError, setResultsError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [activeTab, setActiveTab] = useState<TradeTab>("closed");

  const mountedRef = useRef(true);
  const activeRunIdRef = useRef<string | null>(null);
  const fetchingResultsRunIdRef = useRef<string | null>(null);
  const fetchedResultsRunIdRef = useRef<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const applyMetadata = useCallback((data: MetadataResponse) => {
    setMetadata(data);

    if (data.strategies.length > 0) {
      let resolvedId = data.strategies[0].strategy_id;
      setStrategyId((prev) => {
        resolvedId = prev === "ema_flow" || data.strategies.some((s) => s.strategy_id === prev)
          ? prev
          : data.strategies[0].strategy_id;
        return resolvedId;
      });
      const matched = data.strategies.find((s) => s.strategy_id === resolvedId) ?? data.strategies[0];
      if (matched?.default_entry_timeframe) {
        setEntryTimeframe(matched.default_entry_timeframe);
      }
    }
    if (data.instruments.length > 0) {
      const firstInst = data.instruments[0];
      setSymbol((prev) =>
        data.instruments.some((i) => i.symbol === prev)
          ? prev
          : firstInst.symbol
      );
      setStartDate((prev) => prev || toDateInputValue(firstInst.date_bounds.start));
      setEndDate((prev) => prev || toDateInputValue(firstInst.date_bounds.end));
    }
    if (data.risk_defaults) {
      setInitialBalance(String(data.risk_defaults.initial_balance));
      setRiskPerTrade(String(data.risk_defaults.risk_per_trade));
      setRiskRewardRatio(String(data.risk_defaults.risk_reward_ratio));
      setMaxDailyLoss(String(data.risk_defaults.max_daily_loss));
      setMaxOpenTrades(String(data.risk_defaults.max_open_trades));
      setMaxTradesPerDay(String(data.risk_defaults.max_trades_per_day));
      setCommissionPerLot(String(data.risk_defaults.commission_per_lot));
      setSizingMode(
        data.risk_defaults.sizing_mode === "FIXED_LOT" ? "FIXED_LOT" : "RISK_BASED"
      );
      if (
        typeof data.risk_defaults.fixed_lot_size === "number" &&
        Number.isFinite(data.risk_defaults.fixed_lot_size)
      ) {
        setFixedLotSize(String(data.risk_defaults.fixed_lot_size));
      }
    }
  }, []);

  const loadMetadata = useCallback(async () => {
    setMetadataLoading(true);
    setMetadataError(null);
    try {
      const response = await fetch(`${API_BASE_URL}/backtesting/metadata`);
      if (!response.ok) {
        throw new Error(`Metadata request failed (${response.status})`);
      }
      const data: MetadataResponse = await response.json();
      applyMetadata(data);
    } catch (err) {
      setMetadataError(
        err instanceof Error
          ? err.message
          : "Unable to connect to backtesting API"
      );
    } finally {
      setMetadataLoading(false);
    }
  }, [applyMetadata]);

  useEffect(() => {
    let cancelled = false;
    fetch(`${API_BASE_URL}/backtesting/metadata`)
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(`Metadata request failed (${response.status})`);
        }
        return (await response.json()) as MetadataResponse;
      })
      .then((data) => {
        if (!cancelled) {
          applyMetadata(data);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setMetadataError(
            err instanceof Error
              ? err.message
              : "Unable to connect to backtesting API"
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setMetadataLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [applyMetadata]);

  const selectedStrategy = useMemo(
    () => metadata?.strategies.find((s) => s.strategy_id === strategyId) ?? null,
    [metadata, strategyId]
  );

  const selectedInstrument = useMemo(
    () => metadata?.instruments.find((i) => i.symbol === symbol) ?? null,
    [metadata, symbol]
  );

  const handleInstrumentChange = (nextSymbol: string) => {
    setSymbol(nextSymbol);
    const inst = metadata?.instruments.find((i) => i.symbol === nextSymbol);
    if (inst) {
      setStartDate(toDateInputValue(inst.date_bounds.start));
      setEndDate(toDateInputValue(inst.date_bounds.end));
    }
  };

  const isRunActive =
    isSubmitting ||
    runStatus?.status === "PENDING" ||
    runStatus?.status === "RUNNING";

  const activeRunId = runStatus?.run_id ?? null;
  const activeRunState = runStatus?.status ?? null;
  const isPolling =
    activeRunId !== null &&
    (activeRunState === "PENDING" || activeRunState === "RUNNING");

  const fetchResultsForRun = useCallback(async (targetRunId: string) => {
    if (fetchingResultsRunIdRef.current === targetRunId) {
      return;
    }

    fetchingResultsRunIdRef.current = targetRunId;
    setResultsLoading(true);
    setResultsError(null);

    try {
      const resultsRes = await fetch(
        `${API_BASE_URL}/backtesting/runs/${targetRunId}/results`
      );
      if (!resultsRes.ok) {
        let detail = `Failed to fetch results (${resultsRes.status})`;
        try {
          const errBody = await resultsRes.json();
          if (typeof errBody?.detail === "string") {
            detail = errBody.detail;
          }
        } catch {
          // Ignore non-JSON error body.
        }
        throw new Error(detail);
      }

      const resultData: BacktestResults = await resultsRes.json();
      if (!mountedRef.current || activeRunIdRef.current !== targetRunId) {
        return;
      }
      fetchedResultsRunIdRef.current = targetRunId;
      setResults(resultData);
      setActiveTab("closed");
    } catch (err) {
      if (!mountedRef.current || activeRunIdRef.current !== targetRunId) {
        return;
      }
      setResultsError(
        err instanceof Error ? err.message : "Failed to load backtest results"
      );
    } finally {
      if (fetchingResultsRunIdRef.current === targetRunId) {
        fetchingResultsRunIdRef.current = null;
      }
      if (mountedRef.current && activeRunIdRef.current === targetRunId) {
        setResultsLoading(false);
      }
    }
  }, []);

  // Poll status sequentially while PENDING or RUNNING; never overlap or cancel results fetch.
  useEffect(() => {
    if (!isPolling || !activeRunId) {
      return;
    }

    let stopPolling = false;
    let timerId: ReturnType<typeof setTimeout> | null = null;

    const pollOnce = async () => {
      try {
        const res = await fetch(
          `${API_BASE_URL}/backtesting/runs/${activeRunId}/progress`
        );
        if (!res.ok) {
          throw new Error(`Progress check failed (${res.status})`);
        }
        const updated: RunProgress = await res.json();
        if (stopPolling || !mountedRef.current || activeRunIdRef.current !== activeRunId) {
          return;
        }
        setSubmitError(null);
        setProgressData(updated);
        setRunStatus({
          run_id: updated.run_id,
          status: updated.status,
          processed_candles: updated.processed_candles,
          total_candles: updated.total_candles,
          progress_pct: updated.progress_pct,
          elapsed_seconds: updated.elapsed_seconds,
          error: updated.error,
        });

        if (updated.status === "PENDING" || updated.status === "RUNNING") {
          timerId = setTimeout(() => {
            void pollOnce();
          }, 1000);
        }
      } catch (err) {
        if (stopPolling || !mountedRef.current || activeRunIdRef.current !== activeRunId) {
          return;
        }
        setSubmitError(
          err instanceof Error ? err.message : "Failed to poll backtest status"
        );
        timerId = setTimeout(() => {
          void pollOnce();
        }, 2000);
      }
    };

    timerId = setTimeout(() => {
      void pollOnce();
    }, 1000);

    return () => {
      stopPolling = true;
      if (timerId !== null) {
        clearTimeout(timerId);
      }
    };
  }, [activeRunId, isPolling]);

  // Fetch results once when the active run transitions to COMPLETED.
  useEffect(() => {
    if (
      activeRunState === "COMPLETED" &&
      activeRunId !== null &&
      !resultsError &&
      fetchedResultsRunIdRef.current !== activeRunId &&
      fetchingResultsRunIdRef.current !== activeRunId
    ) {
      void fetchResultsForRun(activeRunId);
    }
  }, [activeRunId, activeRunState, resultsError, fetchResultsForRun]);

  const handleRunEMAFlowReplay = async () => {
    if (
      emaFlowReplayLoading ||
      !symbol ||
      !startDate ||
      !endDate ||
      startDate > endDate
    ) {
      return;
    }

    setEmaFlowReplayLoading(true);
    setEmaFlowReplayError(null);
    setEmaFlowReplay(null);

    try {
      const response = await fetch(
        `${API_BASE_URL}/backtesting/ema-flow/replay`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol,
            start_date: startDate,
            end_date: endDate,
            entry_timeframe: entryTimeframe,
            max_points: 2000,
          }),
        }
      );

      const body = await response.json();
      if (!response.ok) {
        throw new Error(
          typeof body?.detail === "string"
            ? body.detail
            : `EMA Flow replay failed (${response.status})`
        );
      }

      setEmaFlowReplay(body as EMAFlowReplayResult);
    } catch (err) {
      setEmaFlowReplayError(
        err instanceof Error ? err.message : "Unable to run EMA Flow replay"
      );
    } finally {
      setEmaFlowReplayLoading(false);
    }
  };

  const handleRunBacktest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isRunActive || !strategyId || !symbol) return;

    setSubmitError(null);
    setProgressData(null);
    setResults(null);
    setCandleWindow(null);
    setSelectedTrade(null);
    setResultsError(null);
    setResultsLoading(false);
    setIsCancelling(false);
    fetchingResultsRunIdRef.current = null;
    fetchedResultsRunIdRef.current = null;
    setIsSubmitting(true);

    try {
      const response = await fetch(`${API_BASE_URL}/backtesting/runs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          strategy_id: strategyId,
          entry_timeframe:
            isEMAFlowSelected ||
            isIndicatorEMACrossoverSelected ||
            selectedStrategy?.supported_entry_timeframes?.length
              ? entryTimeframe
              : undefined,
          range_filter: isIndicatorEMACrossoverSelected ? rangeFilter : undefined,
          symbol,
          start_date: startDate,
          end_date: endDate,
          initial_balance: Number(initialBalance),
          risk_per_trade: Number(riskPerTrade),
          risk_reward_ratio: Number(riskRewardRatio),
          max_daily_loss: Number(maxDailyLoss),
          max_open_trades: Number(maxOpenTrades),
          max_trades_per_day: Number(maxTradesPerDay),
          commission_per_lot: Number(commissionPerLot),
          sizing_mode: sizingMode,
          fixed_lot_size:
            sizingMode === "FIXED_LOT" ? Number(fixedLotSize) : null,
        }),
      });

      const body = await response.json();
      if (!response.ok) {
        const detail =
          typeof body?.detail === "string"
            ? body.detail
            : `Backtest submission failed (${response.status})`;
        throw new Error(detail);
      }

      const nextStatus = body as RunStatus;
      activeRunIdRef.current = nextStatus.run_id;
      setRunStatus(nextStatus);
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : "Unable to start backtest run"
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleStopBacktest = async () => {
    if (!runStatus || isCancelling) return;
    if (runStatus.status !== "PENDING" && runStatus.status !== "RUNNING") return;

    const targetRunId = runStatus.run_id;
    setIsCancelling(true);
    setSubmitError(null);

    try {
      const response = await fetch(
        `${API_BASE_URL}/backtesting/runs/${targetRunId}/cancel`,
        { method: "POST" }
      );
      const body = await response.json();
      if (!mountedRef.current || activeRunIdRef.current !== targetRunId) {
        return;
      }
      if (!response.ok) {
        const detail =
          typeof body?.detail === "string"
            ? body.detail
            : `Failed to cancel backtest (${response.status})`;
        throw new Error(detail);
      }
      setRunStatus(body as RunStatus);
    } catch (err) {
      if (!mountedRef.current || activeRunIdRef.current !== targetRunId) {
        return;
      }
      setSubmitError(
        err instanceof Error ? err.message : "Unable to cancel backtest run"
      );
    } finally {
      if (mountedRef.current) {
        setIsCancelling(false);
      }
    }
  };

  const activeTrades: TradeRecord[] = useMemo(() => {
    if (!results) return [];
    switch (activeTab) {
      case "closed":
        return results.closed_trades;
      case "open":
        return results.open_trades;
      case "swing":
        return results.closed_trades.filter((t) => t.exit_mode === "swing");
      case "no_swing":
        return results.closed_trades.filter((t) => t.exit_mode === "no_swing");
      case "pending":
        return results.pending_signals;
      case "rejected":
        return results.rejected_trades;
    }
  }, [results, activeTab]);

  const loadCandleWindow = useCallback(
    async (opts: { offset?: number; centerTimestamp?: string; limit?: number }) => {
      const targetRunId = results?.run_id || runStatus?.run_id;
      if (!targetRunId) return;
      const limit = opts.limit ?? 500;
      const params = new URLSearchParams({ limit: String(limit) });
      if (opts.centerTimestamp) {
        params.set("center_timestamp", opts.centerTimestamp);
      } else if (opts.offset !== undefined) {
        params.set("offset", String(Math.max(0, opts.offset)));
      }
      setCandleWindowLoading(true);
      try {
        const res = await fetch(
          `${API_BASE_URL}/backtesting/runs/${targetRunId}/candles?${params.toString()}`
        );
        if (!res.ok) return;
        const json = await res.json();
        if (!mountedRef.current) return;
        setCandleWindow({
          candles: json.candles ?? [],
          offset: json.offset ?? 0,
          limit: json.limit ?? limit,
          totalCandles: json.total_candles ?? 0,
        });
      } finally {
        if (mountedRef.current) setCandleWindowLoading(false);
      }
    },
    [results?.run_id, runStatus?.run_id]
  );

  const handleSelectTrade = useCallback(
    (trade: TradeRecord) => {
      setSelectedTrade(trade);
      const targetTs = trade.entry_timestamp || trade.signal_timestamp;
      if (targetTs && (results?.run_id || runStatus?.run_id)) {
        void loadCandleWindow({ centerTimestamp: targetTs, limit: 500 });
      }
    },
    [loadCandleWindow, results?.run_id, runStatus?.run_id]
  );

  const displayedCandles: ReplayCandle[] = useMemo(() => {
    if (candleWindow) return candleWindow.candles;
    if (results) return results.candles ?? [];
    return progressData?.candles ?? [];
  }, [candleWindow, results, progressData]);

  const displayedMarkers: ReplayTradeMarker[] = useMemo(() => {
    if (results) {
      const markers: ReplayTradeMarker[] = [];
      for (const t of results.closed_trades) {
        if (t.entry_timestamp && t.entry_price !== null) {
          markers.push({
            trade_id: t.trade_id,
            event_type: "ENTRY",
            direction: t.direction,
            price: t.entry_price,
            timestamp: t.entry_timestamp,
          });
        }
        if (t.exit_timestamp && t.exit_price !== null) {
          markers.push({
            trade_id: t.trade_id,
            event_type: "EXIT",
            direction: t.direction,
            price: t.exit_price,
            timestamp: t.exit_timestamp,
            exit_reason: t.exit_reason,
          });
        }
      }
      for (const t of results.open_trades) {
        if (t.entry_timestamp && t.entry_price !== null) {
          markers.push({
            trade_id: t.trade_id,
            event_type: "ENTRY",
            direction: t.direction,
            price: t.entry_price,
            timestamp: t.entry_timestamp,
          });
        }
      }
      return markers;
    }

    return (progressData?.recent_events ?? [])
      .filter((ev) => Boolean(ev.timestamp))
      .map((ev) => ({
        trade_id: ev.trade_id,
        event_type: ev.event_type,
        direction: ev.direction,
        price: ev.price,
        timestamp: ev.timestamp!,
        exit_reason: ev.exit_reason,
      }));
  }, [results, progressData]);

  const displayedActivePositions: ActiveTradeLevel[] = useMemo(() => {
    if (results) {
      return results.open_trades
        .filter(
          (t) =>
            t.entry_price !== null &&
            t.stop_loss !== null &&
            t.take_profit !== null
        )
        .map((t) => ({
          trade_id: t.trade_id,
          direction: t.direction,
          entry_price: t.entry_price!,
          stop_loss: t.stop_loss!,
          take_profit: t.take_profit!,
        }));
    }
    return progressData?.active_positions ?? [];
  }, [results, progressData]);

  const liveBalance = results
    ? results.account.balance
    : progressData?.balance ?? null;
  const liveInitialBalance = results
    ? results.account.initial_balance
    : Number(initialBalance) || null;
  const liveNetProfit = results
    ? results.performance.net_profit
    : liveBalance !== null && liveInitialBalance !== null
    ? liveBalance - liveInitialBalance
    : null;
  const liveWinRate = results
    ? results.performance.win_rate
    : progressData?.win_rate ?? null;
  const liveClosedTrades = results
    ? results.performance.total_trades
    : progressData?.closed_trades ?? null;
  const liveOpenTrades = results
    ? results.counts.open_trades
    : progressData?.open_trades_count ?? null;
  const liveEquity = results
    ? results.account.equity
    : progressData?.equity ?? null;
  const liveUnrealizedPnl = results
    ? results.account.unrealized_pnl
    : progressData?.unrealized_pnl ?? null;
  const liveDrawdown = results
    ? results.performance.max_drawdown
    : progressData?.current_drawdown ?? null;
  const liveDrawdownPct = results
    ? results.performance.max_drawdown_pct
    : progressData?.current_drawdown_pct ?? null;

  const minDate = toDateInputValue(selectedInstrument?.date_bounds.start);
  const maxDate = toDateInputValue(selectedInstrument?.date_bounds.end);

  return (
    <div className="min-h-screen bg-[#080d18] text-white">
      <Sidebar />

      <main className="min-h-screen lg:ml-[250px]">
        <div className="border-b border-white/[0.07] px-6 py-5 lg:px-8">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-semibold">Backtesting</h1>
              <p className="mt-1 text-sm text-gray-400">
                Replay registered strategies against historical MT5 candles
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full border border-blue-500/30 bg-blue-500/10 px-3 py-1.5 text-xs font-medium text-blue-400">
                HISTORICAL SIMULATION
              </span>
              <span className="rounded-full border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs text-gray-400">
                No live MT5 orders
              </span>
            </div>
          </div>
        </div>

        <div className="space-y-6 p-6 lg:p-8">
          {metadataError && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-300">
              <span>{metadataError}</span>
              <button
                type="button"
                onClick={() => void loadMetadata()}
                className="rounded-lg border border-red-400/30 px-3 py-1 text-xs font-medium hover:bg-red-500/20"
              >
                Retry
              </button>
            </div>
          )}

          {/* Configuration */}
          <form
            onSubmit={handleRunBacktest}
            className="rounded-xl border border-white/[0.07] bg-[#101827] p-5"
          >
            <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold">Backtest Configuration</h2>
                <p className="mt-1 text-sm text-gray-400">
                  {isEMAFlowSelected
                    ? "Select EMA Flow, instrument, entry timeframe and historical date range for analysis."
                    : "Select a registered strategy, verified dataset, date range and risk parameters."}
                </p>
              </div>
              {selectedStrategy && (
                <div className="rounded-lg border border-white/10 bg-[#080d18] px-3 py-2 text-xs text-gray-400">
                  Decision TF:{" "}
                  <span className="font-medium text-white">
                    {selectedStrategy.supported_entry_timeframes?.length
                      ? entryTimeframe
                      : selectedStrategy.decision_timeframe}
                  </span>{" "}
                  · Required:{" "}
                  <span className="font-medium text-white">
                    {selectedStrategy.supported_entry_timeframes?.length
                      ? entryTimeframe === "M15"
                        ? "M15, H4"
                        : "M5, M15, H4"
                      : selectedStrategy.required_timeframes.join(", ")}
                  </span>
                </div>
              )}
            </div>

            {metadataLoading ? (
              <div className="py-8 text-center text-sm text-gray-400">
                Loading registered strategies and historical datasets...
              </div>
            ) : (
              <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Strategy
                  </label>
                  <select
                    value={strategyId}
                    onChange={(e) => {
                      setStrategyId(e.target.value);
                      setEmaFlowReplay(null);
                      setEmaFlowReplayError(null);
                      setResults(null);
                      setProgressData(null);
                      setSubmitError(null);
                    }}
                    disabled={isRunActive || !metadata?.strategies.length}
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  >
                    <option value="ema_flow">EMA Flow</option>
                  {metadata?.strategies.filter((item) => item.strategy_id !== "ema_flow").map((item) => (
                      <option key={item.strategy_id} value={item.strategy_id}>
                        {item.display_name} ({item.strategy_id})
                      </option>
                    ))}
                  </select>
                </div>

                {isEMAFlowSelected && (
                  <div>
                    <label className="mb-2 block text-sm text-gray-400">
                      EMA Flow Entry Timeframe
                    </label>
                    <select
                      value={entryTimeframe}
                      onChange={(e) => setEntryTimeframe(e.target.value)}
                      disabled={isRunActive || emaFlowReplayLoading}
                      className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                    >
                      <option value="M5">M5</option>
                      <option value="M15">M15</option>
                    </select>
                  </div>
                )}

                {isIndicatorEMACrossoverSelected && (
                  <div>
                    <label className="mb-2 block text-sm text-gray-400">
                      Range Filter Candidate
                    </label>
                    <select
                      value={rangeFilter}
                      onChange={(e) => setRangeFilter(e.target.value)}
                      disabled={isRunActive}
                      className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                    >
                      <option value="BASELINE">Baseline (No Filter)</option>
                      <option value="A">Candidate A (sep ≥ 0.15, |slope| ≥ 0.10)</option>
                      <option value="B">Candidate B (sep ≥ 0.20, |slope| ≥ 0.10)</option>
                      <option value="C">Candidate C (sep ≥ 0.25, |slope| ≥ 0.15)</option>
                    </select>
                  </div>
                )}

                {!isEMAFlowSelected && selectedStrategy?.supported_entry_timeframes &&
                  selectedStrategy.supported_entry_timeframes.length > 0 && (
                    <div>
                      <label className="mb-2 block text-sm text-gray-400">
                        {isIndicatorEMACrossoverSelected
                          ? "Entry Timeframe"
                          : "SMC Entry Mode"}
                      </label>
                      <select
                        value={entryTimeframe}
                        onChange={(e) => setEntryTimeframe(e.target.value)}
                        disabled={isRunActive}
                        className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                      >
                        {selectedStrategy.supported_entry_timeframes.map((tf) => (
                          <option key={tf} value={tf}>
                            {tf} Entry
                          </option>
                        ))}
                      </select>
                    </div>
                  )}

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Instrument
                  </label>
                  <select
                    value={symbol}
                    onChange={(e) => handleInstrumentChange(e.target.value)}
                    disabled={isRunActive || !metadata?.instruments.length}
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  >
                    {metadata?.instruments.map((item) => (
                      <option key={item.symbol} value={item.symbol}>
                        {item.symbol}
                      </option>
                    ))}
                  </select>
                  {selectedInstrument && (
                    <p className="mt-1.5 text-xs text-gray-500">
                      Data: {minDate} to {maxDate} · Tick{" "}
                      {selectedInstrument.symbol_spec.tick_size} · Vol{" "}
                      {selectedInstrument.symbol_spec.min_volume}–
                      {selectedInstrument.symbol_spec.max_volume}
                    </p>
                  )}
                </div>

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Start date
                  </label>
                  <input
                    type="date"
                    value={startDate}
                    min={minDate || undefined}
                    max={endDate || maxDate || undefined}
                    onChange={(e) => setStartDate(e.target.value)}
                    disabled={isRunActive}
                    required
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  />
                </div>

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    End date
                  </label>
                  <input
                    type="date"
                    value={endDate}
                    min={startDate || minDate || undefined}
                    max={maxDate || undefined}
                    onChange={(e) => setEndDate(e.target.value)}
                    disabled={isRunActive}
                    required
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  />
                </div>

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Starting balance ($)
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="0.01"
                    value={initialBalance}
                    onChange={(e) => setInitialBalance(e.target.value)}
                    disabled={isRunActive}
                    required
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  />
                </div>

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Position Sizing Mode
                  </label>
                  <select
                    value={sizingMode}
                    onChange={(e) =>
                      setSizingMode(
                        e.target.value === "FIXED_LOT" ? "FIXED_LOT" : "RISK_BASED"
                      )
                    }
                    disabled={isRunActive}
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  >
                    <option value="RISK_BASED">Risk-Based Sizing (%)</option>
                    <option value="FIXED_LOT">Fixed Lot Size</option>
                  </select>
                </div>

                {sizingMode === "FIXED_LOT" && (
                  <div>
                    <label className="mb-2 block text-sm text-gray-400">
                      Fixed Lot Size (lots)
                    </label>
                    <input
                      type="number"
                      min="0.01"
                      step="0.01"
                      value={fixedLotSize}
                      onChange={(e) => setFixedLotSize(e.target.value)}
                      disabled={isRunActive}
                      required
                      className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                    />
                    {selectedInstrument && (
                      <p className="mt-1.5 text-xs text-gray-500">
                        Min {selectedInstrument.symbol_spec.min_volume} · Max{" "}
                        {selectedInstrument.symbol_spec.max_volume} · Step{" "}
                        {selectedInstrument.symbol_spec.volume_step}
                      </p>
                    )}
                  </div>
                )}

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Risk per trade (%)
                  </label>
                  <input
                    type="number"
                    min="0.01"
                    max="1"
                    step="0.01"
                    value={riskPerTrade}
                    onChange={(e) => setRiskPerTrade(e.target.value)}
                    disabled={isRunActive}
                    required
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  />
                </div>

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Risk/reward ratio
                  </label>
                  <input
                    type="number"
                    min="0.1"
                    step="0.1"
                    value={riskRewardRatio}
                    onChange={(e) => setRiskRewardRatio(e.target.value)}
                    disabled={isRunActive}
                    required
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  />
                </div>

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Max daily loss (%)
                  </label>
                  <input
                    type="number"
                    min="0.01"
                    max="3"
                    step="0.01"
                    value={maxDailyLoss}
                    onChange={(e) => setMaxDailyLoss(e.target.value)}
                    disabled={isRunActive}
                    required
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  />
                </div>

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Max open trades
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="1"
                    value={maxOpenTrades}
                    onChange={(e) => setMaxOpenTrades(e.target.value)}
                    disabled={isRunActive}
                    required
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  />
                </div>

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Max trades per day
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="1"
                    value={maxTradesPerDay}
                    onChange={(e) => setMaxTradesPerDay(e.target.value)}
                    disabled={isRunActive}
                    required
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  />
                </div>

                <div>
                  <label className="mb-2 block text-sm text-gray-400">
                    Commission per lot ($)
                  </label>
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    value={commissionPerLot}
                    onChange={(e) => setCommissionPerLot(e.target.value)}
                    disabled={isRunActive}
                    required
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  />
                </div>
              </div>
            )}

            <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-white/[0.07] pt-5">
              <p className="max-w-2xl text-xs leading-5 text-gray-500">
                Historical simulation uses MT5 historical Bid/Spread candles and
                excludes overnight swap fees. Past simulated performance does
                not guarantee future results.
              </p>
              <button
                type="submit"
                disabled={
                  metadataLoading ||
                  isRunActive ||
                  emaFlowReplayLoading ||
                  !strategyId ||
                  !symbol ||
                  !startDate ||
                  !endDate
                }
                className="rounded-lg bg-blue-600 px-5 py-3 text-sm font-medium text-white transition hover:bg-blue-500 disabled:cursor-not-allowed disabled:bg-blue-600/40 disabled:text-white/60"
              >
                {isRunActive ? "Running Backtest..." : "Run Backtest"}
              </button>
            </div>
          </form>

          {isEMAFlowSelected && (
            <section className="overflow-hidden rounded-xl border border-white/[0.07] bg-[#101827] p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-base font-semibold">EMA Flow Historical Analysis</h2>
                  <p className="mt-1 text-sm text-gray-400">
                    H4 market flow with {entryTimeframe} indicator context. Analysis only; no trade simulation.
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="rounded-md bg-blue-500/10 px-3 py-1.5 text-xs font-medium text-blue-300">
                    ANALYSIS ONLY
                  </span>
                  <button
                    type="button"
                    onClick={() => void handleRunEMAFlowReplay()}
                    disabled={emaFlowReplayLoading || isRunActive || !symbol || !startDate || !endDate}
                    className="rounded-lg border border-blue-500/30 px-3 py-2 text-xs font-medium text-blue-300 hover:bg-blue-500/10 disabled:opacity-50"
                  >
                    {emaFlowReplayLoading ? "Analysing..." : "Run Flow Analysis"}
                  </button>
                </div>
              </div>

              {emaFlowReplayError && (
                <p className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-300">
                  {emaFlowReplayError}
                </p>
              )}

              {emaFlowReplayLoading && (
                <p className="mt-4 text-sm text-blue-300">Analysing historical data...</p>
              )}

              {emaFlowReplay && (
                <div className="mt-5 space-y-5">
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded-lg bg-[#080d18] p-4">
                      <p className="text-xs text-gray-500">Final H4 Flow</p>
                      <p className="mt-1 font-semibold text-white">
                        {emaFlowReplay.flow_summary.flow_state ?? "NO DATA"}
                      </p>
                    </div>
                    <div className="rounded-lg bg-[#080d18] p-4">
                      <p className="text-xs text-gray-500">Allowed Direction</p>
                      <p className="mt-1 font-semibold text-white">
                        {emaFlowReplay.flow_summary.allowed_direction}
                      </p>
                    </div>
                    <div className="rounded-lg bg-[#080d18] p-4">
                      <p className="text-xs text-gray-500">Entry Decisions Analysed</p>
                      <p className="mt-1 font-mono font-semibold text-white">
                        {emaFlowReplay.decision_count.toLocaleString()}
                      </p>
                    </div>
                    <div className="rounded-lg bg-[#080d18] p-4">
                      <p className="text-xs text-gray-500">Returned Data Points</p>
                      <p className="mt-1 font-mono font-semibold text-white">
                        {emaFlowReplay.returned_points.toLocaleString()}
                      </p>
                    </div>
                  </div>

                  <p className="text-xs text-gray-500">
                    {emaFlowReplay.symbol} · {emaFlowReplay.start_date} to {emaFlowReplay.end_date}
                    {" · "}Last closed H4 candle: {formatTimestamp(emaFlowReplay.flow_summary.last_closed_h4_timestamp)}
                  </p>

                  <div>
                    <h3 className="mb-3 text-sm font-semibold text-gray-200">
                      Historical Flow and EMA Context
                    </h3>
                    <div className="overflow-x-auto rounded-lg border border-white/[0.07]">
                      <table className="w-full min-w-[850px] text-left text-xs">
                        <thead className="bg-[#080d18] text-gray-400">
                          <tr>
                            <th className="px-3 py-3 font-medium">Decision Time</th>
                            <th className="px-3 py-3 font-medium">H4 Flow</th>
                            <th className="px-3 py-3 font-medium">Direction</th>
                            <th className="px-3 py-3 font-medium">Entry TF</th>
                            <th className="px-3 py-3 font-medium">EMA 9</th>
                            <th className="px-3 py-3 font-medium">EMA 20</th>
                            <th className="px-3 py-3 font-medium">EMA 50</th>
                            <th className="px-3 py-3 font-medium">Context</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/[0.05]">
                          {[...emaFlowReplay.points].reverse().slice(0, 100).map((point, index) => (
                            <tr key={`${point.timestamp}-${index}`}>
                              <td className="whitespace-nowrap px-3 py-3 font-mono text-gray-400">
                                {formatTimestamp(point.timestamp)}
                              </td>
                              <td className="px-3 py-3 text-gray-200">{point.flow.flow_state}</td>
                              <td className="px-3 py-3 text-gray-300">{point.allowed_direction}</td>
                              <td className="px-3 py-3 text-gray-300">{point.entry_context.timeframe}</td>
                              <td className="px-3 py-3 font-mono text-gray-200">
                                {formatNumber(point.entry_context.indicators?.ema9)}
                              </td>
                              <td className="px-3 py-3 font-mono text-gray-200">
                                {formatNumber(point.entry_context.indicators?.ema20)}
                              </td>
                              <td className="px-3 py-3 font-mono text-gray-200">
                                {formatNumber(point.entry_context.indicators?.ema50)}
                              </td>
                              <td className="px-3 py-3 text-gray-400">{point.entry_context.status}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <p className="mt-2 text-xs text-gray-500">
                      Showing the latest 100 points in reverse chronological order.
                    </p>
                  </div>

                  <p className="text-xs text-amber-300/80">
                    No entry or exit rules are applied. Trade count, win rate, profit factor and drawdown are unavailable.
                  </p>
                </div>
              )}
            </section>
          )}

          {!isEMAFlowSelected && (
            <>
          {/* Run Status & Errors */}
          {(submitError || runStatus) && (
            <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <h2 className="text-sm font-semibold">Run Status</h2>
                  {runStatus && (
                    <span className="rounded-md bg-white/[0.05] px-2.5 py-1 font-mono text-xs text-gray-300">
                      {runStatus.run_id}
                    </span>
                  )}
                  {runStatus && (
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                        runStatus.status === "COMPLETED"
                          ? "bg-emerald-500/15 text-emerald-400"
                          : runStatus.status === "FAILED"
                          ? "bg-red-500/15 text-red-400"
                          : runStatus.status === "CANCELLED"
                          ? "bg-amber-500/15 text-amber-300"
                          : "bg-blue-500/15 text-blue-400"
                      }`}
                    >
                      {runStatus.status}
                    </span>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  {runStatus && (
                    <div className="text-xs text-gray-400">
                      {runStatus.processed_candles.toLocaleString()} /{" "}
                      {runStatus.total_candles.toLocaleString()} M1 candles (
                      {runStatus.progress_pct.toFixed(1)}%) ·{" "}
                      {runStatus.elapsed_seconds.toFixed(1)}s
                    </div>
                  )}
                  {runStatus &&
                    (runStatus.status === "PENDING" ||
                      runStatus.status === "RUNNING") && (
                      <button
                        type="button"
                        disabled={isCancelling}
                        onClick={() => void handleStopBacktest()}
                        className="rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-1.5 text-xs font-medium text-red-300 transition hover:bg-red-500/20 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {isCancelling ? "Stopping..." : "Stop Backtest"}
                      </button>
                    )}
                </div>
              </div>

              {runStatus &&
                (runStatus.status === "PENDING" ||
                  runStatus.status === "RUNNING") && (
                  <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-white/10">
                    <div
                      className="h-full bg-blue-500 transition-all duration-300"
                      style={{
                        width: `${Math.min(100, Math.max(2, runStatus.progress_pct))}%`,
                      }}
                    />
                  </div>
                )}

              {(submitError || runStatus?.error || resultsError) && (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-300">
                  <span>
                    {runStatus?.status === "FAILED"
                      ? `Backtest execution failed: ${runStatus.error || "Unknown error"}`
                      : resultsError
                      ? `Backtest completed, but results retrieval failed: ${resultsError}`
                      : submitError}
                  </span>
                  {resultsError && runStatus?.status === "COMPLETED" && (
                    <button
                      type="button"
                      disabled={resultsLoading}
                      onClick={() => void fetchResultsForRun(runStatus.run_id)}
                      className="rounded-lg border border-red-400/40 px-3 py-1 text-xs font-medium text-red-200 hover:bg-red-500/20 disabled:opacity-50"
                    >
                      {resultsLoading ? "Retrying..." : "Retry Results"}
                    </button>
                  )}
                </div>
              )}

              {runStatus?.status === "CANCELLED" && (
                <p className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm text-amber-300">
                  Backtest cancelled. Last recorded progress snapshot is preserved below.
                </p>
              )}

              {runStatus?.status === "COMPLETED" &&
                resultsLoading &&
                !resultsError && (
                  <p className="mt-3 rounded-lg border border-blue-500/30 bg-blue-500/10 px-3 py-2 text-sm text-blue-300">
                    Backtest completed — loading simulation results...
                  </p>
                )}
            </section>
          )}

          {/* Performance summary */}
          <section>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold">
                Performance Overview{" "}
                {results && (
                  <>
                    <span className="ml-2 rounded border border-blue-500/30 bg-blue-500/10 px-2 py-0.5 text-xs font-medium text-blue-400">
                      {results.mode}
                    </span>
                    {typeof results.config?.entry_timeframe === "string" && (
                      <span className="ml-2 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-300">
                        {results.config.entry_timeframe} Entry
                      </span>
                    )}
                  </>
                )}
              </h2>
              <span className="text-xs text-gray-500">
                {results
                  ? `${results.processed_candles.toLocaleString()} M1 candles · ${results.decision_count.toLocaleString()} decisions`
                  : runStatus?.status === "PENDING" ||
                    runStatus?.status === "RUNNING"
                  ? progressData?.current_timestamp
                    ? `Simulating ${formatTimestamp(progressData.current_timestamp)}...`
                    : "Backtest still running..."
                  : runStatus?.status === "CANCELLED"
                  ? "Backtest cancelled"
                  : runStatus?.status === "COMPLETED" && resultsLoading
                  ? "Backtest completed — loading results..."
                  : runStatus?.status === "COMPLETED" && resultsError
                  ? "Backtest completed — results retrieval failed"
                  : runStatus?.status === "FAILED"
                  ? "Backtest execution failed"
                  : "No backtest results yet"}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Net Profit (Closed)</p>
                <p
                  className={`mt-3 text-2xl font-semibold ${
                    liveNetProfit !== null
                      ? liveNetProfit >= 0
                        ? "text-emerald-400"
                        : "text-red-400"
                      : ""
                  }`}
                >
                  {liveNetProfit !== null ? formatMoney(liveNetProfit) : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `${results.performance.total_return_pct.toFixed(2)}% return`
                    : liveNetProfit !== null && liveInitialBalance
                    ? `${((liveNetProfit / liveInitialBalance) * 100).toFixed(2)}% (in progress)`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Win Rate</p>
                <p className="mt-3 text-2xl font-semibold">
                  {liveWinRate !== null ? `${liveWinRate.toFixed(1)}%` : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `${results.performance.winning_trades}W / ${results.performance.losing_trades}L / ${results.performance.breakeven_trades}BE`
                    : progressData
                    ? `${progressData.winning_trades}W / ${progressData.losing_trades}L (closed)`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Profit Factor</p>
                <p className="mt-3 text-2xl font-semibold">
                  {results
                    ? results.performance.profit_factor === null
                      ? "∞"
                      : results.performance.profit_factor.toFixed(2)
                    : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `Gross ${formatMoney(results.performance.gross_profit)} / ${formatMoney(results.performance.gross_loss)}`
                    : progressData
                    ? "Finalized on completion"
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">
                  {results ? "Max Drawdown" : "Current Drawdown"}
                </p>
                <p className="mt-3 text-2xl font-semibold text-amber-400">
                  {liveDrawdown !== null ? formatMoney(liveDrawdown) : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {liveDrawdownPct !== null
                    ? `${liveDrawdownPct.toFixed(2)}% of peak equity`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Closed Trades</p>
                <p className="mt-3 text-2xl font-semibold">
                  {liveClosedTrades !== null ? liveClosedTrades : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `${results.counts.open_trades} open · ${results.counts.pending_signals} pending · ${results.counts.rejected_trades} rejected`
                    : progressData
                    ? `${progressData.open_trades_count} open position(s)`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">
                  {results ? "Ending Balance" : "Current Balance"}
                </p>
                <p className="mt-3 text-2xl font-semibold">
                  {liveBalance !== null ? formatMoney(liveBalance) : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {liveInitialBalance !== null && (results || progressData)
                    ? `Started at ${formatMoney(liveInitialBalance)}`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Current Equity</p>
                <p className="mt-3 text-2xl font-semibold">
                  {liveEquity !== null ? formatMoney(liveEquity) : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `Peak ${formatMoney(results.account.peak_equity)}`
                    : progressData
                    ? `Max DD ${formatMoney(progressData.max_drawdown)} (${progressData.max_drawdown_pct.toFixed(2)}%)`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Unrealized P&L</p>
                <p
                  className={`mt-3 text-2xl font-semibold ${
                    liveUnrealizedPnl !== null
                      ? liveUnrealizedPnl >= 0
                        ? "text-emerald-400"
                        : "text-red-400"
                      : ""
                  }`}
                >
                  {liveUnrealizedPnl !== null
                    ? formatMoney(liveUnrealizedPnl)
                    : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {liveOpenTrades !== null
                    ? `${liveOpenTrades} open position(s)`
                    : "Awaiting results"}
                </p>
              </div>
            </div>
          </section>

          {/* Market Replay Candlestick Chart */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-semibold">
                  Market Replay Candlestick Chart{" "}
                  <span className="ml-2 text-xs font-normal text-gray-400">
                    M1 OHLC · Entry/Exit Markers · Active SL/TP Levels
                  </span>
                </h2>
                <p className="mt-1 text-sm text-gray-400">
                  Follow historical M1 price candles across the full backtest period. Select any
                  trade below to jump to its candle window and inspect entry/exit markers.
                </p>
              </div>

              {results && results.processed_candles > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-gray-400 mr-1">
                    {candleWindow
                      ? `Candles ${candleWindow.offset + 1}–${
                          candleWindow.offset + candleWindow.candles.length
                        } of ${candleWindow.totalCandles}`
                      : `Latest ${displayedCandles.length} of ${results.processed_candles} candles`}
                  </span>
                  <button
                    type="button"
                    disabled={candleWindowLoading}
                    onClick={() => void loadCandleWindow({ offset: 0, limit: 500 })}
                    className="rounded border border-white/10 bg-[#080d18] px-2.5 py-1 text-gray-300 hover:bg-white/5 disabled:opacity-40"
                  >
                    ⏮ Start
                  </button>
                  <button
                    type="button"
                    disabled={
                      candleWindowLoading ||
                      (candleWindow ? candleWindow.offset <= 0 : false)
                    }
                    onClick={() => {
                      const curOffset =
                        candleWindow?.offset ??
                        Math.max(0, results.processed_candles - 500);
                      void loadCandleWindow({
                        offset: Math.max(0, curOffset - 500),
                        limit: 500,
                      });
                    }}
                    className="rounded border border-white/10 bg-[#080d18] px-2.5 py-1 text-gray-300 hover:bg-white/5 disabled:opacity-40"
                  >
                    ◀ Prev 500
                  </button>
                  <button
                    type="button"
                    disabled={
                      candleWindowLoading ||
                      !candleWindow ||
                      candleWindow.offset + candleWindow.candles.length >=
                        candleWindow.totalCandles
                    }
                    onClick={() => {
                      const curOffset = candleWindow?.offset ?? 0;
                      void loadCandleWindow({
                        offset: curOffset + 500,
                        limit: 500,
                      });
                    }}
                    className="rounded border border-white/10 bg-[#080d18] px-2.5 py-1 text-gray-300 hover:bg-white/5 disabled:opacity-40"
                  >
                    Next 500 ▶
                  </button>
                  <button
                    type="button"
                    disabled={candleWindowLoading}
                    onClick={() =>
                      void loadCandleWindow({
                        offset: Math.max(0, results.processed_candles - 500),
                        limit: 500,
                      })
                    }
                    className="rounded border border-white/10 bg-[#080d18] px-2.5 py-1 text-gray-300 hover:bg-white/5 disabled:opacity-40"
                  >
                    Latest ⏭
                  </button>
                </div>
              )}
            </div>

            {displayedCandles.length > 0 ? (
              <MarketReplayChart
                symbol={symbol || "Volatility 25 Index"}
                candles={displayedCandles}
                markers={displayedMarkers}
                activePositions={displayedActivePositions}
                selectedTrade={
                  selectedTrade &&
                  selectedTrade.entry_price !== null &&
                  selectedTrade.stop_loss !== null &&
                  selectedTrade.take_profit !== null
                    ? {
                        trade_id: selectedTrade.trade_id,
                        direction: selectedTrade.direction,
                        entry_price: selectedTrade.entry_price,
                        stop_loss: selectedTrade.stop_loss,
                        take_profit: selectedTrade.take_profit,
                        exit_price: selectedTrade.exit_price,
                      }
                    : null
                }
                currentTimestamp={
                  results
                    ? displayedCandles[displayedCandles.length - 1]?.timestamp
                    : progressData?.current_timestamp
                }
              />
            ) : (
              <div className="flex h-[320px] flex-col items-center justify-center rounded-lg border border-dashed border-white/10 bg-[#080d18]">
                <p className="text-sm font-medium text-gray-300">
                  {isRunActive
                    ? "Loading historical candles for replay..."
                    : "No market replay candles yet"}
                </p>
                <p className="mt-1 text-xs text-gray-500">
                  Run a backtest to watch M1 candlesticks and trade executions.
                </p>
              </div>
            )}

            {/* Selected Trade Details */}
            {selectedTrade && (
              <div className="rounded-lg border border-blue-500/30 bg-[#080d18] p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-white/[0.07]">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-white">
                      Selected Trade: {selectedTrade.trade_id}
                    </span>
                    <span
                      className={`rounded px-2 py-0.5 font-medium ${
                        selectedTrade.direction === "BUY"
                          ? "bg-emerald-500/15 text-emerald-400"
                          : "bg-red-500/15 text-red-400"
                      }`}
                    >
                      {selectedTrade.direction}
                    </span>
                    <span className="rounded bg-blue-500/15 px-2 py-0.5 font-mono text-blue-300">
                      Volume:{" "}
                      {selectedTrade.volume !== null && selectedTrade.volume !== undefined
                        ? `${selectedTrade.volume.toFixed(2)} lot`
                        : "—"}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelectedTrade(null)}
                    className="rounded border border-white/10 px-2 py-1 text-gray-400 hover:text-white"
                  >
                    Clear Selection
                  </button>
                </div>
                <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
                  <div>
                    <div className="text-gray-400">Entry Time</div>
                    <div className="text-gray-200 mt-0.5">
                      {formatTimestamp(
                        selectedTrade.entry_timestamp || selectedTrade.signal_timestamp
                      )}
                    </div>
                  </div>
                  <div>
                    <div className="text-gray-400">Entry Price</div>
                    <div className="font-mono text-gray-200 mt-0.5">
                      {formatNumber(selectedTrade.entry_price)}
                    </div>
                  </div>
                  <div>
                    <div className="text-gray-400">Exit Time</div>
                    <div className="text-gray-200 mt-0.5">
                      {formatTimestamp(selectedTrade.exit_timestamp)}
                    </div>
                  </div>
                  <div>
                    <div className="text-gray-400">Exit Price</div>
                    <div className="font-mono text-gray-200 mt-0.5">
                      {formatNumber(selectedTrade.exit_price)}
                    </div>
                  </div>
                  <div>
                    <div className="text-gray-400">Stop Loss</div>
                    <div className="font-mono text-red-300 mt-0.5">
                      {formatNumber(selectedTrade.stop_loss)}
                    </div>
                  </div>
                  <div>
                    <div className="text-gray-400">Take Profit</div>
                    <div className="font-mono text-emerald-300 mt-0.5">
                      {formatNumber(selectedTrade.take_profit)}
                    </div>
                  </div>
                  <div>
                    <div className="text-gray-400">Exit Reason</div>
                    <div className="text-gray-200 mt-0.5">
                      {selectedTrade.exit_reason || selectedTrade.status || "—"}
                    </div>
                  </div>
                  <div>
                    <div className="text-gray-400">P&amp;L / Risk</div>
                    <div className="font-mono text-gray-200 mt-0.5">
                      {selectedTrade.realized_pnl !== null &&
                      selectedTrade.realized_pnl !== undefined
                        ? formatMoney(selectedTrade.realized_pnl)
                        : "—"}
                      {selectedTrade.risk_amount !== null &&
                      selectedTrade.risk_amount !== undefined
                        ? ` (Risk ${formatMoney(selectedTrade.risk_amount)})`
                        : ""}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </section>

          {/* Recent Trade Activity (Progressive Feed) */}
          {progressData && progressData.recent_events.length > 0 && (
            <section className="overflow-hidden rounded-xl border border-white/[0.07] bg-[#101827]">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.07] p-5">
                <div>
                  <h2 className="font-semibold">Recent Trade Activity</h2>
                  <p className="mt-1 text-sm text-gray-400">
                    Latest simulated entries and exits (newest first). Open
                    entries are not counted as wins or losses until closed.
                  </p>
                </div>
                <span className="text-xs text-gray-500">
                  Showing last {progressData.recent_events.length} event(s)
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-left text-xs">
                  <thead className="border-b border-white/[0.07] bg-[#080d18]/60 text-gray-400">
                    <tr>
                      <th className="px-4 py-3 font-medium">Event</th>
                      <th className="px-4 py-3 font-medium">ID</th>
                      <th className="px-4 py-3 font-medium">Dir</th>
                      <th className="px-4 py-3 font-medium">Vol</th>
                      <th className="px-4 py-3 font-medium">Price</th>
                      <th className="px-4 py-3 font-medium">Timestamp</th>
                      <th className="px-4 py-3 font-medium">Outcome</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.05]">
                    {[...progressData.recent_events]
                      .reverse()
                      .map((ev, index) => (
                        <tr
                          key={`${ev.trade_id}-${ev.event_type}-${index}`}
                          className="hover:bg-white/[0.02]"
                        >
                          <td className="px-4 py-3">
                            <span
                              className={`rounded px-2 py-0.5 font-medium ${
                                ev.event_type === "ENTRY"
                                  ? "bg-blue-500/15 text-blue-300"
                                  : "bg-white/10 text-gray-200"
                              }`}
                            >
                              {ev.event_type === "ENTRY"
                                ? "ENTRY (OPEN)"
                                : `EXIT · ${ev.exit_reason ?? "CLOSED"}`}
                            </span>
                          </td>
                          <td className="px-4 py-3 font-mono text-gray-300">
                            {ev.trade_id}
                          </td>
                          <td className="px-4 py-3">
                            <span
                              className={`rounded px-2 py-0.5 font-medium ${
                                ev.direction === "BUY"
                                  ? "bg-emerald-500/15 text-emerald-400"
                                  : "bg-red-500/15 text-red-400"
                              }`}
                            >
                              {ev.direction}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-gray-300">
                            {formatNumber(ev.volume, 2)}
                          </td>
                          <td className="px-4 py-3 text-gray-200">
                            {formatNumber(ev.price)}
                          </td>
                          <td className="px-4 py-3 text-gray-400">
                            {formatTimestamp(ev.timestamp)}
                          </td>
                          <td className="px-4 py-3">
                            {ev.event_type === "ENTRY" ? (
                              <span className="text-blue-300">Open position</span>
                            ) : ev.realized_pnl !== null ? (
                              <span
                                className={`font-medium ${
                                  ev.realized_pnl >= 0
                                    ? "text-emerald-400"
                                    : "text-red-400"
                                }`}
                              >
                                {formatMoney(ev.realized_pnl)}
                              </span>
                            ) : (
                              "—"
                            )}
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* Trade results */}
          <section className="overflow-hidden rounded-xl border border-white/[0.07] bg-[#101827]">
            <div className="flex flex-wrap items-center justify-between gap-4 border-b border-white/[0.07] p-5">
              <div>
                <h2 className="font-semibold">Simulated Trade Records</h2>
                <p className="mt-1 text-sm text-gray-400">
                  Historical simulation records only (isolated from live MT5
                  execution).
                </p>
              </div>

              <div className="flex flex-wrap gap-2">
                {(
                  [
                    ["closed", `Closed (${results?.counts.closed_trades ?? 0})`],
                    ["open", `Open (${results?.counts.open_trades ?? 0})`],
                    ...(results?.swing_stats
                      ? ([
                          ["swing", `Swing (${results.swing_stats.count})`],
                          ["no_swing", `No-Swing (${results.no_swing_stats?.count ?? 0})`],
                        ] as const)
                      : ([] as const)),
                    [
                      "pending",
                      `Pending (${results?.counts.pending_signals ?? 0})`,
                    ],
                    [
                      "rejected",
                      `Rejected (${results?.counts.rejected_trades ?? 0})`,
                    ],
                  ] as const
                ).map(([tabKey, label]) => (
                  <button
                    key={tabKey}
                    type="button"
                    onClick={() => setActiveTab(tabKey)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                      activeTab === tabKey
                        ? "bg-blue-600 text-white"
                        : "bg-white/[0.04] text-gray-400 hover:text-white"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {activeTrades.length === 0 ? (
              <div className="flex min-h-[160px] flex-col items-center justify-center px-5 text-center">
                <p className="text-sm font-medium text-gray-300">
                  No {activeTab} records
                </p>
                <p className="mt-1 text-xs text-gray-500">
                  {results
                    ? `No ${activeTab} trades were recorded in this simulation.`
                    : "Run a backtest to inspect simulated trade records."}
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[820px] text-left text-xs">
                  <thead className="border-b border-white/[0.07] bg-[#080d18]/60 text-gray-400">
                    <tr>
                      <th className="px-4 py-3 font-medium">ID</th>
                      <th className="px-4 py-3 font-medium">Dir</th>
                      <th className="px-4 py-3 font-medium">Vol</th>
                      <th className="px-4 py-3 font-medium">Entry</th>
                      <th className="px-4 py-3 font-medium">SL / TP</th>
                      <th className="px-4 py-3 font-medium">Exit</th>
                      <th className="px-4 py-3 font-medium">
                        {activeTab === "rejected" ? "Reason" : "P&L / Status"}
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.05]">
                    {activeTrades.map((trade) => {
                      const isSelected = selectedTrade?.trade_id === trade.trade_id;
                      return (
                      <tr
                        key={trade.trade_id}
                        onClick={() => handleSelectTrade(trade)}
                        className={`cursor-pointer transition ${
                          isSelected
                            ? "bg-blue-500/15"
                            : "hover:bg-white/[0.04]"
                        }`}
                      >
                        <td className="px-4 py-3 font-mono text-gray-300">
                          {trade.trade_id}
                        </td>
                        <td className="px-4 py-3">
                          <span
                            className={`rounded px-2 py-0.5 font-medium ${
                              trade.direction === "BUY"
                                ? "bg-emerald-500/15 text-emerald-400"
                                : "bg-red-500/15 text-red-400"
                            }`}
                          >
                            {trade.direction}
                          </span>
                        </td>
                        <td className="px-4 py-3 font-mono text-gray-300">
                          {trade.volume !== null && trade.volume !== undefined
                            ? `${trade.volume.toFixed(2)} lot`
                            : "—"}
                        </td>
                        <td className="px-4 py-3">
                          <div className="text-gray-200">
                            {formatNumber(trade.entry_price)}
                          </div>
                          <div className="text-[11px] text-gray-500">
                            {formatTimestamp(
                              trade.entry_timestamp || trade.signal_timestamp
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-gray-300">
                          <div>SL: {formatNumber(trade.stop_loss)}</div>
                          <div className="text-[11px] text-gray-500">
                            TP: {formatNumber(trade.take_profit)}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="text-gray-200">
                            {formatNumber(trade.exit_price)}
                          </div>
                          <div className="text-[11px] text-gray-500">
                            {trade.exit_reason
                              ? `${trade.exit_reason} · ${formatTimestamp(trade.exit_timestamp)}`
                              : "—"}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          {activeTab === "rejected" ? (
                            <span className="text-amber-300">
                              {trade.rejection_reason || "Rejected"}
                            </span>
                          ) : trade.realized_pnl !== null &&
                            trade.realized_pnl !== undefined ? (
                            <span
                              className={`font-medium ${
                                trade.realized_pnl >= 0
                                  ? "text-emerald-400"
                                  : "text-red-400"
                              }`}
                            >
                              {formatMoney(trade.realized_pnl)}
                            </span>
                          ) : (
                            <span className="text-gray-400">{trade.status}</span>
                          )}
                        </td>
                      </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
            </>
          )}

        </div>
      </main>
    </div>
  );
}
