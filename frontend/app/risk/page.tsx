
"use client";

import { useState } from "react";
import Sidebar from "../components/Sidebar";

const initialInstruments = [
  {
    symbol: "Volatility 10 Index",
    enabled: true,
    risk: "1",
    maxLot: "1",
    maxPositions: "2",
  },
  {
    symbol: "Volatility 25 Index",
    enabled: true,
    risk: "1",
    maxLot: "1",
    maxPositions: "2",
  },
  {
    symbol: "Volatility 50 Index",
    enabled: true,
    risk: "0.75",
    maxLot: "1",
    maxPositions: "2",
  },
  {
    symbol: "Volatility 75 Index",
    enabled: true,
    risk: "0.5",
    maxLot: "1",
    maxPositions: "1",
  },
  {
    symbol: "Volatility 100 Index",
    enabled: true,
    risk: "0.5",
    maxLot: "1",
    maxPositions: "1",
  },
];

export default function RiskManagementPage() {
  const [riskPerTrade, setRiskPerTrade] = useState("1");
  const [dailyLossLimit, setDailyLossLimit] = useState("3");
  const [maxOpenPositions, setMaxOpenPositions] = useState("5");
  const [maxDailyTrades, setMaxDailyTrades] = useState("10");
  const [consecutiveLossLimit, setConsecutiveLossLimit] = useState("3");

  const [instruments, setInstruments] = useState(initialInstruments);
  const [selectedSymbol, setSelectedSymbol] = useState(
    "Volatility 25 Index"
  );

  const [emergencyStop, setEmergencyStop] = useState(false);

  const selectedInstrument = instruments.find(
    (item) => item.symbol === selectedSymbol
  );

  function updateInstrument(
    field: "enabled" | "risk" | "maxLot" | "maxPositions",
    value: string | boolean
  ) {
    setInstruments((current) =>
      current.map((item) =>
        item.symbol === selectedSymbol
          ? { ...item, [field]: value }
          : item
      )
    );
  }

  return (
    <div className="min-h-screen bg-[#080d18] text-white">
      <Sidebar />

      <main className="min-h-screen lg:ml-[250px]">
        <header className="border-b border-white/[0.07] px-6 py-5 lg:px-8">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-semibold">Risk Management</h1>
              <p className="mt-1 text-sm text-gray-400">
                Manage account-wide and instrument-specific trading risk.
              </p>
            </div>

            <span className="rounded-full border border-amber-500/20 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-400">
              Backend integration pending
            </span>
          </div>
        </header>

        <div className="space-y-6 p-6 lg:p-8">

          {/* GLOBAL SETTINGS */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6">
            <div className="mb-6">
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold">Global Settings</h2>
                <span className="rounded-full bg-blue-500/10 px-2 py-1 text-[10px] text-blue-400">
                  Account-wide
                </span>
              </div>
              <p className="mt-1 text-sm text-gray-400">
                These limits apply across all enabled trading instruments.
              </p>
            </div>

            <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
              {[
                {
                  label: "Default risk per trade",
                  description: "Used when an instrument has no custom risk override.",
                  value: riskPerTrade,
                  setter: setRiskPerTrade,
                  suffix: "%",
                  step: "0.1",
                },
                {
                  label: "Daily loss limit",
                  description: "Maximum account loss allowed in one trading day.",
                  value: dailyLossLimit,
                  setter: setDailyLossLimit,
                  suffix: "%",
                  step: "0.1",
                },
                {
                  label: "Maximum open positions",
                  description: "Maximum simultaneous positions across all instruments.",
                  value: maxOpenPositions,
                  setter: setMaxOpenPositions,
                  suffix: " positions",
                  step: "1",
                },
                {
                  label: "Maximum daily trades",
                  description: "Maximum number of new trades opened per day.",
                  value: maxDailyTrades,
                  setter: setMaxDailyTrades,
                  suffix: " trades",
                  step: "1",
                },
                {
                  label: "Consecutive loss limit",
                  description: "Pause new entries after this many consecutive losses.",
                  value: consecutiveLossLimit,
                  setter: setConsecutiveLossLimit,
                  suffix: " losses",
                  step: "1",
                },
              ].map((setting) => (
                <div key={setting.label}>
                  <label className="mb-2 block text-sm font-medium">
                    {setting.label}
                  </label>
                  <div className="relative">
                    <input
                      type="number"
                      min="0"
                      step={setting.step}
                      value={setting.value}
                      onChange={(e) => setting.setter(e.target.value)}
                      className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 pr-16 text-sm outline-none focus:border-blue-500"
                    />
                    <span className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-gray-500">
                      {setting.suffix}
                    </span>
                  </div>
                  <p className="mt-2 text-xs leading-5 text-gray-500">
                    {setting.description}
                  </p>
                </div>
              ))}
            </div>

            <div className="mt-6 border-t border-white/[0.07] pt-5">
              <button
                disabled
                className="cursor-not-allowed rounded-lg bg-blue-600/40 px-5 py-3 text-sm font-medium text-white/60"
              >
                Save Global Settings
              </button>
            </div>
          </section>

          {/* INSTRUMENT SETTINGS */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6">
            <div className="mb-6">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-base font-semibold">
                      Instrument Settings
                    </h2>
                    <span className="rounded-full bg-purple-500/10 px-2 py-1 text-[10px] text-purple-400">
                      Per instrument
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-gray-400">
                    Configure individual risk limits for each synthetic index.
                  </p>
                </div>

                <span className="rounded-lg border border-amber-500/20 bg-amber-500/10 px-3 py-2 text-xs text-amber-400">
                  MT5 specifications pending
                </span>
              </div>
            </div>

            <div className="grid gap-5 lg:grid-cols-[240px_1fr]">

              {/* Instrument list */}
              <div className="space-y-2">
                <p className="mb-3 text-xs font-medium uppercase tracking-wider text-gray-500">
                  Instruments
                </p>

                {instruments.map((instrument) => (
                  <button
                    key={instrument.symbol}
                    onClick={() => setSelectedSymbol(instrument.symbol)}
                    className={`w-full rounded-lg border p-3 text-left transition ${
                      selectedSymbol === instrument.symbol
                        ? "border-blue-500/40 bg-blue-500/10"
                        : "border-white/[0.06] bg-[#080d18] hover:border-white/20"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium">
                        {instrument.symbol}
                      </span>
                      <span
                        className={`h-2 w-2 rounded-full ${
                          instrument.enabled ? "bg-green-400" : "bg-gray-600"
                        }`}
                      />
                    </div>
                    <p className="mt-1 text-xs text-gray-500">
                      Risk: {instrument.risk}%
                    </p>
                  </button>
                ))}
              </div>

              {/* Selected instrument configuration */}
              {selectedInstrument && (
                <div className="rounded-lg border border-white/[0.06] bg-[#080d18] p-4 lg:p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/[0.07] pb-5">
                    <div>
                      <h3 className="font-semibold">
                        {selectedInstrument.symbol}
                      </h3>
                      <p className="mt-1 text-xs text-gray-500">
                        Instrument risk configuration
                      </p>
                    </div>

                    <button
                      onClick={() =>
                        updateInstrument(
                          "enabled",
                          !selectedInstrument.enabled
                        )
                      }
                      className={`rounded-lg px-3 py-2 text-xs font-medium ${
                        selectedInstrument.enabled
                          ? "bg-green-500/10 text-green-400"
                          : "bg-gray-500/10 text-gray-400"
                      }`}
                    >
                      {selectedInstrument.enabled
                        ? "Trading enabled"
                        : "Trading disabled"}
                    </button>
                  </div>

                  {/* MT5 specifications */}
                  <div className="mt-5">
                    <div className="mb-3 flex items-center justify-between">
                      <h4 className="text-sm font-medium">
                        MT5 Instrument Specifications
                      </h4>
                      <span className="text-[10px] text-amber-400">
                        Awaiting MT5 data
                      </span>
                    </div>

                    <div className="grid grid-cols-3 gap-3">
                      {[
                        { label: "Minimum lot", value: "—" },
                        { label: "Maximum lot", value: "—" },
                        { label: "Volume step", value: "—" },
                      ].map((spec) => (
                        <div
                          key={spec.label}
                          className="rounded-lg border border-white/[0.06] bg-[#101827] p-3"
                        >
                          <p className="text-[10px] text-gray-500">
                            {spec.label}
                          </p>
                          <p className="mt-2 text-lg font-semibold">
                            {spec.value}
                          </p>
                        </div>
                      ))}
                    </div>
                    <p className="mt-3 text-xs leading-5 text-gray-500">
                      Actual volume limits and contract specifications will
                      be retrieved directly from your connected MT5 terminal.
                    </p>
                  </div>

                  {/* Custom risk */}
                  <div className="mt-6 space-y-5">
                    <div>
                      <label className="mb-2 block text-sm font-medium">
                        Risk per trade
                      </label>
                      <div className="relative">
                        <input
                          type="number"
                          min="0.1"
                          max="5"
                          step="0.1"
                          value={selectedInstrument.risk}
                          onChange={(e) =>
                            updateInstrument("risk", e.target.value)
                          }
                          className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-3 pr-10 text-sm outline-none focus:border-blue-500"
                        />
                        <span className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-gray-500">
                          %
                        </span>
                      </div>
                      <p className="mt-2 text-xs text-gray-500">
                        Overrides the global risk percentage for this instrument.
                      </p>
                    </div>

                    <div>
                      <label className="mb-2 block text-sm font-medium">
                        Maximum lot size
                      </label>
                      <input
                        type="number"
                        min="0.01"
                        step="0.01"
                        value={selectedInstrument.maxLot}
                        onChange={(e) =>
                          updateInstrument("maxLot", e.target.value)
                        }
                        className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-3 text-sm outline-none focus:border-blue-500"
                      />
                      <p className="mt-2 text-xs text-gray-500">
                        Your own maximum cap, subject to MT5 volume limits.
                      </p>
                    </div>

                    <div>
                      <label className="mb-2 block text-sm font-medium">
                        Maximum open positions
                      </label>
                      <input
                        type="number"
                        min="1"
                        step="1"
                        value={selectedInstrument.maxPositions}
                        onChange={(e) =>
                          updateInstrument("maxPositions", e.target.value)
                        }
                        className="w-full rounded-lg border border-white/10 bg-[#101827] px-3 py-3 text-sm outline-none focus:border-blue-500"
                      />
                      <p className="mt-2 text-xs text-gray-500">
                        Maximum simultaneous positions for this instrument.
                      </p>
                    </div>
                  </div>

                  <div className="mt-6 border-t border-white/[0.07] pt-5">
                    <button
                      disabled
                      className="cursor-not-allowed rounded-lg bg-blue-600/40 px-5 py-3 text-sm font-medium text-white/60"
                    >
                      Save Instrument Settings
                    </button>
                  </div>
                </div>
              )}
            </div>
          </section>

          {/* PROTECTION RULES */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6">
            <h2 className="font-semibold">Protection Rules</h2>
            <p className="mt-1 text-sm text-gray-400">
              Safeguards the trading engine must enforce before executing orders.
            </p>

            <div className="mt-5 space-y-4">
              {[
                {
                  title: "Daily loss protection",
                  description:
                    "Block new trades when the account reaches its daily loss limit.",
                },
                {
                  title: "Instrument volume validation",
                  description:
                    "Validate minimum lot, maximum lot and volume step using MT5 specifications.",
                },
                {
                  title: "Automatic position sizing",
                  description:
                    "Calculate volume from permitted monetary risk and stop-loss distance.",
                },
                {
                  title: "Stop-loss validation",
                  description:
                    "Reject trades without a valid stop loss or acceptable risk.",
                },
                {
                  title: "Duplicate trade prevention",
                  description:
                    "Prevent duplicate entries for the same strategy and instrument.",
                },
                {
                  title: "Market and account connection checks",
                  description:
                    "Block new trades when market data is stale or account connection is unavailable.",
                },
                {
                  title: "Live mode restart protection",
                  description:
                    "Never automatically reactivate live trading after a restart.",
                },
              ].map((rule) => (
                <div
                  key={rule.title}
                  className="flex items-start gap-3 border-b border-white/[0.05] pb-4 last:border-0 last:pb-0"
                >
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded bg-blue-500/10 text-blue-400">
                    ✓
                  </span>
                  <div>
                    <p className="text-sm font-medium">{rule.title}</p>
                    <p className="mt-1 text-xs leading-5 text-gray-500">
                      {rule.description}
                    </p>
                  </div>
                  <span className="ml-auto shrink-0 rounded-full bg-amber-500/10 px-2 py-1 text-[10px] text-amber-400">
                    Planned
                  </span>
                </div>
              ))}
            </div>
          </section>

          {/* EMERGENCY STOP */}
          <section className="rounded-xl border border-red-500/20 bg-red-500/[0.04] p-5 lg:p-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="font-semibold text-red-400">
                  Emergency Stop
                </h2>
                <p className="mt-1 text-sm text-gray-400">
                  Immediately stop automated trading when connected to the execution engine.
                </p>
              </div>

              <span
                className={`rounded-full px-3 py-1.5 text-xs ${
                  emergencyStop
                    ? "bg-red-500/20 text-red-400"
                    : "bg-gray-500/10 text-gray-400"
                }`}
              >
                {emergencyStop ? "Stop requested (preview)" : "Not activated"}
              </span>
            </div>

            <button
              onClick={() => setEmergencyStop(!emergencyStop)}
              className="mt-5 rounded-lg border border-red-500/30 px-5 py-3 text-sm font-medium text-red-400 transition hover:bg-red-500/10"
            >
              {emergencyStop
                ? "Clear preview state"
                : "Test emergency stop UI"}
            </button>

            <p className="mt-3 text-xs text-gray-500">
              This is only a visual preview. It does not currently stop MT5
              or close existing positions.
            </p>
          </section>

          <p className="text-xs leading-5 text-gray-600">
            Risk settings are currently stored in page state only. Backend
            persistence, MT5 instrument specifications and execution safeguards
            must be implemented before these settings can control actual trades.
          </p>
        </div>
      </main>
    </div>
  );
}
