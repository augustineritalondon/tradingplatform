
"use client";

import { useState } from "react";
import Sidebar from "../components/Sidebar";

export default function SettingsPage() {
  const [accountType, setAccountType] = useState("demo");
  const [notifications, setNotifications] = useState({
    tradeOpened: true,
    tradeClosed: true,
    riskAlerts: true,
    connectionAlerts: true,
    strategyAlerts: false,
  });
  const [refreshInterval, setRefreshInterval] = useState("5");
  const [timezone, setTimezone] = useState("Africa/Lagos");
  const [confirmLive, setConfirmLive] = useState(false);

  function toggleNotification(key: keyof typeof notifications) {
    setNotifications((current) => ({
      ...current,
      [key]: !current[key],
    }));
  }

  const notificationOptions = [
    {
      key: "tradeOpened" as const,
      title: "Trade opened",
      description: "Get notified whenever the system opens a position.",
    },
    {
      key: "tradeClosed" as const,
      title: "Trade closed",
      description: "Get notified when an open position is closed.",
    },
    {
      key: "riskAlerts" as const,
      title: "Risk alerts",
      description: "Receive alerts when account risk limits are approached or reached.",
    },
    {
      key: "connectionAlerts" as const,
      title: "Connection alerts",
      description: "Get notified when MT5 or the backend disconnects.",
    },
    {
      key: "strategyAlerts" as const,
      title: "Strategy alerts",
      description: "Receive notifications about strategy signals and analysis.",
    },
  ];

  return (
    <div className="min-h-screen bg-[#080d18] text-white">
      <Sidebar />

      <main className="min-h-screen lg:ml-[250px]">
        <header className="border-b border-white/[0.07] px-6 py-5 lg:px-8">
          <div>
            <h1 className="text-2xl font-semibold">Settings</h1>
            <p className="mt-1 text-sm text-gray-400">
              Manage your trading connection, account and platform preferences.
            </p>
          </div>
        </header>

        <div className="space-y-6 p-6 lg:p-8">

          {/* MT5 CONNECTION */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="font-semibold">MetaTrader 5 Connection</h2>
                <p className="mt-1 text-sm text-gray-400">
                  Connection between the dashboard, trading engine and MT5 terminal.
                </p>
              </div>
              <span className="rounded-full bg-amber-500/10 px-3 py-1.5 text-xs text-amber-400">
                Backend status integration pending
              </span>
            </div>

            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              {[
                { label: "MT5 terminal", value: "Not connected" },
                { label: "Trading engine", value: "Status unavailable" },
                { label: "Account server", value: "Awaiting connection" },
                { label: "Last heartbeat", value: "—" },
              ].map((item) => (
                <div
                  key={item.label}
                  className="rounded-lg border border-white/[0.06] bg-[#080d18] p-4"
                >
                  <p className="text-xs text-gray-500">{item.label}</p>
                  <p className="mt-2 text-sm font-medium">{item.value}</p>
                </div>
              ))}
            </div>

            <p className="mt-4 text-xs leading-5 text-gray-500">
              These are placeholders. We will display actual connection health
              and account information from the backend.
            </p>
          </section>

          {/* ACCOUNT */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6">
            <h2 className="font-semibold">Trading Account</h2>
            <p className="mt-1 text-sm text-gray-400">
              Select the account environment you want the platform to use.
            </p>

            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              {[
                {
                  id: "demo",
                  title: "Demo Account",
                  description: "Practice and test strategies using virtual funds.",
                },
                {
                  id: "real",
                  title: "Real Account",
                  description: "Trade with real funds after explicit live activation.",
                },
              ].map((account) => (
                <button
                  key={account.id}
                  onClick={() => setAccountType(account.id)}
                  className={`rounded-xl border p-4 text-left transition ${
                    accountType === account.id
                      ? account.id === "demo"
                        ? "border-blue-500/40 bg-blue-500/[0.07]"
                        : "border-red-500/40 bg-red-500/[0.05]"
                      : "border-white/[0.07] bg-[#080d18] hover:border-white/20"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{account.title}</span>
                    <span
                      className={`h-4 w-4 rounded-full border-2 ${
                        accountType === account.id
                          ? account.id === "demo"
                            ? "border-blue-400 bg-blue-400"
                            : "border-red-400 bg-red-400"
                          : "border-gray-600"
                      }`}
                    />
                  </div>
                  <p className="mt-2 text-xs leading-5 text-gray-500">
                    {account.description}
                  </p>
                </button>
              ))}
            </div>

            <div className="mt-5 rounded-lg border border-amber-500/20 bg-amber-500/[0.04] p-4">
              <p className="text-sm font-medium text-amber-400">
                Account selection preview only
              </p>
              <p className="mt-1 text-xs leading-5 text-gray-500">
                This selection does not switch your MT5 account or authorize
                real trading. Actual account verification and switching will
                be handled by the backend.
              </p>
            </div>
          </section>

          {/* LIVE TRADING SAFETY */}
          <section className="rounded-xl border border-red-500/20 bg-red-500/[0.03] p-5 lg:p-6">
            <h2 className="font-semibold text-red-400">Live Trading Safety</h2>
            <p className="mt-1 text-sm text-gray-400">
              Real-money trading must require a deliberate activation.
            </p>

            <div className="mt-5 space-y-3">
              <div className="flex items-start gap-3">
                <span className="text-green-400">✓</span>
                <p className="text-sm text-gray-300">
                  Live mode must be explicitly enabled by the user.
                </p>
              </div>
              <div className="flex items-start gap-3">
                <span className="text-green-400">✓</span>
                <p className="text-sm text-gray-300">
                  Live mode must remain disabled after a backend or application restart.
                </p>
              </div>
              <div className="flex items-start gap-3">
                <span className="text-green-400">✓</span>
                <p className="text-sm text-gray-300">
                  Risk limits and account type must be verified before execution.
                </p>
              </div>
            </div>

            <div className="mt-5 border-t border-red-500/10 pt-5">
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={confirmLive}
                  onChange={(e) => setConfirmLive(e.target.checked)}
                  className="mt-1 h-4 w-4 accent-red-500"
                />
                <span className="text-xs leading-5 text-gray-400">
                  I understand that enabling live trading can result in financial
                  losses and must require explicit confirmation.
                </span>
              </label>

              <button
                disabled
                className="mt-4 cursor-not-allowed rounded-lg bg-red-600/30 px-5 py-3 text-sm font-medium text-white/50"
                title="Live trading activation is not implemented"
              >
                Live Trading Activation — Not Available
              </button>
              <p className="mt-2 text-xs text-gray-600">
                This control is intentionally disabled during development.
              </p>
            </div>
          </section>

          {/* NOTIFICATIONS */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6">
            <h2 className="font-semibold">Notifications</h2>
            <p className="mt-1 text-sm text-gray-400">
              Choose which trading events should generate notifications.
            </p>

            <div className="mt-5 space-y-4">
              {notificationOptions.map((item) => (
                <div
                  key={item.key}
                  className="flex items-center justify-between gap-4 border-b border-white/[0.05] pb-4 last:border-0 last:pb-0"
                >
                  <div>
                    <p className="text-sm font-medium">{item.title}</p>
                    <p className="mt-1 text-xs leading-5 text-gray-500">
                      {item.description}
                    </p>
                  </div>

                  <button
                    role="switch"
                    aria-checked={notifications[item.key]}
                    onClick={() => toggleNotification(item.key)}
                    className={`relative h-6 w-11 shrink-0 rounded-full transition ${
                      notifications[item.key] ? "bg-blue-500" : "bg-gray-700"
                    }`}
                  >
                    <span
                      className={`absolute top-1 h-4 w-4 rounded-full bg-white transition ${
                        notifications[item.key] ? "left-6" : "left-1"
                      }`}
                    />
                  </button>
                </div>
              ))}
            </div>

            <p className="mt-4 text-xs text-gray-500">
              Notification preferences are currently stored in page state only.
            </p>
          </section>

          {/* SYSTEM PREFERENCES */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6">
            <h2 className="font-semibold">System Preferences</h2>
            <p className="mt-1 text-sm text-gray-400">
              Configure how the dashboard displays and refreshes information.
            </p>

            <div className="mt-5 grid gap-5 md:grid-cols-2">
              <div>
                <label className="mb-2 block text-sm font-medium">
                  Dashboard refresh interval
                </label>
                <select
                  value={refreshInterval}
                  onChange={(e) => setRefreshInterval(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500"
                >
                  <option value="2">2 seconds</option>
                  <option value="5">5 seconds</option>
                  <option value="10">10 seconds</option>
                  <option value="15">15 seconds</option>
                  <option value="30">30 seconds</option>
                </select>
                <p className="mt-2 text-xs text-gray-500">
                  Controls the preferred dashboard data refresh interval.
                </p>
              </div>

              <div>
                <label className="mb-2 block text-sm font-medium">
                  Timezone
                </label>
                <select
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500"
                >
                  <option value="Africa/Lagos">Africa/Lagos (WAT)</option>
                  <option value="Europe/London">Europe/London</option>
                  <option value="UTC">UTC</option>
                  <option value="America/New_York">America/New York</option>
                </select>
                <p className="mt-2 text-xs text-gray-500">
                  Used for displaying trading activity and history.
                </p>
              </div>
            </div>

            <div className="mt-6 border-t border-white/[0.07] pt-5">
              <button
                disabled
                className="cursor-not-allowed rounded-lg bg-blue-600/40 px-5 py-3 text-sm font-medium text-white/60"
              >
                Save Preferences
              </button>
            </div>
          </section>

          <p className="text-xs leading-5 text-gray-600">
            Settings on this page are interface previews. Account switching,
            persistent preferences, notifications and live trading controls
            will be implemented through the backend.
          </p>
        </div>
      </main>
    </div>
  );
}
