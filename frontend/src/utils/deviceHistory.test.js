import assert from 'node:assert/strict';
import test from 'node:test';
import { getHistoryBadgeMeta, normalizeDeviceHistory } from './deviceHistory.js';

test('normalizeDeviceHistory sorts transitions newest-first and handles missing fields', () => {
  const normalized = normalizeDeviceHistory({
    history: [
      {
        previous_status: 'UNKNOWN',
        new_status: 'ONLINE',
        timestamp: '2026-12-21T08:00:00Z',
        reason: null,
      },
      {
        previous_status: 'ONLINE',
        new_status: 'OFFLINE',
        timestamp: '2026-12-21T10:15:00Z',
        reason: '2 consecutive Echo failures',
      },
      {
        previous_status: 'OFFLINE',
        new_status: 'ONLINE',
        timestamp: '2026-12-21T09:30:00Z',
      },
    ],
  });

  assert.equal(normalized.length, 3);
  assert.equal(normalized[0].new_status, 'OFFLINE');
  assert.equal(normalized[0].timestamp, '2026-12-21T10:15:00Z');
  assert.equal(normalized[0].reason, '2 consecutive Echo failures');
  assert.equal(normalized[1].timestamp, '2026-12-21T09:30:00Z');
  assert.equal(normalized[1].reason, null);
  assert.equal(normalized[2].timestamp, '2026-12-21T08:00:00Z');
});

test('normalizeDeviceHistory returns empty array for empty or invalid payloads', () => {
  assert.deepEqual(normalizeDeviceHistory(null), []);
  assert.deepEqual(normalizeDeviceHistory({}), []);
  assert.deepEqual(normalizeDeviceHistory({ history: [] }), []);
});

test('getHistoryBadgeMeta maps ONLINE, OFFLINE, and UNKNOWN consistently', () => {
  assert.deepEqual(getHistoryBadgeMeta('ONLINE'), { label: 'Online', tone: 'success' });
  assert.deepEqual(getHistoryBadgeMeta('OFFLINE'), { label: 'Offline', tone: 'danger' });
  assert.deepEqual(getHistoryBadgeMeta('UNKNOWN'), { label: 'Unknown', tone: 'neutral' });
  assert.deepEqual(getHistoryBadgeMeta(null), { label: 'Unknown', tone: 'neutral' });
});
