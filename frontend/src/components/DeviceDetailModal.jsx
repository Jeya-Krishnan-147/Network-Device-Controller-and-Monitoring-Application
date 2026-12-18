import { useCallback, useEffect, useId, useState } from 'react';
import { fetchDeviceDetail } from '../services/controllerApi.js';
import {
  formatTimestamp,
  getHealthBadgeMeta,
  getSyncBadgeMeta,
  safeText,
} from '../utils/dashboardUtils.js';
import ModalDialog from './ModalDialog.jsx';
import StatusBadge from './StatusBadge.jsx';

export default function DeviceDetailModal({ device, onClose }) {
  const [fetchState, setFetchState] = useState({
    loading: true,
    detail: null,
    error: null,
  });
  const [reloadToken, setReloadToken] = useState(0);

  const titleId = useId();
  const descId = useId();

  const handleRetry = useCallback(() => {
    setFetchState({ loading: true, detail: null, error: null });
    setReloadToken((prev) => prev + 1);
  }, []);

  useEffect(() => {
    if (!device?.id) {
      return undefined;
    }

    const controller = new AbortController();

    fetchDeviceDetail(device.id, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) {
          setFetchState({ loading: false, detail: data, error: null });
        }
      })
      .catch((err) => {
        if (err?.name === 'AbortError' || controller.signal.aborted) {
          return;
        }
        setFetchState({
          loading: false,
          detail: null,
          error: err?.message || 'Unable to load device details from controller.',
        });
      });

    return () => {
      controller.abort();
    };
  }, [device?.id, reloadToken]);

  const { loading, detail, error } = fetchState;
  const config = detail?.desired_configuration ?? null;
  const syncState = detail?.sync_state ?? null;

  const displayName = config?.device_name ?? device?.device_name ?? null;
  const displayDeviceId = detail?.device_id ?? device?.device_id;
  const displayIp = detail?.management_ip ?? device?.management_ip;
  const healthStatus = detail?.health_status ?? device?.health_status;
  const syncStatus = syncState?.sync_status ?? device?.sync_status;
  const configVersion = config?.config_version ?? device?.config_version ?? 0;

  const healthMeta = getHealthBadgeMeta(healthStatus);
  const syncMeta = getSyncBadgeMeta(syncStatus);

  const detailFields = detail
    ? [
        { label: 'Device ID', value: safeText(detail.device_id), mono: true },
        { label: 'Device Name', value: safeText(config?.device_name) },
        { label: 'Management IP', value: safeText(detail.management_ip), mono: true },
        { label: 'Configuration Version', value: `v${configVersion}` },
        { label: 'SSID', value: safeText(config?.ssid) },
        {
          label: 'VLAN',
          value:
            config?.vlan_id !== null && config?.vlan_id !== undefined
              ? String(config.vlan_id)
              : '—',
        },
        { label: 'MAC Address', value: safeText(config?.mac_address), mono: true },
        { label: 'Location', value: safeText(config?.location) },
        ...(config?.device_type
          ? [{ label: 'Device Type', value: safeText(config.device_type) }]
          : []),
        {
          label: 'Last Successful Sync',
          value: formatTimestamp(syncState?.last_successful_sync),
        },
        {
          label: 'Last Sync Attempt',
          value: formatTimestamp(syncState?.last_sync_attempt),
        },
        { label: 'Registered At', value: formatTimestamp(detail.created_at) },
        { label: 'Updated At', value: formatTimestamp(detail.updated_at) },
      ]
    : [];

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
              <rect x="3" y="4" width="18" height="6" rx="1.5" />
              <rect x="3" y="14" width="18" height="6" rx="1.5" />
              <circle cx="7" cy="7" r="1" fill="currentColor" stroke="none" />
              <circle cx="7" cy="17" r="1" fill="currentColor" stroke="none" />
            </svg>
          </div>
          <div>
            <h2 id={titleId} className="modal-title">
              {displayName ? `${displayName} (${displayDeviceId})` : safeText(displayDeviceId)}
            </h2>
            <p id={descId} className="modal-subtitle">
              Controller device record and desired configuration details
            </p>
          </div>
        </div>

        <button
          type="button"
          className="modal-close-btn"
          onClick={onClose}
          aria-label="Close device details modal"
        >
          ✕
        </button>
      </div>

      <div className="modal-body">
        <div className="detail-status-strip">
          <div className="detail-status-item">
            <span className="detail-status-label">Management IP</span>
            <code className="ip-chip">{safeText(displayIp)}</code>
          </div>
          <div className="detail-status-item">
            <span className="detail-status-label">Health Status</span>
            <StatusBadge label={healthMeta.label} tone={healthMeta.tone} />
          </div>
          <div className="detail-status-item">
            <span className="detail-status-label">Sync Status</span>
            <StatusBadge label={syncMeta.label} tone={syncMeta.tone} />
          </div>
        </div>

        {loading ? (
          <div className="modal-state-box">
            <p className="table-state-title">Loading device details...</p>
            <p className="table-state-desc">
              Fetching full controller record and desired configuration from FastAPI.
            </p>
          </div>
        ) : error ? (
          <div className="modal-alert modal-alert--error" role="alert">
            <div>
              <strong>Unable to fetch device details:</strong> {error}
            </div>
            <button type="button" className="retry-btn" onClick={handleRetry}>
              Retry
            </button>
          </div>
        ) : detail ? (
          <>
            <dl className="detail-fields-grid">
              {detailFields.map((field) => (
                <div key={field.label} className="detail-field-card">
                  <dt className="detail-field-label">{field.label}</dt>
                  <dd className={`detail-field-value ${field.mono ? 'detail-field-value--mono' : ''}`}>
                    {field.value}
                  </dd>
                </div>
              ))}
            </dl>

            {syncState?.last_error ? (
              <div className="modal-alert modal-alert--warning" role="status">
                <strong>Last Sync Error:</strong> {syncState.last_error}
              </div>
            ) : null}
          </>
        ) : null}
      </div>

      <div className="modal-footer">
        <button type="button" className="primary-action-btn" onClick={onClose}>
          Close
        </button>
      </div>
    </ModalDialog>
  );
}
