import { useMemo, useState } from 'react';
import DashboardHeader from '../components/DashboardHeader.jsx';
import DeleteDeviceModal from '../components/DeleteDeviceModal.jsx';
import DeviceDetailModal from '../components/DeviceDetailModal.jsx';
import RegisterDeviceModal from '../components/RegisterDeviceModal.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import {
  HEALTH_FILTER_OPTIONS,
  SYNC_FILTER_OPTIONS,
  filterDevices,
  getHealthBadgeMeta,
  getSyncBadgeMeta,
  safeText,
} from '../utils/dashboardUtils.js';
import { loadRegisterDraft } from '../utils/formDraftStorage.js';

const PAGE_SIZE = 10;

export default function DevicesPage({ dashboard, onDirtyStateChange }) {
  const {
    devices,
    loading,
    isRefreshing,
    error,
    lastUpdated,
    refreshIntervalSeconds,
    setRefreshIntervalSeconds,
    refreshNow,
  } = dashboard;

  const [searchQuery, setSearchQuery] = useState('');
  const [healthFilter, setHealthFilter] = useState('ALL');
  const [syncFilter, setSyncFilter] = useState('ALL');
  const [currentPage, setCurrentPage] = useState(1);

  const [registerModalOpen, setRegisterModalOpen] = useState(() =>
    Boolean(loadRegisterDraft())
  );
  const [selectedViewDevice, setSelectedViewDevice] = useState(null);
  const [selectedDeleteDevice, setSelectedDeleteDevice] = useState(null);
  const [feedbackBanner, setFeedbackBanner] = useState(null);

  const filteredDevices = useMemo(
    () => filterDevices(devices, { searchQuery, healthFilter, syncFilter }),
    [devices, searchQuery, healthFilter, syncFilter]
  );

  const totalPages = Math.max(1, Math.ceil(filteredDevices.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pageStartIndex = (safePage - 1) * PAGE_SIZE;
  const paginatedDevices = filteredDevices.slice(pageStartIndex, pageStartIndex + PAGE_SIZE);

  const hasActiveFilters =
    searchQuery.trim() !== '' || healthFilter !== 'ALL' || syncFilter !== 'ALL';

  const clearFilters = () => {
    setSearchQuery('');
    setHealthFilter('ALL');
    setSyncFilter('ALL');
    setCurrentPage(1);
  };

  const handleRegistered = async (createdDevice) => {
    setRegisterModalOpen(false);
    setCurrentPage(1);
    const label = createdDevice?.desired_configuration?.device_name
      ? `${createdDevice.desired_configuration.device_name} (${createdDevice.device_id})`
      : createdDevice?.device_id || createdDevice?.management_ip;
    setFeedbackBanner({
      type: 'success',
      message: `Device ${label} registered at ${createdDevice?.management_ip}.`,
    });
    await refreshNow();
  };

  const handleDeleted = async (deleteResult, device) => {
    setSelectedDeleteDevice(null);
    const deletedId = deleteResult?.device_id || device?.device_id || 'device';
    setFeedbackBanner({
      type: 'success',
      message: `Removed controller registration for ${deletedId} (${device?.management_ip}).`,
    });
    await refreshNow();
  };

  const rangeStart = filteredDevices.length === 0 ? 0 : pageStartIndex + 1;
  const rangeEnd = pageStartIndex + paginatedDevices.length;

  return (
    <div className="devices-page">
      <DashboardHeader
        title="Devices"
        subtitle="Register, view and manage network devices."
        lastUpdated={lastUpdated}
        refreshIntervalSeconds={refreshIntervalSeconds}
        onChangeRefreshInterval={setRefreshIntervalSeconds}
        onRefreshNow={refreshNow}
        isRefreshing={isRefreshing}
      />

      {error && devices.length > 0 ? (
        <div className="error-banner" role="alert">
          <div className="error-banner-content">
            <strong>Refresh failed:</strong> {error}
          </div>
          <button type="button" className="retry-btn" onClick={refreshNow}>
            Retry Now
          </button>
        </div>
      ) : null}

      {feedbackBanner ? (
        <div className="success-banner" role="status">
          <div className="success-banner-content">
            <span className="success-banner-dot" aria-hidden="true" />
            <span>{feedbackBanner.message}</span>
          </div>
          <button
            type="button"
            className="banner-dismiss-btn"
            onClick={() => setFeedbackBanner(null)}
            aria-label="Dismiss notification"
          >
            ✕
          </button>
        </div>
      ) : null}

      <section className="table-card" aria-label="Registered Devices Inventory">
        <div className="devices-toolbar">
          <div className="devices-toolbar-left">
            <button
              type="button"
              className="primary-action-btn register-device-btn"
              onClick={() => setRegisterModalOpen(true)}
            >
              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <path d="M10 4.5v11M4.5 10h11" strokeLinecap="round" />
              </svg>
              <span>Register Device</span>
            </button>
          </div>

          <div className="devices-toolbar-controls">
            <div className="search-input-wrapper">
              <span className="search-input-icon" aria-hidden="true">
                <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <circle cx="9" cy="9" r="5.5" />
                  <path d="M13.5 13.5 17 17" strokeLinecap="round" />
                </svg>
              </span>
              <input
                type="search"
                className="devices-search-input"
                aria-label="Search devices"
                placeholder="Search by Device Name, ID, IP or SSID..."
                value={searchQuery}
                onChange={(event) => {
                  setSearchQuery(event.target.value);
                  setCurrentPage(1);
                }}
              />
              {searchQuery ? (
                <button
                  type="button"
                  className="search-clear-btn"
                  onClick={() => {
                    setSearchQuery('');
                    setCurrentPage(1);
                  }}
                  aria-label="Clear search"
                >
                  ✕
                </button>
              ) : null}
            </div>

            <label className="filter-select-group">
              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                <path d="M3.5 5h13l-5 5.6v4.2l-3 1.4v-5.6L3.5 5Z" strokeLinejoin="round" />
              </svg>
              <select
                className="filter-select"
                aria-label="Filter by health status"
                value={healthFilter}
                onChange={(event) => {
                  setHealthFilter(event.target.value);
                  setCurrentPage(1);
                }}
              >
                {HEALTH_FILTER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="filter-select-group">
              <select
                className="filter-select"
                aria-label="Filter by sync status"
                value={syncFilter}
                onChange={(event) => {
                  setSyncFilter(event.target.value);
                  setCurrentPage(1);
                }}
              >
                {SYNC_FILTER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>

        {error && devices.length === 0 ? (
          <div className="table-state-box table-state-box--error" role="alert">
            <p className="table-state-title">Unable to load devices</p>
            <p className="table-state-desc">{error}</p>
            <button type="button" className="retry-btn" onClick={refreshNow}>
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
              Register a simulated access point by its management IP so NetPilot can monitor health
              and manage configuration synchronization over gRPC.
            </p>
            <button
              type="button"
              className="primary-action-btn"
              onClick={() => setRegisterModalOpen(true)}
            >
              + Register Device
            </button>
          </div>
        ) : filteredDevices.length === 0 ? (
          <div className="table-state-box">
            <p className="table-state-title">No matching devices found</p>
            <p className="table-state-desc">
              Try adjusting your search query or health/sync filters.
            </p>
            {hasActiveFilters ? (
              <button
                type="button"
                className="secondary-action-btn"
                onClick={clearFilters}
              >
                Clear Filters
              </button>
            ) : null}
          </div>
        ) : (
          <>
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
                    <th className="table-col-actions">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {paginatedDevices.map((device, index) => {
                    const healthMeta = getHealthBadgeMeta(device.health_status);
                    const syncMeta = getSyncBadgeMeta(device.sync_status);
                    const rowNumber = pageStartIndex + index + 1;

                    return (
                      <tr key={device.id ?? device.device_id}>
                        <td className="table-cell-index">{rowNumber}</td>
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
                        <td className="table-col-actions">
                          <div className="table-action-buttons">
                            <button
                              type="button"
                              className="row-view-btn"
                              onClick={() => setSelectedViewDevice(device)}
                              aria-label={`View details for ${device.device_id}`}
                            >
                              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                                <path d="M2.2 10s2.9-5 7.8-5 7.8 5 7.8 5-2.9 5-7.8 5-7.8-5-7.8-5Z" />
                                <circle cx="10" cy="10" r="2.3" />
                              </svg>
                              <span>View</span>
                            </button>

                            <button
                              type="button"
                              className="row-delete-btn"
                              onClick={() => setSelectedDeleteDevice(device)}
                              aria-label={`Remove ${device.device_id}`}
                              title="Remove device registration"
                            >
                              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                                <path
                                  d="M4 6h12M8 6V4h4v2m-6 0 .8 10h6.4L14 6"
                                  strokeLinecap="round"
                                  strokeLinejoin="round"
                                />
                              </svg>
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="table-footer">
              <div className="table-footer-count">
                Showing {rangeStart} – {rangeEnd} of {filteredDevices.length}{' '}
                {filteredDevices.length === 1 ? 'device' : 'devices'}
                {hasActiveFilters && filteredDevices.length !== devices.length
                  ? ` (filtered from ${devices.length})`
                  : ''}
              </div>

              <div className="table-pagination" aria-label="Pagination">
                <button
                  type="button"
                  className="pagination-btn"
                  disabled={safePage <= 1}
                  onClick={() => setCurrentPage((prev) => Math.max(1, prev - 1))}
                  aria-label="Previous page"
                >
                  ‹
                </button>
                <span className="pagination-page-indicator" aria-current="page">
                  {safePage}
                </span>
                <button
                  type="button"
                  className="pagination-btn"
                  disabled={safePage >= totalPages}
                  onClick={() => setCurrentPage((prev) => Math.min(totalPages, prev + 1))}
                  aria-label="Next page"
                >
                  ›
                </button>
              </div>
            </div>
          </>
        )}
      </section>

      {registerModalOpen ? (
        <RegisterDeviceModal
          onClose={() => setRegisterModalOpen(false)}
          onRegistered={handleRegistered}
          onDirtyChange={onDirtyStateChange}
        />
      ) : null}

      {selectedViewDevice ? (
        <DeviceDetailModal
          key={selectedViewDevice.id}
          device={selectedViewDevice}
          onClose={() => setSelectedViewDevice(null)}
        />
      ) : null}

      {selectedDeleteDevice ? (
        <DeleteDeviceModal
          key={selectedDeleteDevice.id}
          device={selectedDeleteDevice}
          onClose={() => setSelectedDeleteDevice(null)}
          onDeleted={handleDeleted}
        />
      ) : null}
    </div>
  );
}
