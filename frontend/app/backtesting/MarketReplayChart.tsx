"use client";

import { useEffect, useRef } from "react";
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";

export type ReplayCandle = {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
};

export type ReplayTradeMarker = {
  trade_id: string;
  event_type: "ENTRY" | "EXIT";
  direction: "BUY" | "SELL";
  price: number;
  timestamp: string;
  exit_reason?: string | null;
};

export type ActiveTradeLevel = {
  trade_id: string;
  direction: "BUY" | "SELL";
  entry_price: number;
  stop_loss: number;
  take_profit: number;
  exit_price?: number | null;
};

type MarketReplayChartProps = {
  symbol: string;
  candles: ReplayCandle[];
  markers: ReplayTradeMarker[];
  activePositions: ActiveTradeLevel[];
  selectedTrade?: ActiveTradeLevel | null;
  currentTimestamp?: string | null;
};

function toUtcTimestamp(iso: string): UTCTimestamp {
  const normalized =
    iso.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  return Math.floor(new Date(normalized).getTime() / 1000) as UTCTimestamp;
}

export default function MarketReplayChart({
  symbol,
  candles,
  markers,
  activePositions,
  selectedTrade,
  currentTimestamp,
}: MarketReplayChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const markersPluginRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const priceLinesRef = useRef<IPriceLine[]>([]);

  // Create CandlestickSeries chart once on mount.
  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      autoSize: true,
      handleScroll: true,
      handleScale: true,
      layout: {
        background: {
          type: ColorType.Solid,
          color: "#080d18",
        },
        textColor: "#94a3b8",
        fontFamily: "Inter, sans-serif",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "rgba(148,163,184,0.07)" },
        horzLines: { color: "rgba(148,163,184,0.10)" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          color: "rgba(148,163,184,0.5)",
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: "#334155",
        },
        horzLine: {
          color: "rgba(148,163,184,0.5)",
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: "#334155",
        },
      },
      rightPriceScale: {
        visible: true,
        borderColor: "rgba(148,163,184,0.2)",
        scaleMargins: { top: 0.12, bottom: 0.12 },
      },
      timeScale: {
        borderColor: "rgba(148,163,184,0.2)",
        timeVisible: true,
        secondsVisible: false,
      },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: "#10b981",
      downColor: "#ef4444",
      borderUpColor: "#10b981",
      borderDownColor: "#ef4444",
      wickUpColor: "#34d399",
      wickDownColor: "#f87171",
      wickVisible: true,
      borderVisible: true,
    });

    const markersPlugin = createSeriesMarkers(candleSeries, []);

    chartRef.current = chart;
    candleSeriesRef.current = candleSeries;
    markersPluginRef.current = markersPlugin;

    return () => {
      priceLinesRef.current = [];
      markersPluginRef.current = null;
      candleSeriesRef.current = null;
      chart.remove();
      chartRef.current = null;
    };
  }, []);

  // Update OHLC candles, entry/exit markers, and active SL/TP price lines in-place.
  useEffect(() => {
    const series = candleSeriesRef.current;
    const markersPlugin = markersPluginRef.current;
    const chart = chartRef.current;
    if (!series || !markersPlugin || !chart) return;

    if (candles.length === 0) {
      series.setData([]);
      markersPlugin.setMarkers([]);
    } else {
      const byTime = new Map<UTCTimestamp, ReplayCandle>();
      for (const c of candles) {
        const t = toUtcTimestamp(c.timestamp);
        if (Number.isFinite(t)) {
          byTime.set(t, c);
        }
      }

      const sortedTimes = Array.from(byTime.keys()).sort((a, b) => a - b);
      series.setData(
        sortedTimes.map((time) => {
          const c = byTime.get(time)!;
          return {
            time,
            open: c.open,
            high: c.high,
            low: c.low,
            close: c.close,
          };
        })
      );

      const minTime = sortedTimes[0];
      const maxTime = sortedTimes[sortedTimes.length - 1];

      const chartMarkers: SeriesMarker<Time>[] = [];
      for (const m of markers) {
        if (!m.timestamp) continue;
        const t = toUtcTimestamp(m.timestamp);
        if (!Number.isFinite(t) || t < minTime || t > maxTime) continue;

        if (m.event_type === "ENTRY") {
          const isBuy = m.direction === "BUY";
          chartMarkers.push({
            time: t,
            position: isBuy ? "belowBar" : "aboveBar",
            color: isBuy ? "#10b981" : "#ef4444",
            shape: isBuy ? "arrowUp" : "arrowDown",
            text: `${m.direction} ${m.trade_id}`,
          });
        } else {
          const isTp = m.exit_reason === "TAKE_PROFIT";
          const isSl = m.exit_reason === "STOP_LOSS";
          chartMarkers.push({
            time: t,
            position: m.direction === "BUY" ? "aboveBar" : "belowBar",
            color: isTp ? "#3b82f6" : isSl ? "#f59e0b" : "#a855f7",
            shape: isTp ? "circle" : isSl ? "square" : "circle",
            text: isTp
              ? `TP ${m.trade_id}`
              : isSl
              ? `SL ${m.trade_id}`
              : `EXIT ${m.trade_id}`,
          });
        }
      }

      chartMarkers.sort((a, b) => Number(a.time) - Number(b.time));
      markersPlugin.setMarkers(chartMarkers);
      if (selectedTrade) {
        chart.timeScale().fitContent();
      } else {
        chart.timeScale().scrollToRealTime();
      }
    }

    for (const line of priceLinesRef.current) {
      series.removePriceLine(line);
    }
    priceLinesRef.current = [];

    const levelsToDraw = selectedTrade ? [selectedTrade] : activePositions;
    for (const pos of levelsToDraw) {
      priceLinesRef.current.push(
        series.createPriceLine({
          price: pos.entry_price,
          color: "#3b82f6",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: `${pos.direction} Entry (${pos.trade_id})`,
        }),
        series.createPriceLine({
          price: pos.stop_loss,
          color: "#ef4444",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: `SL (${pos.trade_id})`,
        }),
        series.createPriceLine({
          price: pos.take_profit,
          color: "#10b981",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: `TP (${pos.trade_id})`,
        })
      );
      if (typeof pos.exit_price === "number" && Number.isFinite(pos.exit_price)) {
        priceLinesRef.current.push(
          series.createPriceLine({
            price: pos.exit_price,
            color: "#a855f7",
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: `Exit (${pos.trade_id})`,
          })
        );
      }
    }
  }, [candles, markers, activePositions, selectedTrade]);

  const latestCandle = candles.length > 0 ? candles[candles.length - 1] : null;
  const displayTime = (currentTimestamp || latestCandle?.timestamp || "—")
    .replace("T", " ")
    .slice(0, 19);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/[0.07] bg-[#080d18] px-3.5 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-semibold text-white">{symbol} · M1</span>
          <span className="rounded bg-blue-500/15 px-2 py-0.5 font-mono text-blue-300">
            Replay Time: {displayTime}
          </span>
          {activePositions.length > 0 && (
            <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-emerald-300">
              {activePositions.length} active position(s)
            </span>
          )}
        </div>

        {latestCandle && (
          <div className="flex flex-wrap items-center gap-3 font-mono text-gray-300">
            <span>O: {latestCandle.open.toFixed(3)}</span>
            <span>H: {latestCandle.high.toFixed(3)}</span>
            <span>L: {latestCandle.low.toFixed(3)}</span>
            <span>C: {latestCandle.close.toFixed(3)}</span>
          </div>
        )}
      </div>

      <div ref={containerRef} className="h-[380px] w-full" />
    </div>
  );
}
