/**
 * Session-scoped draft persistence and dirty-state helpers for NetPilot forms.
 * Uses sessionStorage so drafts survive browser reloads within the same tab session
 * without persisting across closed browser sessions.
 */

const REGISTER_DRAFT_KEY = 'netpilot:draft:register-device';
const CONFIG_DRAFT_PREFIX = 'netpilot:draft:config:device:';
const ACTIVE_CONFIG_DEVICE_KEY = 'netpilot:draft:config:active-device';

const CONFIG_FORM_FIELDS = [
  'device_name',
  'ssid',
  'vlan_id',
  'mac_address',
  'location',
  'device_type',
];

function resolveStorage(explicitStorage) {
  if (explicitStorage) {
    return explicitStorage;
  }
  if (typeof window !== 'undefined' && window.sessionStorage) {
    return window.sessionStorage;
  }
  return null;
}

export function getRegisterDraftKey() {
  return REGISTER_DRAFT_KEY;
}

export function getConfigDraftKey(deviceRecordId) {
  return `${CONFIG_DRAFT_PREFIX}${deviceRecordId}`;
}

export function readDraft(key, storage) {
  const target = resolveStorage(storage);
  if (!target || !key) {
    return null;
  }
  try {
    const raw = target.getItem(key);
    if (!raw) {
      return null;
    }
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function writeDraft(key, value, storage) {
  const target = resolveStorage(storage);
  if (!target || !key) {
    return false;
  }
  try {
    target.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export function removeDraft(key, storage) {
  const target = resolveStorage(storage);
  if (!target || !key) {
    return;
  }
  try {
    target.removeItem(key);
  } catch {
    // Ignore storage removal errors
  }
}

export function saveRegisterDraft(managementIp, storage) {
  const value = String(managementIp ?? '');
  if (!value.trim()) {
    removeDraft(REGISTER_DRAFT_KEY, storage);
    return;
  }
  writeDraft(
    REGISTER_DRAFT_KEY,
    { managementIp: value, isOpen: true },
    storage
  );
}

export function loadRegisterDraft(storage) {
  const data = readDraft(REGISTER_DRAFT_KEY, storage);
  if (!data || typeof data.managementIp !== 'string' || !data.managementIp.trim()) {
    return null;
  }
  return {
    managementIp: data.managementIp,
    isOpen: Boolean(data.isOpen ?? true),
  };
}

export function clearRegisterDraft(storage) {
  removeDraft(REGISTER_DRAFT_KEY, storage);
}

export function normalizeConfigFormValues(values = {}) {
  const normalized = {};
  for (const field of CONFIG_FORM_FIELDS) {
    const raw = values?.[field];
    normalized[field] =
      raw === null || raw === undefined ? '' : String(raw);
  }
  return normalized;
}

export function areConfigFormValuesEqual(a, b) {
  const left = normalizeConfigFormValues(a);
  const right = normalizeConfigFormValues(b);
  return CONFIG_FORM_FIELDS.every((field) => left[field] === right[field]);
}

export function saveConfigDraft(deviceRecordId, formValues, storage) {
  if (deviceRecordId === null || deviceRecordId === undefined) {
    return;
  }
  const normalized = normalizeConfigFormValues(formValues);
  writeDraft(
    getConfigDraftKey(deviceRecordId),
    {
      deviceId: deviceRecordId,
      formValues: normalized,
    },
    storage
  );
  writeDraft(ACTIVE_CONFIG_DEVICE_KEY, { deviceId: deviceRecordId }, storage);
}

export function loadConfigDraft(deviceRecordId, storage) {
  if (deviceRecordId === null || deviceRecordId === undefined) {
    return null;
  }
  const data = readDraft(getConfigDraftKey(deviceRecordId), storage);
  if (!data || !data.formValues || typeof data.formValues !== 'object') {
    return null;
  }
  return normalizeConfigFormValues(data.formValues);
}

export function loadActiveConfigDraftDeviceId(storage) {
  const data = readDraft(ACTIVE_CONFIG_DEVICE_KEY, storage);
  if (!data || data.deviceId === null || data.deviceId === undefined) {
    return null;
  }
  return data.deviceId;
}

export function clearConfigDraft(deviceRecordId, storage) {
  if (deviceRecordId !== null && deviceRecordId !== undefined) {
    removeDraft(getConfigDraftKey(deviceRecordId), storage);
  }
  const active = readDraft(ACTIVE_CONFIG_DEVICE_KEY, storage);
  if (
    active &&
    (deviceRecordId === null ||
      deviceRecordId === undefined ||
      active.deviceId === deviceRecordId)
  ) {
    removeDraft(ACTIVE_CONFIG_DEVICE_KEY, storage);
  }
}
