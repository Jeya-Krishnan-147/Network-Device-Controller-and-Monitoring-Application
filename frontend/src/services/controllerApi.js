/**
 * REST API client for communicating exclusively with the NetPilot FastAPI controller.
 */

import { normalizeOverviewDevice } from '../utils/dashboardUtils.js';

const DEFAULT_API_BASE_URL = 'http://localhost:8000';

export function getApiBaseUrl() {
  const envUrl =
    typeof import.meta !== 'undefined' && import.meta.env
      ? import.meta.env.VITE_API_BASE_URL
      : undefined;
  const raw = (envUrl || DEFAULT_API_BASE_URL).trim();
  return raw.replace(/\/+$/, '');
}

async function requestJson(path, { signal } = {}) {
  const url = `${getApiBaseUrl()}${path}`;
  const response = await fetch(url, {
    method: 'GET',
    headers: { Accept: 'application/json' },
    signal,
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const errBody = await response.json();
      if (errBody?.detail) {
        detail = typeof errBody.detail === 'string' ? errBody.detail : JSON.stringify(errBody.detail);
      }
    } catch {
      // Ignore non-JSON error bodies
    }
    const err = new Error(detail);
    err.status = response.status;
    throw err;
  }

  return response.json();
}

export async function fetchControllerHealth({ signal } = {}) {
  try {
    const data = await requestJson('/healthz', { signal });
    return data?.status === 'ok';
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw err;
    }
    return false;
  }
}

export async function fetchSummary({ signal } = {}) {
  return requestJson('/api/summary', { signal });
}

export async function fetchDevices({ signal } = {}) {
  return requestJson('/api/devices', { signal });
}

export async function fetchDeviceDetail(deviceRecordId, { signal } = {}) {
  return requestJson(`/api/devices/${deviceRecordId}`, { signal });
}

export async function fetchOverviewSnapshot({ signal } = {}) {
  const [controllerOnline, summary, deviceList] = await Promise.all([
    fetchControllerHealth({ signal }),
    fetchSummary({ signal }),
    fetchDevices({ signal }),
  ]);

  const items = Array.isArray(deviceList) ? deviceList : [];
  const detailResults = await Promise.allSettled(
    items.map((item) => fetchDeviceDetail(item.id, { signal }))
  );

  const devices = items.map((item, idx) => {
    const result = detailResults[idx];
    const detail = result?.status === 'fulfilled' ? result.value : null;
    return normalizeOverviewDevice(item, detail);
  });

  return {
    controllerOnline,
    summary,
    devices,
  };
}
