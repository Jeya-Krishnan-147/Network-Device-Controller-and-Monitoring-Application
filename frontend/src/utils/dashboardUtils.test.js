import assert from 'node:assert/strict';
import test from 'node:test';
import {
  AUTO_REFRESH_OPTIONS,
  DEFAULT_REFRESH_SECONDS,
  buildStatusDistribution,
  buildSyncDistribution,
  buildVersionDistribution,
  filterDevices,
  formatDeviceApiError,
  formatTimestamp,
  getHealthBadgeMeta,
  getSyncBadgeMeta,
  isValidIpv4,
  normalizeOverviewDevice,
  safeText,
} from './dashboardUtils.js';

test('auto-refresh options include Off, 15s, 30s default, and 60s', () => {
  assert.equal(DEFAULT_REFRESH_SECONDS, 30);
  assert.deepEqual(
    AUTO_REFRESH_OPTIONS.map((item) => item.value),
    [0, 15, 30, 60]
  );
});

test('safeText and formatTimestamp handle null/empty and ISO timestamps', () => {
  assert.equal(safeText(null), '—');
  assert.equal(safeText('   '), '—');
  assert.equal(safeText('Office-AP'), 'Office-AP');
  assert.equal(formatTimestamp(null), '—');
  assert.notEqual(formatTimestamp('2026-12-17T10:15:30Z'), '—');
});

test('badge helpers map backend statuses without inventing unsupported states', () => {
  assert.deepEqual(getHealthBadgeMeta('ONLINE'), { label: 'Online', tone: 'success' });
  assert.deepEqual(getHealthBadgeMeta('OFFLINE'), { label: 'Offline', tone: 'danger' });
  assert.deepEqual(getHealthBadgeMeta('UNKNOWN'), { label: 'UNKNOWN', tone: 'neutral' });

  assert.deepEqual(getSyncBadgeMeta('IN_SYNC'), { label: 'In Sync', tone: 'success' });
  assert.deepEqual(getSyncBadgeMeta('OUT_OF_SYNC'), { label: 'Out of Sync', tone: 'danger' });
  assert.deepEqual(getSyncBadgeMeta('PENDING'), { label: 'Pending', tone: 'warning' });
});

test('buildStatusDistribution includes unknown only when unknown_devices > 0', () => {
  const withoutUnknown = buildStatusDistribution({
    online_devices: 3,
    offline_devices: 1,
    unknown_devices: 0,
  });
  assert.equal(withoutUnknown.length, 2);
  assert.deepEqual(
    withoutUnknown.map((s) => [s.key, s.count]),
    [
      ['ONLINE', 3],
      ['OFFLINE', 1],
    ]
  );

  const withUnknown = buildStatusDistribution({
    online_devices: 2,
    offline_devices: 1,
    unknown_devices: 2,
  });
  assert.equal(withUnknown.length, 3);
  assert.deepEqual(withUnknown[2], {
    key: 'UNKNOWN',
    label: 'Unknown',
    count: 2,
    color: '#7c3aed',
  });
});

test('buildSyncDistribution returns In Sync, Pending, and Out of Sync counts', () => {
  const segments = buildSyncDistribution({
    in_sync_devices: 4,
    pending_devices: 1,
    out_of_sync_devices: 2,
  });
  assert.deepEqual(
    segments.map((s) => [s.key, s.count]),
    [
      ['IN_SYNC', 4],
      ['PENDING', 1],
      ['OUT_OF_SYNC', 2],
    ]
  );
});

test('buildVersionDistribution groups and sorts config versions ascending', () => {
  const buckets = buildVersionDistribution([
    { config_version: 2 },
    { config_version: 0 },
    { config_version: 2 },
    { desired_configuration: { config_version: 1 } },
  ]);
  assert.deepEqual(buckets, [
    { version: 0, label: 'v0', count: 1 },
    { version: 1, label: 'v1', count: 1 },
    { version: 2, label: 'v2', count: 2 },
  ]);
  assert.deepEqual(buildVersionDistribution([]), []);
});

test('normalizeOverviewDevice merges list and detail fields cleanly', () => {
  const normalized = normalizeOverviewDevice(
    {
      id: 1,
      device_id: 'AP-01',
      management_ip: '172.20.0.11',
      health_status: 'ONLINE',
      sync_status: 'IN_SYNC',
      created_at: '2026-12-17T09:00:00Z',
      updated_at: '2026-12-17T09:05:00Z',
    },
    {
      desired_configuration: {
        device_name: 'Lobby-AP',
        ssid: 'CorpWiFi',
        vlan_id: 20,
        config_version: 3,
      },
      sync_state: {
        last_successful_sync: '2026-12-17T09:10:00Z',
      },
    }
  );

  assert.equal(normalized.device_name, 'Lobby-AP');
  assert.equal(normalized.ssid, 'CorpWiFi');
  assert.equal(normalized.vlan_id, 20);
  assert.equal(normalized.config_version, 3);
  assert.equal(normalized.last_seen, '2026-12-17T09:10:00Z');
});

test('isValidIpv4 validates strict dotted-quad IPv4 addresses', () => {
  assert.equal(isValidIpv4('172.20.0.11'), true);
  assert.equal(isValidIpv4(' 192.168.1.1 '), true);
  assert.equal(isValidIpv4('255.255.255.0'), true);
  assert.equal(isValidIpv4(''), false);
  assert.equal(isValidIpv4('172.20.0'), false);
  assert.equal(isValidIpv4('172.20.0.256'), false);
  assert.equal(isValidIpv4('172.20.0.01'), false);
  assert.equal(isValidIpv4('ap-01.local'), false);
});

test('filterDevices searches by name, id, IP, SSID and filters by health and sync status', () => {
  const sampleDevices = [
    {
      id: 1,
      device_id: 'AP-01',
      device_name: 'Lobby-AP',
      management_ip: '172.20.0.11',
      ssid: 'Office_WiFi',
      health_status: 'ONLINE',
      sync_status: 'IN_SYNC',
    },
    {
      id: 2,
      device_id: 'AP-02',
      device_name: null,
      management_ip: '172.20.0.12',
      ssid: 'Guest_WiFi',
      health_status: 'OFFLINE',
      sync_status: 'OUT_OF_SYNC',
    },
    {
      id: 3,
      device_id: 'AP-03',
      device_name: 'Lab-AP',
      management_ip: '172.20.0.13',
      ssid: null,
      health_status: 'UNKNOWN',
      sync_status: 'PENDING',
    },
  ];

  assert.equal(filterDevices(sampleDevices, {}).length, 3);
  assert.deepEqual(
    filterDevices(sampleDevices, { searchQuery: 'lobby' }).map((d) => d.id),
    [1]
  );
  assert.deepEqual(
    filterDevices(sampleDevices, { searchQuery: 'ap-03' }).map((d) => d.id),
    [3]
  );
  assert.deepEqual(
    filterDevices(sampleDevices, { searchQuery: '172.20.0.12' }).map((d) => d.id),
    [2]
  );
  assert.deepEqual(
    filterDevices(sampleDevices, { searchQuery: 'guest_wifi' }).map((d) => d.id),
    [2]
  );
  assert.deepEqual(
    filterDevices(sampleDevices, { healthFilter: 'OFFLINE' }).map((d) => d.id),
    [2]
  );
  assert.deepEqual(
    filterDevices(sampleDevices, { healthFilter: 'UNKNOWN', syncFilter: 'PENDING' }).map((d) => d.id),
    [3]
  );
});

test('formatDeviceApiError formats gRPC, validation, and duplicate errors clearly', () => {
  assert.match(
    formatDeviceApiError({ status: 502, message: 'Connection refused' }),
    /gRPC: Connection refused/
  );
  assert.match(
    formatDeviceApiError({ status: 422, message: 'Invalid IPv4' }),
    /Validation error: Invalid IPv4/
  );
  assert.equal(
    formatDeviceApiError({ status: 409, message: 'Already registered' }),
    'Already registered'
  );
});
