import { useEffect, useRef, useState } from 'react';
import {
  formatTimestamp,
  getHealthBadgeMeta,
  getSyncBadgeMeta,
  safeText,
} from '../utils/dashboardUtils.js';

function StatusBadge({ label, tone }) {
  return (
    <span className={`status-badge status-badge--${tone}`}>
      <span className="status-badge-dot" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

export default function RegisteredDevicesTable({
  devices,
  loading,
  error,
  onRetry,
  onNavigate,
}) {
  const [openMenuId, setOpenMenuId] = useState(null);
  const tableContainerRef = useRef(null);

  useEffect(() => {
    if (openMenuId === null) {
      return undefined;
    }

    const handleOutsideClick = (event) => {
      if (tableContainerRef.current && !tableContainerRef.current.contains(event.target)) {
        setOpenMenuId(null);
      }
    };

    const handleEscape = (event) => {
      if (event.key === 'Escape') {
        setOpenMenuId(null);
      }
    };

    document.addEventListener('mousedown', handleOutsideClick);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleOutsideClick);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [openMenuId]);

  return (
    <section className="table-card" ref={tableContainerRef} aria-label="Registered Devices">
      <div className="table-card-header">
        <div>
          <h2 className="table-card-title">Registered Devices</h2>
          <p className="table-card-subtitle">
            {devices.length > 0
              ? `Showing ${devices.length} registered access ${devices.length === 1 ? 'point' : 'points'}`
              : 'Live inventory managed by the NetPilot controller'}
          </p>
        </div>

        <button
          type="button"
          className="view-all-btn"
          onClick={() => onNavigate('devices')}
        >
          <span>View All Devices</span>
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
            <path d="M7.5 4.5 13 10l-5.5 5.5" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>

      {error && devices.length === 0 ? (
        <div className="table-state-box table-state-box--error" role="alert">
          <p className="table-state-title">Unable to load registered devices</p>
          <p className="table-state-desc">{error}</p>
          <button type="button" className="retry-btn" onClick={onRetry}>
            Retry
          </button>
        </div>
      ) : loading && devices.length === 0 ? (
        <div className="table-state-box">
          <p className="table-state-title">Loading registered devices...</p>
          <p className="table-state-desc">
            Fetching device inventory and desired configuration metadata from the controller.
          </p>
        </div>
      ) : devices.length === 0 ? (
        <div className="table-state-box">
          <p className="table-state-title">No devices registered yet</p>
          <p className="table-state-desc">
            Onboard a simulated access point via the Devices section to monitor its health and configuration sync.
          </p>
          <button
            type="button"
            className="primary-action-btn"
            onClick={() => onNavigate('devices')}
          >
            Go to Devices
          </button>
        </div>
      ) : (
        <div className="table-scroll">
          <table className="devices-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Device Name</th>
                <th>Management IP</th>
                <th>SSID</th>
                <th>VLAN</th>
                <th>Health</th>
                <th>Sync Status</th>
                <th>Config Version</th>
                <th>Last Seen</th>
                <th className="table-col-actions">Actions</th>
              </tr>
            </thead>
            <tbody>
              {devices.map((device, index) => {
                const healthMeta = getHealthBadgeMeta(device.health_status);
                const syncMeta = getSyncBadgeMeta(device.sync_status);
                const isMenuOpen = openMenuId === device.id;

                return (
                  <tr key={device.id ?? device.device_id}>
                    <td className="table-cell-index">{index + 1}</td>
                    <td>
                      <div className="device-name-cell">
                        <span className="device-name-primary">
                          {safeText(device.device_name)}
                        </span>
                        <span className="device-name-id">{safeText(device.device_id)}</span>
                      </div>
                    </td>
                    <td>
                      <code className="ip-chip">{safeText(device.management_ip)}</code>
                    </td>
                    <td>{safeText(device.ssid)}</td>
                    <td>
                      {device.vlan_id !== null && device.vlan_id !== undefined
                        ? device.vlan_id
                        : '—'}
                    </td>
                    <td>
                      <StatusBadge label={healthMeta.label} tone={healthMeta.tone} />
                    </td>
                    <td>
                      <StatusBadge label={syncMeta.label} tone={syncMeta.tone} />
                    </td>
                    <td>
                      <span className="version-pill">
                        {device.config_version !== null && device.config_version !== undefined
                          ? `v${device.config_version}`
                          : '—'}
                      </span>
                    </td>
                    <td className="table-cell-time">{formatTimestamp(device.last_seen)}</td>
                    <td className="table-col-actions">
                      <div className="row-actions-wrapper">
                        <button
                          type="button"
                          className="row-actions-trigger"
                          aria-haspopup="menu"
                          aria-expanded={isMenuOpen}
                          aria-label={`Actions for ${device.device_id}`}
                          onClick={() =>
                            setOpenMenuId((prev) => (prev === device.id ? null : device.id))
                          }
                        >
                          <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
                            <circle cx="10" cy="4.5" r="1.5" />
                            <circle cx="10" cy="10" r="1.5" />
                            <circle cx="10" cy="15.5" r="1.5" />
                          </svg>
                        </button>

                        {isMenuOpen ? (
                          <div className="row-actions-menu" role="menu">
                            <button
                              type="button"
                              role="menuitem"
                              onClick={() => {
                                setOpenMenuId(null);
                                onNavigate('devices');
                              }}
                            >
                              View in Devices
                            </button>
                            <button
                              type="button"
                              role="menuitem"
                              onClick={() => {
                                setOpenMenuId(null);
                                onNavigate('configuration');
                              }}
                            >
                              Configure Device
                            </button>
                            <button
                              type="button"
                              role="menuitem"
                              onClick={() => {
                                setOpenMenuId(null);
                                onNavigate('synchronization');
                              }}
                            >
                              Check Sync Status
                            </button>
                            <button
                              type="button"
                              role="menuitem"
                              onClick={() => {
                                setOpenMenuId(null);
                                onNavigate('health');
                              }}
                            >
                              Inspect Health
                            </button>
                          </div>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
