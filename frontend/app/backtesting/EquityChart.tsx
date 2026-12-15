"use client";

import { useEffect, useRef } from "react";
import {
  AreaSeries,
  ColorType,
  CrosshairMode,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";

export type EquityCurvePoint = {
  timestamp: string;
  balance: number;
  equity: number;
  unrealized_pnl: number;
  drawdown_pct: number;
};

type EquityChartProps = {
  equityCurve: EquityCurvePoint[];
};

function toUtcTimestamp(iso: string): UTCTimestamp {
  // Backend timestamps may be naive ISO strings; treat them consistently as UTC.
  const normalized =
    iso.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  return Math.floor(new Date(normalized).getTime() / 1000) as UTCTimestamp;
}

export default function EquityChart({ equityCurve }: EquityChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const equitySeriesRef = useRef<ISeriesApi<"Area"> | null>(null);
  const balanceSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);

  // Create chart and series once on mount.
  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      autoSize: true,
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
      },
      timeScale: {
        borderColor: "rgba(148,163,184,0.2)",
        timeVisible: true,
        secondsVisible: false,
      },
    });

    const equitySeries = chart.addSeries(AreaSeries, {
      lineColor: "#3b82f6",
      topColor: "rgba(59, 130, 246, 0.28)",
      bottomColor: "rgba(59, 130, 246, 0.02)",
      lineWidth: 2,
      title: "Equity",
    });

    const balanceSeries = chart.addSeries(LineSeries, {
      color: "#94a3b8",
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      title: "Balance",
    });

    chartRef.current = chart;
    equitySeriesRef.current = equitySeries;
    balanceSeriesRef.current = balanceSeries;

    return () => {
      chart.remove();
      chartRef.current = null;
      equitySeriesRef.current = null;
      balanceSeriesRef.current = null;
    };
  }, []);

  // Update series data in-place as progressive or final equity points arrive.
  useEffect(() => {
    if (!equitySeriesRef.current || !balanceSeriesRef.current || !chartRef.current) {
      return;
    }

    if (equityCurve.length === 0) {
      equitySeriesRef.current.setData([]);
      balanceSeriesRef.current.setData([]);
      return;
    }

    const byTime = new Map<UTCTimestamp, EquityCurvePoint>();
    for (const point of equityCurve) {
      const t = toUtcTimestamp(point.timestamp);
      if (Number.isFinite(t)) {
        byTime.set(t, point);
      }
    }

    const sortedTimes = Array.from(byTime.keys()).sort((a, b) => a - b);
    equitySeriesRef.current.setData(
      sortedTimes.map((time) => ({
        time,
        value: byTime.get(time)!.equity,
      }))
    );
    balanceSeriesRef.current.setData(
      sortedTimes.map((time) => ({
        time,
        value: byTime.get(time)!.balance,
      }))
    );

    chartRef.current.timeScale().fitContent();
  }, [equityCurve]);

  return <div ref={containerRef} className="h-[300px] w-full" />;
}
