/**
 * Pure formatting and chart-aggregation helpers for the NetPilot Overview dashboard.
 */

export const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: 'grid' },
  { id: 'devices', label: 'Devices', icon: 'server' },
  { id: 'configuration', label: 'Configuration', icon: 'sliders' },
  { id: 'synchronization', label: 'Synchronization', icon: 'sync' },
  { id: 'health', label: 'Health', icon: 'pulse' },
];

export const AUTO_REFRESH_OPTIONS = [
  { label: 'Off', value: 0 },
  { label: '15 seconds', value: 15 },
  { label: '30 seconds', value: 30 },
  { label: '60 seconds', value: 60 },
];

export const DEFAULT_REFRESH_SECONDS = 30;

export function safeText(value, fallback = '—') {
  if (value === null || value === undefined || String(value).trim() === '') {
    return fallback;
  }
  return String(value);
}

export function formatTimestamp(isoString) {
  if (!isoString) {
    return '—';
  }
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return String(isoString);
  }
  return new Intl.DateTimeFormat(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(parsed);
}

export function formatClockTime(date) {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) {
    return 'Never';
  }
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date);
}

export function getHealthBadgeMeta(status) {
  switch (status) {
    case 'ONLINE':
      return { label: 'Online', tone: 'success' };
    case 'OFFLINE':
      return { label: 'Offline', tone: 'danger' };
    case 'UNKNOWN':
    default:
      return { label: status || 'Unknown', tone: 'neutral' };
  }
}

export function getSyncBadgeMeta(status) {
  switch (status) {
    case 'IN_SYNC':
      return { label: 'In Sync', tone: 'success' };
    case 'OUT_OF_SYNC':
      return { label: 'Out of Sync', tone: 'danger' };
    case 'PENDING':
    default:
      return { label: status === 'PENDING' ? 'Pending' : status || 'Pending', tone: 'warning' };
  }
}

export function buildStatusDistribution(summary) {
  const online = Number(summary?.online_devices ?? 0);
  const offline = Number(summary?.offline_devices ?? 0);
  const unknown = Number(summary?.unknown_devices ?? 0);

  const segments = [
    { key: 'ONLINE', label: 'Online', count: online, color: '#16a34a' },
    { key: 'OFFLINE', label: 'Offline', count: offline, color: '#dc2626' },
  ];

  if (unknown > 0) {
    segments.push({
      key: 'UNKNOWN',
      label: 'Unknown',
      count: unknown,
      color: '#7c3aed',
    });
  }

  return segments;
}

export function buildSyncDistribution(summary) {
  return [
    {
      key: 'IN_SYNC',
      label: 'In Sync',
      count: Number(summary?.in_sync_devices ?? 0),
      color: '#16a34a',
    },
    {
      key: 'PENDING',
      label: 'Pending',
      count: Number(summary?.pending_devices ?? 0),
      color: '#d97706',
    },
    {
      key: 'OUT_OF_SYNC',
      label: 'Out of Sync',
      count: Number(summary?.out_of_sync_devices ?? 0),
      color: '#dc2626',
    },
  ];
}

export function buildVersionDistribution(devices) {
  if (!Array.isArray(devices) || devices.length === 0) {
    return [];
  }

  const countsByVersion = new Map();
  for (const device of devices) {
    const rawVersion =
      device?.config_version ??
      device?.desired_configuration?.config_version ??
      0;
    const version = Number.isFinite(Number(rawVersion)) ? Number(rawVersion) : 0;
    countsByVersion.set(version, (countsByVersion.get(version) ?? 0) + 1);
  }

  return Array.from(countsByVersion.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([version, count]) => ({
      version,
      label: `v${version}`,
      count,
    }));
}

export function normalizeOverviewDevice(listItem, detailItem = null) {
  const desired = detailItem?.desired_configuration ?? null;
  const syncState = detailItem?.sync_state ?? null;

  return {
    id: listItem.id,
    device_id: listItem.device_id,
    device_name: desired?.device_name ?? null,
    management_ip: listItem.management_ip,
    ssid: desired?.ssid ?? null,
    vlan_id: desired?.vlan_id ?? null,
    mac_address: desired?.mac_address ?? null,
    location: desired?.location ?? null,
    device_type: desired?.device_type ?? null,
    health_status: detailItem?.health_status ?? listItem.health_status ?? 'UNKNOWN',
    sync_status: syncState?.sync_status ?? listItem.sync_status ?? 'PENDING',
    config_version: desired?.config_version ?? 0,
    last_seen: syncState?.last_successful_sync ?? listItem.updated_at ?? listItem.created_at ?? null,
    created_at: listItem.created_at,
    updated_at: listItem.updated_at,
  };
}

export const HEALTH_FILTER_OPTIONS = [
  { label: 'All Devices', value: 'ALL' },
  { label: 'Online', value: 'ONLINE' },
  { label: 'Offline', value: 'OFFLINE' },
  { label: 'Unknown', value: 'UNKNOWN' },
];

export const SYNC_FILTER_OPTIONS = [
  { label: 'All Sync States', value: 'ALL' },
  { label: 'In Sync', value: 'IN_SYNC' },
  { label: 'Pending', value: 'PENDING' },
  { label: 'Out of Sync', value: 'OUT_OF_SYNC' },
];

const IPV4_OCTET_REGEX = /^(25[0-5]|2[0-4]\d|1\d\d|[1-9]\d|\d)$/;

export function isValidIpv4(value) {
  if (typeof value !== 'string') {
    return false;
  }
  const trimmed = value.trim();
  if (!trimmed) {
    return false;
  }
  const parts = trimmed.split('.');
  if (parts.length !== 4) {
    return false;
  }
  return parts.every((part) => IPV4_OCTET_REGEX.test(part));
}

export function filterDevices(
  devices,
  { searchQuery = '', healthFilter = 'ALL', syncFilter = 'ALL' } = {}
) {
  if (!Array.isArray(devices) || devices.length === 0) {
    return [];
  }

  const normalizedQuery = String(searchQuery ?? '').trim().toLowerCase();

  return devices.filter((device) => {
    if (healthFilter && healthFilter !== 'ALL' && device.health_status !== healthFilter) {
      return false;
    }

    if (syncFilter && syncFilter !== 'ALL' && device.sync_status !== syncFilter) {
      return false;
    }

    if (!normalizedQuery) {
      return true;
    }

    const searchableFields = [
      device.device_name,
      device.device_id,
      device.management_ip,
      device.ssid,
    ];

    return searchableFields.some(
      (field) => field && String(field).toLowerCase().includes(normalizedQuery)
    );
  });
}

export function formatDeviceApiError(err, fallbackMessage = 'Operation failed.') {
  if (!err) {
    return fallbackMessage;
  }
  const message = err.message || fallbackMessage;
  if (err.status === 409) {
    return message;
  }
  if (err.status === 502) {
    return `Unable to communicate with device via gRPC: ${message}`;
  }
  if (err.status === 422) {
    return `Validation error: ${message}`;
  }
  return message;
}
