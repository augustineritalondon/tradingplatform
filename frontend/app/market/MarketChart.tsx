
"use client";

import { useEffect, useRef } from "react";

import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  createChart,
  LineStyle,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";

type Candle = {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume: number;
  spread: number;
};

type MarketChartProps = {
  candles: Candle[];
  marketPrice?: number | null;
};

export default function MarketChart({
  candles,
  marketPrice,
}: MarketChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  const chartRef = useRef<IChartApi | null>(null);

  const candleSeriesRef =
    useRef<ISeriesApi<"Candlestick"> | null>(null);

  const priceLineRef = useRef<IPriceLine | null>(null);

  const lastTimeRef = useRef<UTCTimestamp | null>(null);

  const hasInitialDataRef = useRef(false);

  // Create the chart once.
  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      autoSize: true,

      layout: {
        background: {
          type: ColorType.Solid,
          color: "#0c1422",
        },
        textColor: "#94a3b8",
        fontFamily: "Inter, sans-serif",
        fontSize: 11,
      },

      grid: {
        vertLines: {
          color: "rgba(148,163,184,0.07)",
        },
        horzLines: {
          color: "rgba(148,163,184,0.10)",
        },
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
        scaleMargins: {
          top: 0.1,
          bottom: 0.1,
        },
      },

      timeScale: {
        visible: true,
        borderColor: "rgba(148,163,184,0.2)",
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 5,
        barSpacing: 10,
        minBarSpacing: 3,
      },

      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: false,
      },

      handleScale: {
        axisPressedMouseMove: true,
        mouseWheel: true,
        pinch: true,
      },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: "#22c55e",
      downColor: "#f43f5e",
      borderUpColor: "#22c55e",
      borderDownColor: "#f43f5e",
      wickUpColor: "#22c55e",
      wickDownColor: "#f43f5e",
      borderVisible: false,
      priceLineVisible: false,
      lastValueVisible: true,
    });

    chartRef.current = chart;
    candleSeriesRef.current = candleSeries;

    return () => {
      chart.remove();

      chartRef.current = null;
      candleSeriesRef.current = null;
      priceLineRef.current = null;
      lastTimeRef.current = null;
      hasInitialDataRef.current = false;
    };
  }, []);

  // Load historical candles and update the currently forming candle.
  useEffect(() => {
    const series = candleSeriesRef.current;
    const chart = chartRef.current;

    if (!series || !chart || candles.length === 0) return;

    const chartData = candles
      .map((candle) => {
        const timestamp = new Date(candle.timestamp).getTime();

        if (!Number.isFinite(timestamp)) return null;

        return {
          time: Math.floor(timestamp / 1000) as UTCTimestamp,
          open: candle.open,
          high: candle.high,
          low: candle.low,
          close: candle.close,
        };
      })
      .filter((candle): candle is NonNullable<typeof candle> => candle !== null)
      .sort((a, b) => Number(a.time) - Number(b.time));

    if (chartData.length === 0) return;

    const latest = chartData[chartData.length - 1];

    if (!hasInitialDataRef.current) {
      series.setData(chartData);
      chart.timeScale().fitContent();

      hasInitialDataRef.current = true;
      lastTimeRef.current = latest.time;

      return;
    }

    if (
      lastTimeRef.current === null ||
      latest.time >= lastTimeRef.current
    ) {
      series.update(latest);
      lastTimeRef.current = latest.time;
    } else {
      series.setData(chartData);
      chart.timeScale().fitContent();
      lastTimeRef.current = latest.time;
    }
  }, [candles]);

  // Display the latest MT5 price as a horizontal line.
  useEffect(() => {
    const series = candleSeriesRef.current;

    if (!series) return;

    if (priceLineRef.current) {
      series.removePriceLine(priceLineRef.current);
      priceLineRef.current = null;
    }

    if (
      marketPrice === null ||
      marketPrice === undefined ||
      !Number.isFinite(marketPrice) ||
      marketPrice <= 0
    ) {
      return;
    }

    priceLineRef.current = series.createPriceLine({
      price: marketPrice,
      color: "#38bdf8",
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: true,
      title: "LIVE",
    });
  }, [marketPrice]);

    return (
        <div className="relative w-full overflow-hidden rounded-lg border border-white/[0.06] bg-[#0c1422]">
            <div
            ref={containerRef}
            className="h-[420px] w-full"
            role="img"
            aria-label="Live MT5 candlestick chart with price and time scales"
            />

            {candles.length === 0 && (
            <div className="absolute inset-0 flex items-center justify-center text-sm text-slate-500">
                Waiting for candle data...
            </div>
            )}
        </div>
    );
}
