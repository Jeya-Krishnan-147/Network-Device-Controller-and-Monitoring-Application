/**
 * REST API client for communicating exclusively with the NetPilot FastAPI controller.
 */

import { normalizeOverviewDevice } from '../utils/dashboardUtils.js';

const DEFAULT_DEV_API_BASE_URL = 'http://localhost:8000';

export function resolveApiBaseUrl(env) {
  const rawEnvUrl = env?.VITE_API_BASE_URL;
  if (typeof rawEnvUrl === 'string') {
    const trimmed = rawEnvUrl.trim();
    if (trimmed === '' || trimmed === '/') {
      return '';
    }
    return trimmed.replace(/\/+$/, '');
  }

  if (env?.PROD) {
    return '';
  }

  return DEFAULT_DEV_API_BASE_URL;
}

export function getApiBaseUrl() {
  if (typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.PROD) {
    const envUrl = import.meta.env.VITE_API_BASE_URL;
    if (typeof envUrl === 'string') {
      const trimmed = envUrl.trim();
      if (trimmed === '' || trimmed === '/') {
        return '';
      }
      return trimmed.replace(/\/+$/, '');
    }
    return '';
  }
  const env = typeof import.meta !== 'undefined' ? import.meta.env : undefined;
  return resolveApiBaseUrl(env);
}

function extractErrorDetail(errBody, status) {
  const detail = errBody?.detail;
  if (typeof detail === 'string' && detail.trim()) {
    return detail.trim();
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const messages = detail
      .map((item) => {
        if (typeof item === 'string') {
          return item;
        }
        if (item && typeof item.msg === 'string') {
          return item.msg;
        }
        return JSON.stringify(item);
      })
      .filter(Boolean);
    if (messages.length > 0) {
      return messages.join(' ');
    }
  }
  if (detail !== undefined && detail !== null) {
    return JSON.stringify(detail);
  }
  return `Request failed (${status})`;
}

async function requestJson(path, { method = 'GET', body, signal } = {}) {
  const url = `${getApiBaseUrl()}${path}`;
  const normalizedMethod = String(method).toUpperCase();
  const headers = { Accept: 'application/json' };
  const fetchOptions = {
    method: normalizedMethod,
    headers,
    signal,
  };

  if (normalizedMethod === 'GET') {
    fetchOptions.cache = 'no-store';
  }

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    fetchOptions.body = JSON.stringify(body);
  }

  const response = await fetch(url, fetchOptions);

  if (!response.ok) {
    let errBody = null;
    let detail = `Request failed (${response.status})`;
    try {
      errBody = await response.json();
      detail = extractErrorDetail(errBody, response.status);
    } catch {
      // Ignore non-JSON error bodies
    }
    const err = new Error(detail);
    err.status = response.status;
    err.data = errBody;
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

export async function fetchDeviceHistory(deviceRecordId, { signal } = {}) {
  return requestJson(`/api/devices/${deviceRecordId}/history`, { signal });
}

export async function registerDevice(managementIp, { signal } = {}) {
  return requestJson('/api/devices', {
    method: 'POST',
    body: { management_ip: String(managementIp ?? '').trim() },
    signal,
  });
}

export async function deleteDevice(deviceRecordId, { signal } = {}) {
  return requestJson(`/api/devices/${deviceRecordId}`, {
    method: 'DELETE',
    signal,
  });
}

export async function fetchDeviceConfiguration(deviceRecordId, { signal } = {}) {
  return requestJson(`/api/devices/${deviceRecordId}/config`, { signal });
}

export async function updateDeviceConfiguration(deviceRecordId, payload, { signal } = {}) {
  return requestJson(`/api/devices/${deviceRecordId}/config`, {
    method: 'PUT',
    body: payload,
    signal,
  });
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
