import { getHealthBadgeMeta } from './dashboardUtils.js';

/**
 * Normalize and sort device status transition records newest-first.
 * Preserves backend order when timestamps match or cannot be parsed.
 */
export function normalizeDeviceHistory(payload) {
  const entries = Array.isArray(payload?.history) ? payload.history : [];

  return entries
    .map((entry, index) => {
      const parsedTime = entry?.timestamp ? Date.parse(entry.timestamp) : Number.NaN;
      return {
        entry,
        index,
        timestampMs: Number.isNaN(parsedTime) ? null : parsedTime,
      };
    })
    .sort((a, b) => {
      if (a.timestampMs !== null && b.timestampMs !== null && b.timestampMs !== a.timestampMs) {
        return b.timestampMs - a.timestampMs;
      }
      if (a.timestampMs !== null && b.timestampMs === null) {
        return -1;
      }
      if (a.timestampMs === null && b.timestampMs !== null) {
        return 1;
      }
      return a.index - b.index;
    })
    .map(({ entry }) => ({
      previous_status: entry?.previous_status ?? 'UNKNOWN',
      new_status: entry?.new_status ?? 'UNKNOWN',
      timestamp: entry?.timestamp ?? null,
      reason: entry?.reason ?? null,
    }));
}

/**
 * Map health status codes to consistent StatusBadge props for status history.
 */
export function getHistoryBadgeMeta(status) {
  const meta = getHealthBadgeMeta(status);
  if (meta.label === 'UNKNOWN') {
    return { label: 'Unknown', tone: 'neutral' };
  }
  return meta;
}
