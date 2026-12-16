"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export interface NotificationPreferences {
  trade_opened: boolean;
  trade_closed: boolean;
  risk_alerts: boolean;
  connection_alerts: boolean;
  strategy_alerts: boolean;
}

export interface PlatformPreferences {
  notifications: NotificationPreferences;
  refresh_interval_seconds: number;
  timezone: string;
}

export const DEFAULT_PLATFORM_PREFERENCES: PlatformPreferences = {
  notifications: {
    trade_opened: true,
    trade_closed: true,
    risk_alerts: true,
    connection_alerts: true,
    strategy_alerts: false,
  },
  refresh_interval_seconds: 5,
  timezone: "Africa/Lagos",
};

interface PlatformPreferencesContextValue {
  preferences: PlatformPreferences;
  isLoaded: boolean;
  refreshIntervalMs: number;
  timezone: string;
  formatDateTime: (raw: string | number | null | undefined) => string;
  setPreferencesFromSave: (next: PlatformPreferences) => void;
  reloadPreferences: () => Promise<void>;
}

const PlatformPreferencesContext = createContext<PlatformPreferencesContextValue>({
  preferences: DEFAULT_PLATFORM_PREFERENCES,
  isLoaded: false,
  refreshIntervalMs: 5000,
  timezone: "Africa/Lagos",
  formatDateTime: () => "—",
  setPreferencesFromSave: () => {},
  reloadPreferences: async () => {},
});

function parseTimestampMs(raw: string | number | null | undefined): number | null {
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

export function formatTimestampInTimezone(
  raw: string | number | null | undefined,
  timezone: string
): string {
  const ms = parseTimestampMs(raw);
  if (ms === null) return "—";
  try {
    return new Intl.DateTimeFormat(undefined, {
      timeZone: timezone,
      year: "numeric",
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    }).format(new Date(ms));
  } catch {
    return new Date(ms).toLocaleString();
  }
}

export function PlatformPreferencesProvider({ children }: { children: React.ReactNode }) {
  const [preferences, setPreferences] = useState<PlatformPreferences>(DEFAULT_PLATFORM_PREFERENCES);
  const [isLoaded, setIsLoaded] = useState<boolean>(false);
  const isMountedRef = useRef<boolean>(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const fetchPreferences = useCallback(async (signal?: AbortSignal) => {
    try {
      const res = await fetch(`${API_BASE_URL}/settings/preferences`, { signal });
      if (!res.ok) return;
      const json = await res.json();
      if (!isMountedRef.current || signal?.aborted) return;
      if (json?.success && json?.preferences) {
        setPreferences(json.preferences as PlatformPreferences);
        setIsLoaded(true);
      }
    } catch {
      // Keep existing preferences on transient failure
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetchPreferences(controller.signal);
    }, 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [fetchPreferences]);

  const setPreferencesFromSave = useCallback((next: PlatformPreferences) => {
    setPreferences(next);
    setIsLoaded(true);
  }, []);

  const reloadPreferences = useCallback(async () => {
    await fetchPreferences();
  }, [fetchPreferences]);

  const formatDateTime = useCallback(
    (raw: string | number | null | undefined) =>
      formatTimestampInTimezone(raw, preferences.timezone),
    [preferences.timezone]
  );

  const value = useMemo<PlatformPreferencesContextValue>(
    () => ({
      preferences,
      isLoaded,
      refreshIntervalMs: preferences.refresh_interval_seconds * 1000,
      timezone: preferences.timezone,
      formatDateTime,
      setPreferencesFromSave,
      reloadPreferences,
    }),
    [preferences, isLoaded, formatDateTime, setPreferencesFromSave, reloadPreferences]
  );

  return (
    <PlatformPreferencesContext.Provider value={value}>
      {children}
    </PlatformPreferencesContext.Provider>
  );
}

export function usePlatformPreferences() {
  return useContext(PlatformPreferencesContext);
}
