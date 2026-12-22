import assert from 'node:assert/strict';
import test from 'node:test';
import {
  deleteDevice,
  fetchControllerHealth,
  fetchDeviceConfiguration,
  fetchDeviceHistory,
  fetchOverviewSnapshot,
  getApiBaseUrl,
  registerDevice,
  resolveApiBaseUrl,
  updateDeviceConfiguration,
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

test('registerDevice posts management_ip and handles 409, 422, and 502 errors cleanly', async () => {
  const originalFetch = globalThis.fetch;
  try {
    let capturedRequest = null;
    globalThis.fetch = async (url, options) => {
      capturedRequest = { url, options };
      return jsonResponse(
        {
          id: 1,
          device_id: 'AP-01',
          management_ip: '172.20.0.11',
          health_status: 'UNKNOWN',
        },
        201
      );
    };

    const created = await registerDevice(' 172.20.0.11 ');
    assert.equal(created.device_id, 'AP-01');
    assert.equal(capturedRequest.options.method, 'POST');
    assert.equal(capturedRequest.options.headers['Content-Type'], 'application/json');
    assert.equal(capturedRequest.options.body, JSON.stringify({ management_ip: '172.20.0.11' }));

    globalThis.fetch = async () =>
      jsonResponse({ detail: 'Device with management IP 172.20.0.11 is already registered.' }, 409);
    await assert.rejects(
      () => registerDevice('172.20.0.11'),
      (err) => err.status === 409 && err.message.includes('already registered')
    );

    globalThis.fetch = async () =>
      jsonResponse(
        { detail: [{ loc: ['body', 'management_ip'], msg: 'Value error, Invalid IPv4 address' }] },
        422
      );
    await assert.rejects(
      () => registerDevice('not-an-ip'),
      (err) => err.status === 422 && err.message.includes('Invalid IPv4 address')
    );

    globalThis.fetch = async () =>
      jsonResponse({ detail: 'gRPC deadline exceeded connecting to 172.20.0.99' }, 502);
    await assert.rejects(
      () => registerDevice('172.20.0.99'),
      (err) => err.status === 502 && err.message.includes('gRPC deadline exceeded')
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('deleteDevice sends DELETE /api/devices/{id} and handles errors', async () => {
  const originalFetch = globalThis.fetch;
  try {
    let capturedRequest = null;
    globalThis.fetch = async (url, options) => {
      capturedRequest = { url, options };
      return jsonResponse({ deleted: true, id: 4, device_id: 'AP-04' });
    };

    const result = await deleteDevice(4);
    assert.equal(result.deleted, true);
    assert.equal(result.device_id, 'AP-04');
    assert.equal(capturedRequest.options.method, 'DELETE');
    assert.ok(capturedRequest.url.endsWith('/api/devices/4'));

    globalThis.fetch = async () => jsonResponse({ detail: 'Device with ID 99 was not found.' }, 404);
    await assert.rejects(
      () => deleteDevice(99),
      (err) => err.status === 404 && err.message.includes('was not found')
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('fetchDeviceConfiguration and updateDeviceConfiguration integrate with /api/devices/{id}/config', async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async (url, options) => {
      if (options.method === 'GET' && url.endsWith('/api/devices/2/config')) {
        return jsonResponse({
          device_record_id: 2,
          device_id: 'AP-02',
          controller_configuration: {
            device_name: 'AP-02',
            ssid: 'Guest_WiFi',
            vlan_id: 160,
            mac_address: 'AA:BB:CC:DD:EE:02',
            location: 'Lab 2',
            device_type: 'Access Point',
            config_version: 2,
          },
          device_configuration: null,
          device_reachable: false,
          sync_status: 'PENDING',
        });
      }

      if (options.method === 'PUT' && url.endsWith('/api/devices/2/config')) {
        const body = JSON.parse(options.body);
        assert.equal(body.ssid, 'Guest_WiFi_5G');
        assert.equal(body.vlan_id, 200);
        return jsonResponse({
          device_record_id: 2,
          device_id: 'AP-02',
          configuration: { ...body, config_version: 3 },
          config_version: 3,
          sync_status: 'IN_SYNC',
          applied: true,
          applied_version: 3,
          message: 'Configuration applied and synchronized.',
        });
      }

      return jsonResponse({}, 404);
    };

    const configView = await fetchDeviceConfiguration(2);
    assert.equal(configView.device_id, 'AP-02');
    assert.equal(configView.controller_configuration.vlan_id, 160);

    const updated = await updateDeviceConfiguration(2, {
      device_name: 'AP-02',
      ssid: 'Guest_WiFi_5G',
      vlan_id: 200,
      mac_address: 'AA:BB:CC:DD:EE:02',
    });
    assert.equal(updated.applied, true);
    assert.equal(updated.sync_status, 'IN_SYNC');
    assert.equal(updated.config_version, 3);

    globalThis.fetch = async () =>
      jsonResponse(
        {
          detail: 'gRPC connection refused',
          sync_status: 'OUT_OF_SYNC',
          config_version: 4,
        },
        502
      );
    await assert.rejects(
      () =>
        updateDeviceConfiguration(2, {
          device_name: 'AP-02',
          ssid: 'Failover_WiFi',
          vlan_id: 201,
          mac_address: 'AA:BB:CC:DD:EE:02',
        }),
      (err) =>
        err.status === 502 &&
        err.data?.sync_status === 'OUT_OF_SYNC' &&
        err.data?.config_version === 4
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('resolveApiBaseUrl uses relative same-origin paths in production and localhost in dev', () => {
  assert.equal(resolveApiBaseUrl({ PROD: true }), '');
  assert.equal(resolveApiBaseUrl({ PROD: true, VITE_API_BASE_URL: '' }), '');
  assert.equal(resolveApiBaseUrl({ PROD: true, VITE_API_BASE_URL: '/' }), '');
  assert.equal(resolveApiBaseUrl({ DEV: true, PROD: false }), 'http://localhost:8000');
  assert.equal(
    resolveApiBaseUrl({ PROD: true, VITE_API_BASE_URL: 'https://controller.example.com/' }),
    'https://controller.example.com'
  );
});

test('fetchDeviceHistory fetches status transitions and propagates API errors', async () => {
  const originalFetch = globalThis.fetch;

  try {
    globalThis.fetch = async (url) => {
      assert.ok(url.endsWith('/api/devices/1/history'));
      return jsonResponse({
        device_record_id: 1,
        device_id: 'AP-01',
        history: [
          {
            previous_status: 'OFFLINE',
            new_status: 'ONLINE',
            timestamp: '2026-12-21T10:30:00Z',
            reason: 'Echo succeeded',
          },
        ],
      });
    };

    const result = await fetchDeviceHistory(1);
    assert.equal(result.device_id, 'AP-01');
    assert.equal(result.history.length, 1);
    assert.equal(result.history[0].new_status, 'ONLINE');

    globalThis.fetch = async () => jsonResponse({ detail: 'Device history unavailable' }, 503);

    await assert.rejects(
      () => fetchDeviceHistory(1),
      (err) => err.status === 503 && err.message === 'Device history unavailable'
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('GET requests disable browser caching with cache no-store while mutations preserve options', async () => {
  const originalFetch = globalThis.fetch;
  const captured = [];

  try {
    globalThis.fetch = async (url, options) => {
      captured.push({ url, options });
      if (url.endsWith('/healthz')) {
        return jsonResponse({ status: 'ok' });
      }
      if (url.endsWith('/api/devices')) {
        return jsonResponse(
          options.method === 'POST' ? { id: 1, device_id: 'AP-01' } : []
        );
      }
      return jsonResponse({});
    };

    await fetchControllerHealth();
    await fetchDeviceConfiguration(1);
    await fetchDeviceHistory(1);
    await registerDevice('172.20.0.11');

    assert.equal(captured[0].options.method, 'GET');
    assert.equal(captured[0].options.cache, 'no-store');
    assert.equal(captured[1].options.method, 'GET');
    assert.equal(captured[1].options.cache, 'no-store');
    assert.equal(captured[2].options.method, 'GET');
    assert.equal(captured[2].options.cache, 'no-store');
    assert.equal(captured[3].options.method, 'POST');
    assert.equal(captured[3].options.cache, undefined);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
