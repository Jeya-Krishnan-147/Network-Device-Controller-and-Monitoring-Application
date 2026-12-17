import assert from 'node:assert/strict';
import test from 'node:test';
import {
  fetchControllerHealth,
  fetchOverviewSnapshot,
  getApiBaseUrl,
} from './controllerApi.js';

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

test('getApiBaseUrl defaults to http://localhost:8000', () => {
  assert.equal(getApiBaseUrl(), 'http://localhost:8000');
});

test('fetchControllerHealth returns true for status ok and false on network failure', async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => jsonResponse({ status: 'ok' });
    assert.equal(await fetchControllerHealth(), true);

    globalThis.fetch = async () => {
      throw new Error('ECONNREFUSED');
    };
    assert.equal(await fetchControllerHealth(), false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('fetchOverviewSnapshot aggregates health, summary, and per-device detail', async () => {
  const originalFetch = globalThis.fetch;
  const requestedUrls = [];

  try {
    globalThis.fetch = async (url) => {
      requestedUrls.push(url);
      if (url.endsWith('/healthz')) {
        return jsonResponse({ status: 'ok' });
      }
      if (url.endsWith('/api/summary')) {
        return jsonResponse({
          total_devices: 2,
          online_devices: 1,
          offline_devices: 1,
          unknown_devices: 0,
          in_sync_devices: 1,
          out_of_sync_devices: 1,
          pending_devices: 0,
        });
      }
      if (url.endsWith('/api/devices')) {
        return jsonResponse([
          {
            id: 1,
            device_id: 'AP-01',
            management_ip: '172.20.0.11',
            health_status: 'ONLINE',
            sync_status: 'IN_SYNC',
            created_at: '2026-12-17T08:00:00Z',
            updated_at: '2026-12-17T08:10:00Z',
          },
          {
            id: 2,
            device_id: 'AP-02',
            management_ip: '172.20.0.12',
            health_status: 'OFFLINE',
            sync_status: 'OUT_OF_SYNC',
            created_at: '2026-12-17T08:00:00Z',
            updated_at: '2026-12-17T08:12:00Z',
          },
        ]);
      }
      if (url.endsWith('/api/devices/1')) {
        return jsonResponse({
          desired_configuration: {
            device_name: 'AP-North',
            ssid: 'NetPilot-Corp',
            vlan_id: 100,
            config_version: 2,
          },
          sync_state: {
            last_successful_sync: '2026-12-17T08:15:00Z',
          },
        });
      }
      if (url.endsWith('/api/devices/2')) {
        return jsonResponse({ detail: 'Simulated transient error' }, 500);
      }
      return jsonResponse({}, 404);
    };

    const snapshot = await fetchOverviewSnapshot();

    assert.equal(snapshot.controllerOnline, true);
    assert.equal(snapshot.summary.total_devices, 2);
    assert.equal(snapshot.devices.length, 2);
    assert.equal(snapshot.devices[0].device_name, 'AP-North');
    assert.equal(snapshot.devices[0].ssid, 'NetPilot-Corp');
    assert.equal(snapshot.devices[0].vlan_id, 100);
    assert.equal(snapshot.devices[0].config_version, 2);
    assert.equal(snapshot.devices[0].last_seen, '2026-12-17T08:15:00Z');
    // Second device falls back gracefully to list data when detail fetch fails
    assert.equal(snapshot.devices[1].device_id, 'AP-02');
    assert.equal(snapshot.devices[1].management_ip, '172.20.0.12');
    assert.equal(snapshot.devices[1].device_name, null);
    assert.ok(requestedUrls.some((u) => u.endsWith('/api/devices/1')));
  } finally {
    globalThis.fetch = originalFetch;
  }
});
