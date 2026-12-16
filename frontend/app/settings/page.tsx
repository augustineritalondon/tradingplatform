"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Sidebar from "../components/Sidebar";
import {
  DEFAULT_PLATFORM_PREFERENCES,
  formatTimestampInTimezone,
  NotificationPreferences,
  PlatformPreferences,
  usePlatformPreferences,
} from "../components/PlatformPreferencesProvider";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

interface ConnectionStatusResponse {
  success: boolean;
  freshness_threshold_seconds: number;
  backend: {
    healthy: boolean;
    service: string;
  };
  mt5_terminal: {
    connected: boolean;
    status: "connected" | "stale" | "disconnected";
    symbol: string | null;
    tick_fresh: boolean;
    account_fresh: boolean;
    last_tick_at: string | null;
    last_heartbeat: string | null;
    tick_age_seconds: number | null;
    account_age_seconds: number | null;
  };
  trading_account: {
    available: boolean;
    status: "connected" | "stale" | "unavailable";
    symbol: string | null;
    account_mode_code: number | null;
    account_mode: "DEMO" | "CONTEST" | "REAL" | "UNAVAILABLE";
    server: string | null;
    company: string | null;
    currency: string | null;
    last_snapshot_at: string | null;
    snapshot_age_seconds: number | null;
    fresh: boolean;
  };
}

export default function SettingsPage() {
  const { refreshIntervalMs, setPreferencesFromSave } = usePlatformPreferences();

  // Preferences state
  const [savedPrefs, setSavedPrefs] = useState<PlatformPreferences | null>(null);
  const [notifications, setNotifications] = useState<NotificationPreferences>(
    DEFAULT_PLATFORM_PREFERENCES.notifications
  );
  const [refreshInterval, setRefreshInterval] = useState<string>(
    String(DEFAULT_PLATFORM_PREFERENCES.refresh_interval_seconds)
  );
  const [timezone, setTimezone] = useState<string>(DEFAULT_PLATFORM_PREFERENCES.timezone);
  const [prefsUpdatedAt, setPrefsUpdatedAt] = useState<string | null>(null);

  const [isLoadingPrefs, setIsLoadingPrefs] = useState<boolean>(true);
  const [isSavingPrefs, setIsSavingPrefs] = useState<boolean>(false);
  const [prefsError, setPrefsError] = useState<string | null>(null);
  const [prefsSuccess, setPrefsSuccess] = useState<string | null>(null);

  // Connection & account status state
  const [statusData, setStatusData] = useState<ConnectionStatusResponse | null>(null);
  const [isLoadingStatus, setIsLoadingStatus] = useState<boolean>(true);
  const [statusError, setStatusError] = useState<string | null>(null);

  // Live trading safety confirmation (UI-only, activation remains disabled)
  const [confirmLive, setConfirmLive] = useState(false);

  const isMountedRef = useRef<boolean>(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const applyPreferences = useCallback(
    (prefs: PlatformPreferences, updatedAt: string | null) => {
      setSavedPrefs(prefs);
      setNotifications(prefs.notifications);
      setRefreshInterval(String(prefs.refresh_interval_seconds));
      setTimezone(prefs.timezone);
      setPrefsUpdatedAt(updatedAt);
      setPreferencesFromSave(prefs);
    },
    [setPreferencesFromSave]
  );

  // Load saved preferences from backend
  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/settings/preferences`, {
          signal: controller.signal,
        });
        const json = await res.json();
        if (!isMountedRef.current || controller.signal.aborted) return;
        if (!res.ok || !json?.success || !json?.preferences) {
          setPrefsError(json?.detail || json?.message || "Failed to load saved preferences.");
          return;
        }
        applyPreferences(json.preferences as PlatformPreferences, json.updated_at ?? null);
        setPrefsError(null);
      } catch (err) {
        if (controller.signal.aborted || !isMountedRef.current) return;
        setPrefsError(
          err instanceof Error ? err.message : "Failed to connect to settings preferences API."
        );
      } finally {
        if (isMountedRef.current && !controller.signal.aborted) {
          setIsLoadingPrefs(false);
        }
      }
    }, 0);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [applyPreferences]);

  // Sequential polling of /settings/status
  useEffect(() => {
    const controller = new AbortController();
    let timeoutId: ReturnType<typeof setTimeout> | null = null;

    const pollStatus = async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/settings/status`, {
          signal: controller.signal,
        });
        const json = await res.json();
        if (!isMountedRef.current || controller.signal.aborted) return;
        if (!res.ok || !json?.success) {
          setStatusError(json?.detail || json?.message || "Failed to retrieve connection status.");
          setStatusData(null);
        } else {
          setStatusData(json as ConnectionStatusResponse);
          setStatusError(null);
        }
      } catch (err) {
        if (controller.signal.aborted || !isMountedRef.current) return;
        setStatusError(
          err instanceof Error ? err.message : "Trading engine unreachable."
        );
        setStatusData(null);
      } finally {
        if (isMountedRef.current && !controller.signal.aborted) {
          setIsLoadingStatus(false);
          timeoutId = setTimeout(pollStatus, refreshIntervalMs);
        }
      }
    };

    pollStatus();

    return () => {
      controller.abort();
      if (timeoutId) clearTimeout(timeoutId);
    };
  }, [refreshIntervalMs]);

  function toggleNotification(key: keyof NotificationPreferences) {
    setPrefsSuccess(null);
    setNotifications((current) => ({
      ...current,
      [key]: !current[key],
    }));
  }

  const hasUnsavedChanges = useMemo(() => {
    if (!savedPrefs) return false;
    return (
      notifications.trade_opened !== savedPrefs.notifications.trade_opened ||
      notifications.trade_closed !== savedPrefs.notifications.trade_closed ||
      notifications.risk_alerts !== savedPrefs.notifications.risk_alerts ||
      notifications.connection_alerts !== savedPrefs.notifications.connection_alerts ||
      notifications.strategy_alerts !== savedPrefs.notifications.strategy_alerts ||
      Number(refreshInterval) !== savedPrefs.refresh_interval_seconds ||
      timezone !== savedPrefs.timezone
    );
  }, [savedPrefs, notifications, refreshInterval, timezone]);

  async function handleSavePreferences() {
    if (isSavingPrefs || isLoadingPrefs || !hasUnsavedChanges) return;
    setIsSavingPrefs(true);
    setPrefsError(null);
    setPrefsSuccess(null);

    try {
      const res = await fetch(`${API_BASE_URL}/settings/preferences`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          notifications,
          refresh_interval_seconds: Number(refreshInterval),
          timezone,
        }),
      });
      const json = await res.json();
      if (!isMountedRef.current) return;
      if (!res.ok || !json?.success || !json?.preferences) {
        setPrefsError(json?.detail || json?.message || "Failed to save preferences.");
        return;
      }
      applyPreferences(json.preferences as PlatformPreferences, json.updated_at ?? null);
      setPrefsSuccess("Preferences saved to backend.");
    } catch (err) {
      if (!isMountedRef.current) return;
      setPrefsError(
        err instanceof Error ? err.message : "Network error while saving preferences."
      );
    } finally {
      if (isMountedRef.current) {
        setIsSavingPrefs(false);
      }
    }
  }

  async function handleRestoreDefaults() {
    if (isSavingPrefs || isLoadingPrefs) return;
    setIsSavingPrefs(true);
    setPrefsError(null);
    setPrefsSuccess(null);

    try {
      const res = await fetch(`${API_BASE_URL}/settings/preferences/reset`, {
        method: "POST",
      });
      const json = await res.json();
      if (!isMountedRef.current) return;
      if (!res.ok || !json?.success || !json?.preferences) {
        setPrefsError(json?.detail || json?.message || "Failed to restore default preferences.");
        return;
      }
      applyPreferences(json.preferences as PlatformPreferences, json.updated_at ?? null);
      setPrefsSuccess("Default preferences restored.");
    } catch (err) {
      if (!isMountedRef.current) return;
      setPrefsError(
        err instanceof Error ? err.message : "Network error while restoring defaults."
      );
    } finally {
      if (isMountedRef.current) {
        setIsSavingPrefs(false);
      }
    }
  }

  const notificationOptions = [
    {
      key: "trade_opened" as const,
      title: "Trade opened",
      description: "Get notified whenever the system opens a position.",
    },
    {
      key: "trade_closed" as const,
      title: "Trade closed",
      description: "Get notified when an open position is closed.",
    },
    {
      key: "risk_alerts" as const,
      title: "Risk alerts",
      description: "Receive alerts when account risk limits are approached or reached.",
    },
    {
      key: "connection_alerts" as const,
      title: "Connection alerts",
      description: "Get notified when MT5 or the backend disconnects.",
    },
    {
      key: "strategy_alerts" as const,
      title: "Strategy alerts",
      description: "Receive notifications about strategy signals and analysis.",
    },
  ];

  const mt5TerminalStatusLabel = isLoadingStatus
    ? "Checking..."
    : statusError || !statusData
    ? "Unavailable"
    : statusData.mt5_terminal.connected
    ? "Connected (Fresh)"
    : statusData.mt5_terminal.status === "stale"
    ? "Stale (Data > 15s)"
    : "Disconnected";

  const engineStatusLabel = isLoadingStatus
    ? "Checking..."
    : statusError || !statusData
    ? "Unreachable"
    : statusData.backend.healthy
    ? "Healthy"
    : "Unhealthy";

  const statusBadge = isLoadingStatus
    ? { label: "Checking connection...", classes: "bg-gray-500/10 text-gray-300" }
    : statusError || !statusData
    ? { label: "Backend unreachable", classes: "bg-red-500/10 text-red-400" }
    : statusData.mt5_terminal.connected
    ? { label: "MT5 Connected", classes: "bg-emerald-500/10 text-emerald-400" }
    : statusData.mt5_terminal.status === "stale"
    ? { label: "MT5 Data Stale", classes: "bg-amber-500/10 text-amber-400" }
    : { label: "MT5 Disconnected", classes: "bg-amber-500/10 text-amber-400" };

  const activeAccount = statusData?.trading_account;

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
              <span className={`rounded-full px-3 py-1.5 text-xs ${statusBadge.classes}`}>
                {statusBadge.label}
              </span>
            </div>

            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              {[
                { label: "MT5 terminal", value: mt5TerminalStatusLabel },
                { label: "Trading engine", value: engineStatusLabel },
                {
                  label: "Account server",
                  value: activeAccount?.server || "Unavailable",
                },
                {
                  label: "Last heartbeat",
                  value: statusData?.mt5_terminal.last_heartbeat
                    ? `${formatTimestampInTimezone(
                        statusData.mt5_terminal.last_heartbeat,
                        timezone
                      )} (${statusData.mt5_terminal.connected ? "Fresh" : "Stale"})`
                    : "—",
                },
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

            {statusError ? (
              <p className="mt-4 text-xs leading-5 text-red-400">{statusError}</p>
            ) : (
              <p className="mt-4 text-xs leading-5 text-gray-500">
                MT5 terminal connectivity requires both a market tick and an account snapshot
                received within {statusData?.freshness_threshold_seconds ?? 15} seconds.
              </p>
            )}
          </section>

          {/* ACCOUNT */}
          <section className="rounded-xl border border-white/[0.07] bg-[#101827] p-5 lg:p-6">
            <h2 className="font-semibold">Trading Account</h2>
            <p className="mt-1 text-sm text-gray-400">
              Actual connected MetaTrader 5 account details reported by the backend.
            </p>

            <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {[
                {
                  label: "Account environment",
                  value: activeAccount?.available ? activeAccount.account_mode : "UNAVAILABLE",
                },
                {
                  label: "Server",
                  value: activeAccount?.server || "Unavailable",
                },
                {
                  label: "Company",
                  value: activeAccount?.company || "Unavailable",
                },
                {
                  label: "Currency",
                  value: activeAccount?.currency || "Unavailable",
                },
                {
                  label: "Account connection status",
                  value: !activeAccount?.available
                    ? "Unavailable"
                    : activeAccount.fresh
                    ? "Connected (Fresh)"
                    : "Stale",
                },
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

            <div className="mt-5 rounded-lg border border-amber-500/20 bg-amber-500/[0.04] p-4">
              <p className="text-sm font-medium text-amber-400">
                Read-only account display
              </p>
              <p className="mt-1 text-xs leading-5 text-gray-500">
                Account switching cannot be triggered from the dashboard. To switch between Demo,
                Contest, or Real accounts, log into the target account directly in MetaTrader 5.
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
                    type="button"
                    role="switch"
                    aria-checked={notifications[item.key]}
                    disabled={isLoadingPrefs || isSavingPrefs}
                    onClick={() => toggleNotification(item.key)}
                    className={`relative h-6 w-11 shrink-0 rounded-full transition disabled:opacity-50 ${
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

            <p className="mt-4 text-xs text-amber-400/90">
              Preferences are persisted in the backend, but notification delivery integration
              (email, push, or messaging) is not yet available.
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
                  disabled={isLoadingPrefs || isSavingPrefs}
                  onChange={(e) => {
                    setPrefsSuccess(null);
                    setRefreshInterval(e.target.value);
                  }}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-50"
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
                  disabled={isLoadingPrefs || isSavingPrefs}
                  onChange={(e) => {
                    setPrefsSuccess(null);
                    setTimezone(e.target.value);
                  }}
                  className="w-full rounded-lg border border-white/10 bg-[#080d18] px-3 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-50"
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

            {prefsError && (
              <div className="mt-4 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-300">
                {prefsError}
              </div>
            )}

            {prefsSuccess && (
              <div className="mt-4 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-300">
                {prefsSuccess}
              </div>
            )}

            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.07] pt-5">
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={isLoadingPrefs || isSavingPrefs || !hasUnsavedChanges}
                  onClick={handleSavePreferences}
                  className="rounded-lg bg-blue-600 px-5 py-3 text-sm font-medium text-white transition hover:bg-blue-500 disabled:cursor-not-allowed disabled:bg-blue-600/40 disabled:text-white/60"
                >
                  {isSavingPrefs ? "Saving..." : "Save Preferences"}
                </button>
                <button
                  type="button"
                  disabled={isLoadingPrefs || isSavingPrefs}
                  onClick={handleRestoreDefaults}
                  className="rounded-lg border border-white/10 bg-[#080d18] px-4 py-3 text-sm font-medium text-gray-300 transition hover:bg-white/5 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Restore Defaults
                </button>
              </div>
              <p className="text-xs text-gray-500">
                {isLoadingPrefs
                  ? "Loading saved preferences..."
                  : prefsUpdatedAt
                  ? `Last saved: ${formatTimestampInTimezone(prefsUpdatedAt, timezone)}`
                  : "Using backend defaults"}
              </p>
            </div>
          </section>

          <p className="text-xs leading-5 text-gray-600">
            Preferences are persisted in the backend. Account switching, notification delivery,
            and live trading activation remain intentionally unavailable.
          </p>
        </div>
      </main>
    </div>
  );
}
