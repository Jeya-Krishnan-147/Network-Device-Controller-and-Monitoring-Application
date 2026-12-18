import { useCallback, useEffect, useId, useState } from 'react';
import {
  fetchDeviceConfiguration,
  fetchDeviceDetail,
} from '../services/controllerApi.js';
import {
  formatTimestamp,
  getHealthBadgeMeta,
  getSyncBadgeMeta,
  safeText,
} from '../utils/dashboardUtils.js';
import ModalDialog from './ModalDialog.jsx';
import StatusBadge from './StatusBadge.jsx';

function ConfigComparisonGrid({ config, versionLabel, emptyText }) {
  if (!config) {
    return <p className="sync-unavailable-note">{emptyText}</p>;
  }

  const rows = [
    { label: 'Device Name', value: safeText(config.device_name) },
    { label: 'SSID', value: safeText(config.ssid) },
    {
      label: 'VLAN ID',
      value:
        config.vlan_id !== null && config.vlan_id !== undefined
          ? String(config.vlan_id)
          : '—',
    },
    { label: 'MAC Address', value: safeText(config.mac_address), mono: true },
    { label: 'Location', value: safeText(config.location) },
    { label: 'Device Type', value: safeText(config.device_type) },
    { label: versionLabel, value: `v${config.config_version ?? 0}` },
  ];

  return (
    <dl className="sync-compare-grid">
      {rows.map((item) => (
        <div key={item.label} className="sync-compare-item">
          <dt>{item.label}</dt>
          <dd className={item.mono ? 'detail-field-value--mono' : ''}>{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function SyncDetailModal({ device, onClose }) {
  const [fetchState, setFetchState] = useState({
    loading: true,
    detail: null,
    configView: null,
    error: null,
  });
  const [reloadToken, setReloadToken] = useState(0);

  const titleId = useId();
  const descId = useId();

  const handleRetry = useCallback(() => {
    setFetchState({ loading: true, detail: null, configView: null, error: null });
    setReloadToken((prev) => prev + 1);
  }, []);

  useEffect(() => {
    if (!device?.id) {
      return undefined;
    }

    const controller = new AbortController();

    Promise.all([
      fetchDeviceDetail(device.id, { signal: controller.signal }),
      fetchDeviceConfiguration(device.id, { signal: controller.signal }),
    ])
      .then(([detail, configView]) => {
        if (!controller.signal.aborted) {
          setFetchState({ loading: false, detail, configView, error: null });
        }
      })
      .catch((err) => {
        if (err?.name === 'AbortError' || controller.signal.aborted) {
          return;
        }
        setFetchState({
          loading: false,
          detail: null,
          configView: null,
          error: err?.message || 'Unable to load synchronization details from controller.',
        });
      });

    return () => {
      controller.abort();
    };
  }, [device?.id, reloadToken]);

  const { loading, detail, configView, error } = fetchState;
  const desiredCfg =
    configView?.controller_configuration ?? detail?.desired_configuration ?? null;
  const liveCfg = configView?.device_configuration ?? null;
  const deviceReachable = Boolean(configView?.device_reachable);

  const syncStatus =
    configView?.sync_status ?? detail?.sync_state?.sync_status ?? device?.sync_status;
  const healthStatus = detail?.health_status ?? device?.health_status;
  const lastSyncAttempt =
    configView?.last_sync_attempt ?? detail?.sync_state?.last_sync_attempt;
  const lastSuccessfulSync =
    configView?.last_successful_sync ?? detail?.sync_state?.last_successful_sync;
  const lastError = configView?.last_error ?? detail?.sync_state?.last_error;

  const displayName = desiredCfg?.device_name ?? device?.device_name ?? null;
  const displayDeviceId = detail?.device_id ?? configView?.device_id ?? device?.device_id;
  const displayIp = detail?.management_ip ?? device?.management_ip;

  const syncMeta = getSyncBadgeMeta(syncStatus);
  const healthMeta = getHealthBadgeMeta(healthStatus);

  return (
    <ModalDialog
      isOpen
      onClose={onClose}
      titleId={titleId}
      descriptionId={descId}
      size="lg"
    >
      <div className="modal-header">
        <div className="modal-header-main">
          <div className="modal-icon-badge modal-icon-badge--blue" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9">
              <path d="M21 12a9 9 0 0 0-15.5-6.3L3 8" />
              <path d="M3 3v5h5" />
              <path d="M3 12a9 9 0 0 0 15.5 6.3L21 16" />
              <path d="M16 16h5v5" />
            </svg>
          </div>
          <div>
            <h2 id={titleId} className="modal-title">
              {displayName ? `${displayName} (${displayDeviceId})` : safeText(displayDeviceId)}
            </h2>
            <p id={descId} className="modal-subtitle">
              Synchronization state, desired configuration, and live device configuration
            </p>
          </div>
        </div>

        <button
          type="button"
          className="modal-close-btn"
          onClick={onClose}
          aria-label="Close synchronization details modal"
        >
          ✕
        </button>
      </div>

      <div className="modal-body">
        <div className="detail-status-strip">
          <div className="detail-status-item">
            <span className="detail-status-label">Device ID</span>
            <strong className="detail-field-value--mono">{safeText(displayDeviceId)}</strong>
          </div>
          <div className="detail-status-item">
            <span className="detail-status-label">Management IP</span>
            <code className="ip-chip">{safeText(displayIp)}</code>
          </div>
          <div className="detail-status-item">
            <span className="detail-status-label">Sync Status</span>
            <StatusBadge label={syncMeta.label} tone={syncMeta.tone} />
          </div>
          <div className="detail-status-item">
            <span className="detail-status-label">Health</span>
            <StatusBadge label={healthMeta.label} tone={healthMeta.tone} />
          </div>
        </div>

        {loading ? (
          <div className="modal-state-box">
            <p className="table-state-title">Loading synchronization details...</p>
            <p className="table-state-desc">
              Fetching desired configuration, sync timestamps, and live device state via FastAPI.
            </p>
          </div>
        ) : error ? (
          <div className="modal-alert modal-alert--error" role="alert">
            <div>
              <strong>Unable to fetch synchronization details:</strong> {error}
            </div>
            <button type="button" className="retry-btn" onClick={handleRetry}>
              Retry
            </button>
          </div>
        ) : (
          <>
            <dl className="detail-fields-grid">
              <div className="detail-field-card">
                <dt className="detail-field-label">Desired Config Version</dt>
                <dd className="detail-field-value">
                  <span className="version-pill">v{desiredCfg?.config_version ?? 0}</span>
                </dd>
              </div>
              <div className="detail-field-card">
                <dt className="detail-field-label">Live Applied Version (gRPC)</dt>
                <dd className="detail-field-value">
                  {deviceReachable && liveCfg
                    ? `v${liveCfg.config_version ?? 0}`
                    : 'Unavailable (unreachable)'}
                </dd>
              </div>
              <div className="detail-field-card">
                <dt className="detail-field-label">Last Sync Attempt</dt>
                <dd className="detail-field-value">{formatTimestamp(lastSyncAttempt)}</dd>
              </div>
              <div className="detail-field-card">
                <dt className="detail-field-label">Last Successful Sync</dt>
                <dd className="detail-field-value">{formatTimestamp(lastSuccessfulSync)}</dd>
              </div>
            </dl>

            {lastError ? (
              <div className="modal-alert modal-alert--error" role="status">
                <div>
                  <strong>Last Synchronization Error:</strong> {lastError}
                </div>
              </div>
            ) : null}

            <div className="sync-compare-sections">
              <section className="sync-compare-box" aria-label="Controller Desired Configuration">
                <div className="sync-compare-box-header">
                  <h3>Controller Desired Configuration</h3>
                  <span className="sync-source-pill">Controller SQLite</span>
                </div>
                <ConfigComparisonGrid
                  config={desiredCfg}
                  versionLabel="Desired Version"
                  emptyText="No controller desired configuration stored yet."
                />
              </section>

              <section className="sync-compare-box" aria-label="Device Applied Configuration">
                <div className="sync-compare-box-header">
                  <h3>Device Applied Configuration</h3>
                  <span
                    className={`sync-source-pill ${
                      deviceReachable ? 'sync-source-pill--live' : 'sync-source-pill--offline'
                    }`}
                  >
                    {deviceReachable ? 'Live via gRPC' : 'Unreachable'}
                  </span>
                </div>
                <ConfigComparisonGrid
                  config={deviceReachable ? liveCfg : null}
                  versionLabel="Applied Version"
                  emptyText="Live device configuration is unavailable because the device could not be reached over gRPC."
                />
              </section>
            </div>
          </>
        )}
      </div>

      <div className="modal-footer">
        <button type="button" className="primary-action-btn" onClick={onClose}>
          Close
        </button>
      </div>
    </ModalDialog>
  );
}
