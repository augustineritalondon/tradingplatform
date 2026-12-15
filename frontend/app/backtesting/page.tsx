"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Sidebar from "../components/Sidebar";
import EquityChart, { type EquityCurvePoint } from "./EquityChart";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

type StrategyOption = {
  strategy_id: string;
  display_name: string;
  required_timeframes: string[];
  decision_timeframe: string;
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
  };
};

type RunStatus = {
  run_id: string;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "FAILED";
  processed_candles: number;
  total_candles: number;
  progress_pct: number;
  elapsed_seconds: number;
  error: string | null;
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
  commission?: number | null;
  realized_pnl?: number | null;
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
  };
  closed_trades: TradeRecord[];
  open_trades: TradeRecord[];
  pending_signals: TradeRecord[];
  rejected_trades: TradeRecord[];
  equity_curve: EquityCurvePoint[];
};

type TradeTab = "closed" | "open" | "pending" | "rejected";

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

  const [runStatus, setRunStatus] = useState<RunStatus | null>(null);
  const [results, setResults] = useState<BacktestResults | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [activeTab, setActiveTab] = useState<TradeTab>("closed");

  const applyMetadata = useCallback((data: MetadataResponse) => {
    setMetadata(data);

    if (data.strategies.length > 0) {
      setStrategyId((prev) =>
        data.strategies.some((s) => s.strategy_id === prev)
          ? prev
          : data.strategies[0].strategy_id
      );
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

  useEffect(() => {
    if (
      !runStatus ||
      (runStatus.status !== "PENDING" && runStatus.status !== "RUNNING")
    ) {
      return;
    }

    let cancelled = false;
    const poll = async () => {
      try {
        const res = await fetch(
          `${API_BASE_URL}/backtesting/runs/${runStatus.run_id}`
        );
        if (!res.ok) {
          throw new Error(`Status check failed (${res.status})`);
        }
        const updated: RunStatus = await res.json();
        if (cancelled) return;
        setRunStatus(updated);

        if (updated.status === "COMPLETED") {
          const resultsRes = await fetch(
            `${API_BASE_URL}/backtesting/runs/${updated.run_id}/results`
          );
          if (!resultsRes.ok) {
            throw new Error(`Failed to fetch results (${resultsRes.status})`);
          }
          const resultData: BacktestResults = await resultsRes.json();
          if (!cancelled) {
            setResults(resultData);
            setActiveTab("closed");
          }
        }
      } catch (err) {
        if (!cancelled) {
          setSubmitError(
            err instanceof Error ? err.message : "Failed to poll backtest status"
          );
        }
      }
    };

    const timer = setInterval(() => {
      void poll();
    }, 1000);

    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [runStatus]);

  const handleRunBacktest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isRunActive || !strategyId || !symbol) return;

    setSubmitError(null);
    setResults(null);
    setIsSubmitting(true);

    try {
      const response = await fetch(`${API_BASE_URL}/backtesting/runs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          strategy_id: strategyId,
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

      setRunStatus(body as RunStatus);
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : "Unable to start backtest run"
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const activeTrades: TradeRecord[] = useMemo(() => {
    if (!results) return [];
    switch (activeTab) {
      case "closed":
        return results.closed_trades;
      case "open":
        return results.open_trades;
      case "pending":
        return results.pending_signals;
      case "rejected":
        return results.rejected_trades;
    }
  }, [results, activeTab]);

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
                  Select a registered strategy, verified dataset, date range, and
                  risk parameters. Position sizing is calculated dynamically from
                  risk % and stop-loss distance.
                </p>
              </div>
              {selectedStrategy && (
                <div className="rounded-lg border border-white/10 bg-[#080d18] px-3 py-2 text-xs text-gray-400">
                  Decision TF:{" "}
                  <span className="font-medium text-white">
                    {selectedStrategy.decision_timeframe}
                  </span>{" "}
                  · Required:{" "}
                  <span className="font-medium text-white">
                    {selectedStrategy.required_timeframes.join(", ")}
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
                    onChange={(e) => setStrategyId(e.target.value)}
                    disabled={isRunActive || !metadata?.strategies.length}
                    className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-60"
                  >
                    {metadata?.strategies.map((item) => (
                      <option key={item.strategy_id} value={item.strategy_id}>
                        {item.display_name} ({item.strategy_id})
                      </option>
                    ))}
                  </select>
                </div>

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
                    step="0.1"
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
                          : "bg-blue-500/15 text-blue-400"
                      }`}
                    >
                      {runStatus.status}
                    </span>
                  )}
                </div>

                {runStatus && (
                  <div className="text-xs text-gray-400">
                    {runStatus.processed_candles.toLocaleString()} /{" "}
                    {runStatus.total_candles.toLocaleString()} M1 candles (
                    {runStatus.progress_pct.toFixed(1)}%) ·{" "}
                    {runStatus.elapsed_seconds.toFixed(1)}s
                  </div>
                )}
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

              {(submitError || runStatus?.error) && (
                <p className="mt-3 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-300">
                  {submitError || runStatus?.error}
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
                  <span className="ml-2 rounded border border-blue-500/30 bg-blue-500/10 px-2 py-0.5 text-xs font-medium text-blue-400">
                    {results.mode}
                  </span>
                )}
              </h2>
              <span className="text-xs text-gray-500">
                {results
                  ? `${results.processed_candles.toLocaleString()} M1 candles · ${results.decision_count.toLocaleString()} decisions`
                  : "No backtest results yet"}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Net Profit (Closed)</p>
                <p
                  className={`mt-3 text-2xl font-semibold ${
                    results
                      ? results.performance.net_profit >= 0
                        ? "text-emerald-400"
                        : "text-red-400"
                      : ""
                  }`}
                >
                  {results ? formatMoney(results.performance.net_profit) : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `${results.performance.total_return_pct.toFixed(2)}% return`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Win Rate</p>
                <p className="mt-3 text-2xl font-semibold">
                  {results ? `${results.performance.win_rate.toFixed(1)}%` : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `${results.performance.winning_trades}W / ${results.performance.losing_trades}L / ${results.performance.breakeven_trades}BE`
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
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Max Drawdown</p>
                <p className="mt-3 text-2xl font-semibold text-amber-400">
                  {results
                    ? formatMoney(results.performance.max_drawdown)
                    : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `${results.performance.max_drawdown_pct.toFixed(2)}% of peak equity`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Closed Trades</p>
                <p className="mt-3 text-2xl font-semibold">
                  {results ? results.performance.total_trades : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `${results.counts.open_trades} open · ${results.counts.pending_signals} pending · ${results.counts.rejected_trades} rejected`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Ending Balance</p>
                <p className="mt-3 text-2xl font-semibold">
                  {results ? formatMoney(results.account.balance) : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `Started at ${formatMoney(results.account.initial_balance)}`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Current Equity</p>
                <p className="mt-3 text-2xl font-semibold">
                  {results ? formatMoney(results.account.equity) : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `Peak ${formatMoney(results.account.peak_equity)}`
                    : "Awaiting results"}
                </p>
              </div>

              <div className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
                <p className="text-sm text-gray-400">Unrealized P&L</p>
                <p
                  className={`mt-3 text-2xl font-semibold ${
                    results
                      ? results.account.unrealized_pnl >= 0
                        ? "text-emerald-400"
                        : "text-red-400"
                      : ""
                  }`}
                >
                  {results
                    ? formatMoney(results.account.unrealized_pnl)
                    : "—"}
                </p>
                <p className="mt-2 text-xs text-gray-500">
                  {results
                    ? `${results.counts.open_trades} open position(s)`
                    : "Awaiting results"}
                </p>
              </div>
            </div>
          </section>

          {/* Equity Chart */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5">
            <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-semibold">
                  Historical Equity Curve{" "}
                  <span className="ml-2 text-xs font-normal text-blue-400">
                    Equity (solid) · Balance (dashed)
                  </span>
                </h2>
                <p className="mt-1 text-sm text-gray-400">
                  Mark-to-market account equity across the selected historical
                  simulation period.
                </p>
              </div>
            </div>

            {results && results.equity_curve.length > 0 ? (
              <EquityChart equityCurve={results.equity_curve} />
            ) : (
              <div className="flex h-[280px] flex-col items-center justify-center rounded-lg border border-dashed border-white/10 bg-[#080d18]">
                <p className="text-sm font-medium text-gray-300">
                  {isRunActive
                    ? "Simulation in progress..."
                    : "No historical equity curve yet"}
                </p>
                <p className="mt-1 text-xs text-gray-500">
                  Run a backtest to plot historical equity and balance.
                </p>
              </div>
            )}
          </section>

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
                    {activeTrades.map((trade) => (
                      <tr key={trade.trade_id} className="hover:bg-white/[0.02]">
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
                        <td className="px-4 py-3 text-gray-300">
                          {formatNumber(trade.volume, 2)}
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
                    ))}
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
