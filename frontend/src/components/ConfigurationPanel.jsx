import { useCallback, useEffect, useId, useRef, useState } from 'react';
import {
  fetchDeviceConfiguration,
  updateDeviceConfiguration,
} from '../services/controllerApi.js';
import {
  buildConfigurationUpdatePayload,
  formatTimestamp,
  getHealthBadgeMeta,
  getSyncBadgeMeta,
  interpretConfigurationSaveError,
  interpretConfigurationSaveResult,
  safeText,
  validateConfigurationForm,
} from '../utils/dashboardUtils.js';
import {
  areConfigFormValuesEqual,
  clearConfigDraft,
  loadConfigDraft,
  normalizeConfigFormValues,
  saveConfigDraft,
} from '../utils/formDraftStorage.js';
import StatusBadge from './StatusBadge.jsx';
import UnsavedChangesModal from './UnsavedChangesModal.jsx';

function toInitialFormValues(device, controllerCfg = null) {
  return normalizeConfigFormValues({
    device_name: controllerCfg?.device_name ?? device?.device_name ?? '',
    ssid: controllerCfg?.ssid ?? device?.ssid ?? '',
    vlan_id:
      controllerCfg?.vlan_id !== null && controllerCfg?.vlan_id !== undefined
        ? String(controllerCfg.vlan_id)
        : device?.vlan_id !== null && device?.vlan_id !== undefined
          ? String(device.vlan_id)
          : '',
    mac_address: controllerCfg?.mac_address ?? device?.mac_address ?? '',
    location: controllerCfg?.location ?? device?.location ?? '',
    device_type: controllerCfg?.device_type ?? device?.device_type ?? '',
  });
}

export default function ConfigurationPanel({
  device,
  activeTab,
  onChangeTab,
  onClose,
  onSaved,
  onDirtyChange,
}) {
  const deviceId = device?.id;
  const [initialDraft] = useState(() => loadConfigDraft(deviceId));
  const [baselineValues, setBaselineValues] = useState(() =>
    toInitialFormValues(device)
  );
  const [formValues, setFormValues] = useState(() =>
    initialDraft ?? toInitialFormValues(device)
  );
  const [draftRestored, setDraftRestored] = useState(() => Boolean(initialDraft));

  const [configState, setConfigState] = useState({
    loading: true,
    view: null,
    error: null,
  });
  const [fieldErrors, setFieldErrors] = useState({});
  const [saveFeedback, setSaveFeedback] = useState(null);
  const [isSaving, setIsSaving] = useState(false);
  const [confirmDiscardOpen, setConfirmDiscardOpen] = useState(false);

  const loadControllerRef = useRef(null);
  const saveControllerRef = useRef(null);
  const deviceSnapshotRef = useRef(device);
  const isDirtyRef = useRef(false);
  const hasDraftOnMountRef = useRef(Boolean(initialDraft));
  const baseId = useId();

  useEffect(() => {
    deviceSnapshotRef.current = device;
  }, [device]);

  const isDirty = !areConfigFormValuesEqual(formValues, baselineValues);

  useEffect(() => {
    isDirtyRef.current = isDirty;
  }, [isDirty]);

  useEffect(() => {
    const label =
      deviceSnapshotRef.current?.device_name ||
      deviceSnapshotRef.current?.device_id ||
      `Device #${deviceId}`;
    onDirtyChange?.({
      isDirty,
      sourceLabel: `Configuration (${label})`,
      onDiscard: () => {
        clearConfigDraft(deviceId);
      },
    });
    return () => {
      onDirtyChange?.({ isDirty: false });
    };
  }, [isDirty, deviceId, onDirtyChange]);

  const applyLoadedView = useCallback((view, { resetForm = false } = {}) => {
    const nextBaseline = toInitialFormValues(
      deviceSnapshotRef.current,
      view?.controller_configuration
    );
    setConfigState({ loading: false, view, error: null });
    setBaselineValues(nextBaseline);

    if (resetForm || (!isDirtyRef.current && !hasDraftOnMountRef.current)) {
      setFormValues(nextBaseline);
      setDraftRestored(false);
    }
  }, []);

  const loadDeviceConfig = useCallback(
    async ({ resetForm = false } = {}) => {
      if (!deviceId) {
        return;
      }

      if (loadControllerRef.current) {
        loadControllerRef.current.abort();
      }
      const controller = new AbortController();
      loadControllerRef.current = controller;

      try {
        const view = await fetchDeviceConfiguration(deviceId, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) {
          return;
        }
        applyLoadedView(view, { resetForm });
      } catch (err) {
        if (err?.name === 'AbortError' || controller.signal.aborted) {
          return;
        }
        setConfigState({
          loading: false,
          view: null,
          error: err?.message || 'Unable to load device configuration from controller.',
        });
      }
    },
    [deviceId, applyLoadedView]
  );

  useEffect(() => {
    if (!deviceId) {
      return undefined;
    }

    const controller = new AbortController();
    loadControllerRef.current = controller;

    fetchDeviceConfiguration(deviceId, { signal: controller.signal })
      .then((view) => {
        if (controller.signal.aborted) {
          return;
        }
        applyLoadedView(view, { resetForm: false });
      })
      .catch((err) => {
        if (err?.name === 'AbortError' || controller.signal.aborted) {
          return;
        }
        setConfigState({
          loading: false,
          view: null,
          error: err?.message || 'Unable to load device configuration from controller.',
        });
      });

    return () => {
      controller.abort();
      if (saveControllerRef.current) {
        saveControllerRef.current.abort();
      }
    };
  }, [deviceId, applyLoadedView]);

  const { loading, view, error } = configState;
  const controllerCfg = view?.controller_configuration ?? null;
  const liveDeviceCfg = view?.device_configuration ?? null;

  const syncStatus = device?.sync_status ?? view?.sync_status ?? 'PENDING';
  const syncMeta = getSyncBadgeMeta(syncStatus);
  const healthMeta = getHealthBadgeMeta(device?.health_status);
  const currentVersion =
    device?.config_version ?? controllerCfg?.config_version ?? 0;
  const serverVersionChanged =
    isDirty &&
    controllerCfg !== null &&
    device?.config_version !== undefined &&
    device.config_version !== controllerCfg.config_version;

  const handleFieldChange = (fieldName, value) => {
    const nextValues = { ...formValues, [fieldName]: value };
    setFormValues(nextValues);

    if (areConfigFormValuesEqual(nextValues, baselineValues)) {
      clearConfigDraft(deviceId);
      setDraftRestored(false);
    } else {
      saveConfigDraft(deviceId, nextValues);
    }

    if (fieldErrors[fieldName]) {
      setFieldErrors((prev) => {
        const next = { ...prev };
        delete next[fieldName];
        return next;
      });
    }
    if (saveFeedback) {
      setSaveFeedback(null);
    }
  };

  const handleReloadServerValues = () => {
    clearConfigDraft(deviceId);
    hasDraftOnMountRef.current = false;
    setDraftRestored(false);
    setFieldErrors({});
    setSaveFeedback(null);
    setConfigState((prev) => ({ ...prev, loading: true }));
    loadDeviceConfig({ resetForm: true });
  };

  const handleRetryLoad = () => {
    setConfigState({ loading: true, view: null, error: null });
    loadDeviceConfig({ resetForm: false });
  };

  const handleRequestClose = () => {
    if (isSaving) {
      return;
    }
    if (isDirty) {
      setConfirmDiscardOpen(true);
      return;
    }
    clearConfigDraft(deviceId);
    onClose();
  };

  const handleConfirmDiscard = () => {
    setConfirmDiscardOpen(false);
    clearConfigDraft(deviceId);
    hasDraftOnMountRef.current = false;
    setDraftRestored(false);
    onDirtyChange?.({ isDirty: false });
    onClose();
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (isSaving || !deviceId) {
      return;
    }

    const { errors, hasErrors } = validateConfigurationForm(formValues, controllerCfg);
    if (hasErrors) {
      setFieldErrors(errors);
      setSaveFeedback({
        tone: 'error',
        title: 'Validation error',
        message: 'Please fix the highlighted configuration fields before saving.',
      });
      return;
    }

    setFieldErrors({});
    setSaveFeedback(null);
    setIsSaving(true);

    if (saveControllerRef.current) {
      saveControllerRef.current.abort();
    }
    const controller = new AbortController();
    saveControllerRef.current = controller;

    try {
      const payload = buildConfigurationUpdatePayload(formValues);
      const outcome = await updateDeviceConfiguration(deviceId, payload, {
        signal: controller.signal,
      });
      if (controller.signal.aborted) {
        return;
      }

      clearConfigDraft(deviceId);
      hasDraftOnMountRef.current = false;
      setDraftRestored(false);
      isDirtyRef.current = false;
      onDirtyChange?.({ isDirty: false });

      const interpreted = interpretConfigurationSaveResult(outcome);
      setSaveFeedback(interpreted);
      await Promise.all([
        loadDeviceConfig({ resetForm: true }),
        onSaved(interpreted, outcome),
      ]);
    } catch (err) {
      if (err?.name === 'AbortError' || controller.signal.aborted) {
        return;
      }
      const interpretedError = interpretConfigurationSaveError(err);
      setSaveFeedback(interpretedError);
      if (err.status === 502) {
        clearConfigDraft(deviceId);
        hasDraftOnMountRef.current = false;
        setDraftRestored(false);
        isDirtyRef.current = false;
        onDirtyChange?.({ isDirty: false });
        await Promise.all([
          loadDeviceConfig({ resetForm: true }),
          onSaved(interpretedError, null),
        ]);
      }
    } finally {
      if (!controller.signal.aborted) {
        setIsSaving(false);
      }
    }
  };

  const displayTitle =
    controllerCfg?.device_name ||
    device?.device_name ||
    device?.device_id ||
    'Device';

  return (
    <>
      <aside className="config-panel" aria-label="Device configuration panel">
        <div className="config-panel-header">
          <div className="config-panel-header-main">
            <div className="config-panel-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9">
                <path
                  d="M12 20h9M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4L16.5 3.5Z"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </div>
            <div className="config-panel-titles">
              <h2 className="config-panel-title">
                {activeTab === 'configuration' ? 'Edit Configuration' : 'Device Details'}
              </h2>
              <p className="config-panel-subtitle">
                {displayTitle} ({safeText(device?.management_ip)})
              </p>
            </div>
          </div>

          <button
            type="button"
            className="modal-close-btn"
            onClick={handleRequestClose}
            disabled={isSaving}
            aria-label="Close configuration panel"
          >
            ✕
          </button>
        </div>

        <div className="config-panel-tabs" role="tablist" aria-label="Configuration panel sections">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'configuration'}
            className={`config-panel-tab ${activeTab === 'configuration' ? 'config-panel-tab--active' : ''}`}
            onClick={() => onChangeTab('configuration')}
          >
            Configuration
            {isDirty ? <span className="tab-dirty-dot" title="Unsaved changes" /> : null}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'details'}
            className={`config-panel-tab ${activeTab === 'details' ? 'config-panel-tab--active' : ''}`}
            onClick={() => onChangeTab('details')}
          >
            Details
          </button>
        </div>

        {activeTab === 'configuration' ? (
          <form className="config-panel-form" onSubmit={handleSubmit} noValidate>
            <div className="config-panel-body">
              <div className="config-panel-status-bar">
                <div className="config-panel-status-item">
                  <span className="config-panel-status-label">Sync Status</span>
                  <StatusBadge label={syncMeta.label} tone={syncMeta.tone} />
                </div>
                <div className="config-panel-status-item">
                  <span className="config-panel-status-label">Version</span>
                  <span className="version-pill">v{currentVersion}</span>
                </div>
              </div>

              {isDirty ? (
                <div className="draft-notice" role="status">
                  <span>
                    {draftRestored
                      ? 'Unsaved draft restored from this browser session.'
                      : 'Unsaved edits are protected from background refresh.'}
                  </span>
                  <button
                    type="button"
                    className="draft-clear-link"
                    onClick={handleReloadServerValues}
                    disabled={isSaving}
                  >
                    Reset
                  </button>
                </div>
              ) : null}

              {serverVersionChanged ? (
                <div className="modal-alert modal-alert--warning" role="status">
                  <div>
                    Controller configuration updated to v{device.config_version} during refresh.
                    Your edits remain intact.
                  </div>
                  <button
                    type="button"
                    className="draft-clear-link"
                    onClick={handleReloadServerValues}
                    disabled={isSaving}
                  >
                    Load v{device.config_version}
                  </button>
                </div>
              ) : null}

              {error ? (
                <div className="modal-alert modal-alert--warning" role="alert">
                  <div>
                    <strong>Live config fetch warning:</strong> {error}
                  </div>
                  <button type="button" className="retry-btn" onClick={handleRetryLoad}>
                    Retry
                  </button>
                </div>
              ) : null}

              {saveFeedback ? (
                <div
                  className={`modal-alert modal-alert--${saveFeedback.tone}`}
                  role={saveFeedback.tone === 'error' ? 'alert' : 'status'}
                >
                  <div>
                    <strong>{saveFeedback.title}:</strong> {saveFeedback.message}
                  </div>
                </div>
              ) : null}

              {loading ? (
                <div className="config-loading-note">
                  Loading desired and live device configuration...
                </div>
              ) : null}

              <div className="config-form-grid">
                <div className="form-field">
                  <label htmlFor={`${baseId}-device-name`} className="form-label">
                    Device Name <span className="form-required">*</span>
                  </label>
                  <input
                    id={`${baseId}-device-name`}
                    type="text"
                    className={`config-input ${fieldErrors.device_name ? 'config-input--error' : ''}`}
                    placeholder="e.g. AP-01"
                    value={formValues.device_name}
                    disabled={isSaving}
                    aria-invalid={Boolean(fieldErrors.device_name)}
                    onChange={(e) => handleFieldChange('device_name', e.target.value)}
                  />
                  {fieldErrors.device_name ? (
                    <p className="form-error-text">{fieldErrors.device_name}</p>
                  ) : null}
                </div>

                <div className="form-field">
                  <label htmlFor={`${baseId}-device-id`} className="form-label">
                    Device ID
                  </label>
                  <input
                    id={`${baseId}-device-id`}
                    type="text"
                    className="config-input config-input--readonly"
                    value={safeText(device?.device_id, '')}
                    readOnly
                    aria-readonly="true"
                  />
                </div>

                <div className="form-field">
                  <label htmlFor={`${baseId}-ssid`} className="form-label">
                    SSID <span className="form-required">*</span>
                  </label>
                  <input
                    id={`${baseId}-ssid`}
                    type="text"
                    className={`config-input ${fieldErrors.ssid ? 'config-input--error' : ''}`}
                    placeholder="e.g. Office_WiFi"
                    value={formValues.ssid}
                    disabled={isSaving}
                    aria-invalid={Boolean(fieldErrors.ssid)}
                    onChange={(e) => handleFieldChange('ssid', e.target.value)}
                  />
                  {fieldErrors.ssid ? (
                    <p className="form-error-text">{fieldErrors.ssid}</p>
                  ) : null}
                </div>

                <div className="form-field">
                  <label htmlFor={`${baseId}-vlan`} className="form-label">
                    VLAN ID <span className="form-required">*</span>
                  </label>
                  <input
                    id={`${baseId}-vlan`}
                    type="number"
                    min="1"
                    max="4094"
                    className={`config-input ${fieldErrors.vlan_id ? 'config-input--error' : ''}`}
                    placeholder="1 - 4094"
                    value={formValues.vlan_id}
                    disabled={isSaving}
                    aria-invalid={Boolean(fieldErrors.vlan_id)}
                    onChange={(e) => handleFieldChange('vlan_id', e.target.value)}
                  />
                  {fieldErrors.vlan_id ? (
                    <p className="form-error-text">{fieldErrors.vlan_id}</p>
                  ) : null}
                </div>

                <div className="form-field config-form-field--full">
                  <label htmlFor={`${baseId}-mac`} className="form-label">
                    MAC Address <span className="form-required">*</span>
                  </label>
                  <input
                    id={`${baseId}-mac`}
                    type="text"
                    className={`config-input config-input--mono ${fieldErrors.mac_address ? 'config-input--error' : ''}`}
                    placeholder="AA:BB:CC:DD:EE:FF"
                    value={formValues.mac_address}
                    disabled={isSaving}
                    aria-invalid={Boolean(fieldErrors.mac_address)}
                    onChange={(e) => handleFieldChange('mac_address', e.target.value)}
                  />
                  {fieldErrors.mac_address ? (
                    <p className="form-error-text">{fieldErrors.mac_address}</p>
                  ) : null}
                </div>

                <div className="form-field">
                  <label htmlFor={`${baseId}-location`} className="form-label">
                    Location
                  </label>
                  <input
                    id={`${baseId}-location`}
                    type="text"
                    className={`config-input ${fieldErrors.location ? 'config-input--error' : ''}`}
                    placeholder="e.g. Lab 2"
                    value={formValues.location}
                    disabled={isSaving}
                    aria-invalid={Boolean(fieldErrors.location)}
                    onChange={(e) => handleFieldChange('location', e.target.value)}
                  />
                  {fieldErrors.location ? (
                    <p className="form-error-text">{fieldErrors.location}</p>
                  ) : null}
                </div>

                <div className="form-field">
                  <label htmlFor={`${baseId}-device-type`} className="form-label">
                    Device Type
                  </label>
                  <input
                    id={`${baseId}-device-type`}
                    type="text"
                    list={`${baseId}-device-type-list`}
                    className={`config-input ${fieldErrors.device_type ? 'config-input--error' : ''}`}
                    placeholder="e.g. Access Point"
                    value={formValues.device_type}
                    disabled={isSaving}
                    aria-invalid={Boolean(fieldErrors.device_type)}
                    onChange={(e) => handleFieldChange('device_type', e.target.value)}
                  />
                  <datalist id={`${baseId}-device-type-list`}>
                    <option value="Access Point" />
                    <option value="Dual-Band AP" />
                    <option value="Wi-Fi 6 AP" />
                  </datalist>
                  {fieldErrors.device_type ? (
                    <p className="form-error-text">{fieldErrors.device_type}</p>
                  ) : null}
                </div>
              </div>

              <p className="config-readonly-hint">
                Device ID and Management IP (<code>{safeText(device?.management_ip)}</code>) are
                immutable controller identity fields and cannot be edited.
              </p>
            </div>

            <div className="config-panel-footer">
              <button
                type="button"
                className="secondary-action-btn"
                onClick={handleRequestClose}
                disabled={isSaving}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="primary-action-btn config-save-btn"
                disabled={isSaving}
              >
                <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                  <path
                    d="M4 3.5h9.5L16.5 6.5v10a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-12a1 1 0 0 1 1-1Z"
                    strokeLinejoin="round"
                  />
                  <path d="M6.5 3.5v4h6v-4M6.5 17.5v-5h7v5" />
                </svg>
                <span>{isSaving ? 'Saving...' : 'Save Changes'}</span>
              </button>
            </div>
          </form>
        ) : (
          <div className="config-panel-details">
            <div className="config-panel-body">
              <div className="config-panel-status-bar">
                <div className="config-panel-status-item">
                  <span className="config-panel-status-label">Health</span>
                  <StatusBadge label={healthMeta.label} tone={healthMeta.tone} />
                </div>
                <div className="config-panel-status-item">
                  <span className="config-panel-status-label">Sync</span>
                  <StatusBadge label={syncMeta.label} tone={syncMeta.tone} />
                </div>
              </div>

              {error ? (
                <div className="modal-alert modal-alert--error" role="alert">
                  <div>
                    <strong>Unable to fetch live details:</strong> {error}
                  </div>
                  <button type="button" className="retry-btn" onClick={handleRetryLoad}>
                    Retry
                  </button>
                </div>
              ) : null}

              {view?.last_error ? (
                <div className="modal-alert modal-alert--error" role="status">
                  <div>
                    <strong>Last Sync Error:</strong> {view.last_error}
                  </div>
                </div>
              ) : null}

              <dl className="config-detail-list">
                <div className="config-detail-row">
                  <dt>Device ID (Read-only)</dt>
                  <dd className="detail-field-value--mono">{safeText(device?.device_id)}</dd>
                </div>
                <div className="config-detail-row">
                  <dt>Device Name</dt>
                  <dd>{safeText(controllerCfg?.device_name ?? device?.device_name)}</dd>
                </div>
                <div className="config-detail-row">
                  <dt>Management IP (Read-only)</dt>
                  <dd>
                    <code className="ip-chip">{safeText(device?.management_ip)}</code>
                  </dd>
                </div>
                <div className="config-detail-row">
                  <dt>Location</dt>
                  <dd>{safeText(controllerCfg?.location ?? device?.location)}</dd>
                </div>
                <div className="config-detail-row">
                  <dt>Device Type</dt>
                  <dd>{safeText(controllerCfg?.device_type ?? device?.device_type)}</dd>
                </div>
                <div className="config-detail-row">
                  <dt>Desired Config Version</dt>
                  <dd>
                    <span className="version-pill">v{currentVersion}</span>
                  </dd>
                </div>
                <div className="config-detail-row">
                  <dt>Device Reachable (gRPC)</dt>
                  <dd>
                    {loading
                      ? 'Checking...'
                      : view
                        ? view.device_reachable
                          ? 'Reachable'
                          : 'Unreachable'
                        : '—'}
                  </dd>
                </div>
                <div className="config-detail-row">
                  <dt>Live Applied Version</dt>
                  <dd>
                    {liveDeviceCfg
                      ? `v${liveDeviceCfg.config_version}`
                      : view && !view.device_reachable
                        ? 'Unavailable (offline)'
                        : '—'}
                  </dd>
                </div>
                <div className="config-detail-row">
                  <dt>Last Successful Sync</dt>
                  <dd>{formatTimestamp(view?.last_successful_sync)}</dd>
                </div>
                <div className="config-detail-row">
                  <dt>Last Sync Attempt</dt>
                  <dd>{formatTimestamp(view?.last_sync_attempt)}</dd>
                </div>
                <div className="config-detail-row">
                  <dt>Last Config Update</dt>
                  <dd>{formatTimestamp(controllerCfg?.last_config_update)}</dd>
                </div>
              </dl>
            </div>

            <div className="config-panel-footer">
              <button
                type="button"
                className="secondary-action-btn"
                onClick={handleRequestClose}
              >
                Close
              </button>
              <button
                type="button"
                className="primary-action-btn"
                onClick={() => onChangeTab('configuration')}
              >
                Edit Configuration
              </button>
            </div>
          </div>
        )}
      </aside>

      <UnsavedChangesModal
        isOpen={confirmDiscardOpen}
        sourceLabel={`Configuration (${displayTitle})`}
        actionDescription="close the editor"
        onKeepEditing={() => setConfirmDiscardOpen(false)}
        onDiscard={handleConfirmDiscard}
      />
    </>
  );
}
