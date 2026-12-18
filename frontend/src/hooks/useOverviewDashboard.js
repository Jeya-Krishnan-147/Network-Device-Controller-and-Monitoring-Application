import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchOverviewSnapshot } from '../services/controllerApi.js';
import { DEFAULT_REFRESH_SECONDS } from '../utils/dashboardUtils.js';

const INITIAL_SUMMARY = {
  total_devices: 0,
  online_devices: 0,
  offline_devices: 0,
  unknown_devices: 0,
  in_sync_devices: 0,
  out_of_sync_devices: 0,
  pending_devices: 0,
};

export function useOverviewDashboard() {
  const [summary, setSummary] = useState(INITIAL_SUMMARY);
  const [devices, setDevices] = useState([]);
  const [controllerOnline, setControllerOnline] = useState(null);
  const [loading, setLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [refreshIntervalSeconds, setRefreshIntervalSeconds] = useState(
    DEFAULT_REFRESH_SECONDS
  );

  const inFlightRef = useRef(false);
  const requestIdRef = useRef(0);
  const abortControllerRef = useRef(null);
  const hasLoadedOnceRef = useRef(false);

  const loadSnapshot = useCallback(async ({ force = false } = {}) => {
    if (inFlightRef.current && !force) {
      return;
    }

    if (force && abortControllerRef.current) {
      abortControllerRef.current.abort();
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;
    const requestId = ++requestIdRef.current;
    inFlightRef.current = true;

    if (hasLoadedOnceRef.current) {
      setIsRefreshing(true);
    }

    try {
      const snapshot = await fetchOverviewSnapshot({ signal: controller.signal });
      if (requestId !== requestIdRef.current || controller.signal.aborted) {
        return;
      }

      setSummary(snapshot.summary ?? INITIAL_SUMMARY);
      setDevices(snapshot.devices ?? []);
      setControllerOnline(Boolean(snapshot.controllerOnline));
      setError(null);
      setLastUpdated(new Date());
      hasLoadedOnceRef.current = true;
    } catch (err) {
      if (err?.name === 'AbortError' || requestId !== requestIdRef.current) {
        return;
      }
      setControllerOnline(false);
      setError(err?.message || 'Unable to reach NetPilot controller API.');
    } finally {
      if (requestId === requestIdRef.current) {
        inFlightRef.current = false;
        setLoading(false);
        setIsRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.resolve().then(() => {
      if (!cancelled) {
        loadSnapshot({ force: true });
      }
    });
    return () => {
      cancelled = true;
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, [loadSnapshot]);

  useEffect(() => {
    if (!refreshIntervalSeconds || refreshIntervalSeconds <= 0) {
      return undefined;
    }

    const timerId = window.setInterval(() => {
      loadSnapshot({ force: false });
    }, refreshIntervalSeconds * 1000);

    return () => {
      window.clearInterval(timerId);
    };
  }, [refreshIntervalSeconds, loadSnapshot]);

  const refreshNow = useCallback(() => {
    return loadSnapshot({ force: true });
  }, [loadSnapshot]);

  return {
    summary,
    devices,
    controllerOnline,
    loading,
    isRefreshing,
    error,
    lastUpdated,
    refreshIntervalSeconds,
    setRefreshIntervalSeconds,
    refreshNow,
  };
}
