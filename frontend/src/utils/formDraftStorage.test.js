import assert from 'node:assert/strict';
import test from 'node:test';
import {
  areConfigFormValuesEqual,
  clearConfigDraft,
  clearRegisterDraft,
  getConfigDraftKey,
  getRegisterDraftKey,
  loadActiveConfigDraftDeviceId,
  loadConfigDraft,
  loadRegisterDraft,
  saveConfigDraft,
  saveRegisterDraft,
} from './formDraftStorage.js';

function createMemoryStorage() {
  const store = new Map();
  return {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, val) => store.set(key, String(val)),
    removeItem: (key) => store.delete(key),
    _store: store,
  };
}

test('register draft persistence saves, restores, and clears cleanly', () => {
  const storage = createMemoryStorage();

  assert.equal(loadRegisterDraft(storage), null);

  saveRegisterDraft('172.20.0.14', storage);
  assert.deepEqual(loadRegisterDraft(storage), {
    managementIp: '172.20.0.14',
    isOpen: true,
  });
  assert.ok(storage._store.has(getRegisterDraftKey()));

  // Emptying the input clears the draft
  saveRegisterDraft('   ', storage);
  assert.equal(loadRegisterDraft(storage), null);

  saveRegisterDraft('172.20.0.15', storage);
  clearRegisterDraft(storage);
  assert.equal(loadRegisterDraft(storage), null);
});

test('config draft persistence isolates drafts per device ID and tracks active draft device', () => {
  const storage = createMemoryStorage();

  saveConfigDraft(
    1,
    {
      device_name: 'AP-01',
      ssid: 'Office_WiFi_Updated',
      vlan_id: '150',
      mac_address: 'AA:BB:CC:DD:EE:01',
      location: 'Floor 1',
      device_type: 'Access Point',
    },
    storage
  );
  saveConfigDraft(
    2,
    {
      device_name: 'AP-02',
      ssid: 'Guest_WiFi_Draft',
      vlan_id: '200',
      mac_address: 'AA:BB:CC:DD:EE:02',
      location: 'Lab 2',
      device_type: 'Access Point',
    },
    storage
  );

  assert.notEqual(getConfigDraftKey(1), getConfigDraftKey(2));
  assert.equal(loadConfigDraft(1, storage).ssid, 'Office_WiFi_Updated');
  assert.equal(loadConfigDraft(2, storage).ssid, 'Guest_WiFi_Draft');
  assert.equal(loadActiveConfigDraftDeviceId(storage), 2);

  // Clearing device 1 should leave device 2 draft and active pointer intact
  clearConfigDraft(1, storage);
  assert.equal(loadConfigDraft(1, storage), null);
  assert.equal(loadConfigDraft(2, storage).ssid, 'Guest_WiFi_Draft');
  assert.equal(loadActiveConfigDraftDeviceId(storage), 2);

  clearConfigDraft(2, storage);
  assert.equal(loadConfigDraft(2, storage), null);
  assert.equal(loadActiveConfigDraftDeviceId(storage), null);
});

test('areConfigFormValuesEqual detects edits and clears dirty when reverted', () => {
  const baseline = {
    device_name: 'AP-01',
    ssid: 'Office_WiFi',
    vlan_id: '100',
    mac_address: 'AA:BB:CC:DD:EE:01',
    location: '',
    device_type: 'Access Point',
  };

  assert.equal(areConfigFormValuesEqual(baseline, { ...baseline }), true);
  assert.equal(
    areConfigFormValuesEqual(baseline, { ...baseline, ssid: 'New_SSID' }),
    false
  );
  assert.equal(
    areConfigFormValuesEqual(baseline, { ...baseline, vlan_id: 100 }),
    true
  );
});

test('draft helpers handle storage errors gracefully without throwing', () => {
  const brokenStorage = {
    getItem() {
      throw new Error('SecurityError');
    },
    setItem() {
      throw new Error('QuotaExceededError');
    },
    removeItem() {
      throw new Error('SecurityError');
    },
  };

  assert.doesNotThrow(() => saveRegisterDraft('172.20.0.11', brokenStorage));
  assert.equal(loadRegisterDraft(brokenStorage), null);
  assert.doesNotThrow(() => saveConfigDraft(1, { ssid: 'X' }, brokenStorage));
  assert.equal(loadConfigDraft(1, brokenStorage), null);
  assert.doesNotThrow(() => clearConfigDraft(1, brokenStorage));
});
