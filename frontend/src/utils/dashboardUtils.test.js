import assert from 'node:assert/strict';
import test from 'node:test';
import {
  AUTO_REFRESH_OPTIONS,
  DEFAULT_REFRESH_SECONDS,
  buildConfigurationUpdatePayload,
  buildHealthStateDistribution,
  buildLastSyncRecencyRows,
  buildStatusDistribution,
  buildSyncDistribution,
  buildVersionDistribution,
  filterConfigurationDevices,
  filterDevices,
  filterHealthDevices,
  filterSyncDevices,
  formatDeviceApiError,
  formatRelativeSyncTime,
  formatTimestamp,
  getHealthBadgeMeta,
  getSyncBadgeMeta,
  interpretConfigurationSaveError,
  interpretConfigurationSaveResult,
  isValidIpv4,
  isValidMacAddress,
  normalizeOverviewDevice,
  safeText,
  validateConfigurationForm,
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

test('isValidMacAddress and validateConfigurationForm enforce backend schema rules', () => {
  assert.equal(isValidMacAddress('AA:BB:CC:DD:EE:01'), true);
  assert.equal(isValidMacAddress('aa-bb-cc-dd-ee-01'), true);
  assert.equal(isValidMacAddress('AA:BB:CC:DD:EE'), false);
  assert.equal(isValidMacAddress('ZZ:BB:CC:DD:EE:01'), false);

  const invalid = validateConfigurationForm(
    {
      device_name: '',
      ssid: '   ',
      vlan_id: '5000',
      mac_address: 'bad-mac',
      location: '',
      device_type: '',
    },
    { location: 'Lab 1' }
  );
  assert.equal(invalid.hasErrors, true);
  assert.ok(invalid.errors.device_name);
  assert.ok(invalid.errors.ssid);
  assert.ok(invalid.errors.vlan_id);
  assert.ok(invalid.errors.mac_address);
  assert.ok(invalid.errors.location);
  assert.equal(invalid.errors.device_type, undefined);

  const valid = validateConfigurationForm({
    device_name: 'AP-01',
    ssid: 'Office_WiFi',
    vlan_id: '150',
    mac_address: 'AA:BB:CC:DD:EE:01',
    location: '',
    device_type: 'Access Point',
  });
  assert.equal(valid.hasErrors, false);

  const payload = buildConfigurationUpdatePayload({
    device_name: ' AP-01 ',
    ssid: ' Office_WiFi ',
    vlan_id: '150',
    mac_address: ' AA:BB:CC:DD:EE:01 ',
    location: '',
    device_type: ' Access Point ',
    device_id: 'AP-01',
    management_ip: '172.20.0.11',
  });
  assert.deepEqual(payload, {
    device_name: 'AP-01',
    ssid: 'Office_WiFi',
    vlan_id: 150,
    mac_address: 'AA:BB:CC:DD:EE:01',
    device_type: 'Access Point',
  });
  assert.equal('device_id' in payload, false);
  assert.equal('management_ip' in payload, false);
  assert.equal('location' in payload, false);
});

test('filterConfigurationDevices searches by name, id, SSID and filters by sync status', () => {
  const sample = [
    { id: 1, device_id: 'AP-01', device_name: 'Lobby-AP', ssid: 'Office_WiFi', sync_status: 'IN_SYNC' },
    { id: 2, device_id: 'AP-02', device_name: null, ssid: 'Guest_WiFi', sync_status: 'PENDING' },
    { id: 3, device_id: 'AP-03', device_name: 'Lab-AP', ssid: 'Lab_WiFi', sync_status: 'OUT_OF_SYNC' },
  ];

  assert.deepEqual(
    filterConfigurationDevices(sample, { searchQuery: 'guest' }).map((d) => d.id),
    [2]
  );
  assert.deepEqual(
    filterConfigurationDevices(sample, { searchQuery: 'ap-03' }).map((d) => d.id),
    [3]
  );
  assert.deepEqual(
    filterConfigurationDevices(sample, { syncFilter: 'OUT_OF_SYNC' }).map((d) => d.id),
    [3]
  );
});

test('interpretConfigurationSaveResult and Error reflect online, offline, and 502 gRPC responses', () => {
  const applied = interpretConfigurationSaveResult({
    applied: true,
    sync_status: 'IN_SYNC',
    config_version: 3,
    message: 'Configuration applied and synchronized.',
  });
  assert.equal(applied.tone, 'success');
  assert.equal(applied.syncStatus, 'IN_SYNC');

  const offlineQueued = interpretConfigurationSaveResult({
    applied: false,
    sync_status: 'OUT_OF_SYNC',
    config_version: 4,
    message: 'Device is offline. Desired configuration version 4 saved and queued for synchronization.',
  });
  assert.equal(offlineQueued.tone, 'warning');
  assert.equal(offlineQueued.syncStatus, 'OUT_OF_SYNC');

  const grpcUnreachable = interpretConfigurationSaveError({
    status: 502,
    message: 'gRPC deadline exceeded',
    data: { sync_status: 'OUT_OF_SYNC', config_version: 5 },
  });
  assert.equal(grpcUnreachable.tone, 'warning');
  assert.equal(grpcUnreachable.configVersion, 5);
  assert.match(grpcUnreachable.message, /Out of Sync/);
});

test('normalizeOverviewDevice preserves sync timestamps and error fields when present', () => {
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
        device_name: 'AP-01',
        config_version: 3,
        last_config_update: '2026-12-17T09:09:00Z',
      },
      sync_state: {
        sync_status: 'IN_SYNC',
        last_sync_attempt: '2026-12-17T09:10:00Z',
        last_successful_sync: '2026-12-17T09:10:00Z',
        last_error: null,
      },
    }
  );

  assert.equal(normalized.last_sync_attempt, '2026-12-17T09:10:00Z');
  assert.equal(normalized.last_successful_sync, '2026-12-17T09:10:00Z');
  assert.equal(normalized.last_config_update, '2026-12-17T09:09:00Z');
  assert.equal(normalized.last_error, null);
});

test('filterSyncDevices searches by name, id, IP and filters by sync status', () => {
  const sample = [
    { id: 1, device_id: 'AP-01', device_name: 'Lobby-AP', management_ip: '172.20.0.11', sync_status: 'IN_SYNC' },
    { id: 2, device_id: 'AP-02', device_name: null, management_ip: '172.20.0.12', sync_status: 'PENDING' },
    { id: 3, device_id: 'AP-03', device_name: 'Lab-AP', management_ip: '172.20.0.13', sync_status: 'OUT_OF_SYNC' },
  ];

  assert.deepEqual(
    filterSyncDevices(sample, { searchQuery: '172.20.0.12' }).map((d) => d.id),
    [2]
  );
  assert.deepEqual(
    filterSyncDevices(sample, { searchQuery: 'lobby' }).map((d) => d.id),
    [1]
  );
  assert.deepEqual(
    filterSyncDevices(sample, { syncFilter: 'PENDING' }).map((d) => d.id),
    [2]
  );
});

test('formatRelativeSyncTime and buildLastSyncRecencyRows handle valid, older, and missing timestamps', () => {
  const nowMs = Date.parse('2026-12-18T12:00:00Z');

  assert.deepEqual(formatRelativeSyncTime(null, nowMs), {
    label: 'Never synced',
    elapsedMs: null,
    valid: false,
  });
  assert.deepEqual(formatRelativeSyncTime('invalid-date', nowMs), {
    label: 'Never synced',
    elapsedMs: null,
    valid: false,
  });
  assert.equal(formatRelativeSyncTime('2026-12-18T11:59:30Z', nowMs).label, 'Just now');
  assert.equal(formatRelativeSyncTime('2026-12-18T11:55:00Z', nowMs).label, '5 min ago');
  assert.equal(formatRelativeSyncTime('2026-12-18T10:00:00Z', nowMs).label, '2 hr ago');
  assert.equal(formatRelativeSyncTime('2026-12-15T12:00:00Z', nowMs).label, '3 days ago');

  const rows = buildLastSyncRecencyRows(
    [
      {
        id: 1,
        device_id: 'AP-01',
        device_name: 'AP-01',
        last_successful_sync: '2026-12-18T11:58:00Z',
        last_sync_attempt: '2026-12-18T11:59:00Z',
      },
      {
        id: 2,
        device_id: 'AP-02',
        device_name: null,
        last_successful_sync: '2026-12-15T12:00:00Z',
      },
      {
        id: 3,
        device_id: 'AP-03',
        device_name: 'AP-03',
        last_successful_sync: null,
        last_sync_attempt: '2026-12-18T11:59:30Z',
      },
    ],
    nowMs
  );

  assert.equal(rows[0].relativeLabel, '2 min ago');
  assert.equal(rows[0].tone, 'recent');
  assert.ok(rows[0].barPercent > rows[1].barPercent);
  assert.equal(rows[1].label, 'AP-02');
  assert.equal(rows[1].relativeLabel, '3 days ago');
  assert.equal(rows[1].tone, 'stale');
  // Must not substitute last_sync_attempt when last_successful_sync is missing
  assert.equal(rows[2].relativeLabel, 'Never synced');
  assert.equal(rows[2].barPercent, 0);
  assert.equal(rows[2].valid, false);
});

test('buildHealthStateDistribution always includes Online, Offline, and Unknown counts', () => {
  const dist = buildHealthStateDistribution({
    online_devices: 4,
    offline_devices: 1,
    unknown_devices: 0,
  });

  assert.deepEqual(
    dist.map((item) => [item.key, item.label, item.count, item.color]),
    [
      ['ONLINE', 'Online', 4, '#16a34a'],
      ['OFFLINE', 'Offline', 1, '#dc2626'],
      ['UNKNOWN', 'Unknown', 0, '#7c3aed'],
    ]
  );

  const emptyDist = buildHealthStateDistribution(null);
  assert.deepEqual(
    emptyDist.map((item) => item.count),
    [0, 0, 0]
  );
});

test('filterHealthDevices searches by ID, name, IP and filters by health status', () => {
  const sample = [
    { id: 1, device_id: 'AP-01', device_name: 'Lobby-AP', management_ip: '172.20.0.11', health_status: 'ONLINE' },
    { id: 2, device_id: 'AP-02', device_name: null, management_ip: '172.20.0.12', health_status: 'OFFLINE' },
    { id: 3, device_id: 'AP-03', device_name: 'Lab-AP', management_ip: '172.20.0.13', health_status: 'UNKNOWN' },
  ];

  assert.deepEqual(
    filterHealthDevices(sample, { searchQuery: 'ap-02' }).map((d) => d.id),
    [2]
  );
  assert.deepEqual(
    filterHealthDevices(sample, { searchQuery: 'lobby' }).map((d) => d.id),
    [1]
  );
  assert.deepEqual(
    filterHealthDevices(sample, { searchQuery: '172.20.0.13' }).map((d) => d.id),
    [3]
  );
  assert.deepEqual(
    filterHealthDevices(sample, { healthFilter: 'OFFLINE' }).map((d) => d.id),
    [2]
  );
  assert.deepEqual(
    filterHealthDevices(sample, { healthFilter: 'UNKNOWN' }).map((d) => d.id),
    [3]
  );
});
