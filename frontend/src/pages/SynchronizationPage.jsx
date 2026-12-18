import { useMemo, useState } from 'react';
import ConfigurationSummaryCards from '../components/ConfigurationSummaryCards.jsx';
import DashboardHeader from '../components/DashboardHeader.jsx';
import LastSyncRecencyChart from '../components/LastSyncRecencyChart.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import SyncDetailModal from '../components/SyncDetailModal.jsx';
import SynchronizationStatusChart from '../components/SynchronizationStatusChart.jsx';
import VerticalVersionChart from '../components/VerticalVersionChart.jsx';
import {
  SYNC_FILTER_OPTIONS,
  filterSyncDevices,
  formatTimestamp,
  getSyncBadgeMeta,
  safeText,
} from '../utils/dashboardUtils.js';

const PAGE_SIZE = 10;

export default function SynchronizationPage({ dashboard, onNavigate }) {
  const {
    summary,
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
  const [syncFilter, setSyncFilter] = useState('ALL');
  const [currentPage, setCurrentPage] = useState(1);
  const [selectedViewDevice, setSelectedViewDevice] = useState(null);

  const filteredDevices = useMemo(
    () => filterSyncDevices(devices, { searchQuery, syncFilter }),
    [devices, searchQuery, syncFilter]
  );

  const totalPages = Math.max(1, Math.ceil(filteredDevices.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pageStartIndex = (safePage - 1) * PAGE_SIZE;
  const paginatedDevices = filteredDevices.slice(pageStartIndex, pageStartIndex + PAGE_SIZE);

  const hasActiveFilters = searchQuery.trim() !== '' || syncFilter !== 'ALL';

  const clearFilters = () => {
    setSearchQuery('');
    setSyncFilter('ALL');
    setCurrentPage(1);
  };

  const rangeStart = filteredDevices.length === 0 ? 0 : pageStartIndex + 1;
  const rangeEnd = pageStartIndex + paginatedDevices.length;

  return (
    <div className="synchronization-page">
      <DashboardHeader
        title="Synchronization"
        subtitle="View synchronization status, configuration versions, and sync insights for all devices."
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

      <ConfigurationSummaryCards summary={summary} loading={loading} />

      <section className="table-card sync-table-card" aria-label="Device Synchronization Status">
        <div className="config-table-toolbar">
          <h2 className="table-card-title">Device Synchronization Status</h2>

          <div className="config-toolbar-controls">
            <div className="search-input-wrapper config-search-wrapper">
              <span className="search-input-icon" aria-hidden="true">
                <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <circle cx="9" cy="9" r="5.5" />
                  <path d="M13.5 13.5 17 17" strokeLinecap="round" />
                </svg>
              </span>
              <input
                type="search"
                className="devices-search-input"
                aria-label="Search synchronization devices"
                placeholder="Search by Device Name, ID or IP..."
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
                aria-label="Filter by synchronization status"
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
            <p className="table-state-title">Unable to load synchronization status</p>
            <p className="table-state-desc">{error}</p>
            <button type="button" className="retry-btn" onClick={refreshNow}>
              Retry
            </button>
          </div>
        ) : loading && devices.length === 0 ? (
          <div className="table-state-box">
            <p className="table-state-title">Loading device synchronization status...</p>
            <p className="table-state-desc">
              Fetching device inventory, configuration versions, and sync timestamps from the
              controller.
            </p>
          </div>
        ) : devices.length === 0 ? (
          <div className="table-state-box">
            <p className="table-state-title">No devices registered yet</p>
            <p className="table-state-desc">
              Register an access point on the Devices page to inspect synchronization status and
              configuration version alignment.
            </p>
            <button
              type="button"
              className="primary-action-btn"
              onClick={() => onNavigate('devices')}
            >
              Go to Devices
            </button>
          </div>
        ) : filteredDevices.length === 0 ? (
          <div className="table-state-box">
            <p className="table-state-title">No matching synchronization records</p>
            <p className="table-state-desc">
              Try adjusting your search query or synchronization status filter.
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
                    <th>Device ID</th>
                    <th>Device Name</th>
                    <th>Management IP</th>
                    <th>Config Version</th>
                    <th>Sync Status</th>
                    <th>Last Applied Config</th>
                    <th>Last Successful Sync</th>
                    <th className="table-col-actions">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {paginatedDevices.map((device, index) => {
                    const syncMeta = getSyncBadgeMeta(device.sync_status);
                    const rowNumber = pageStartIndex + index + 1;

                    return (
                      <tr key={device.id ?? device.device_id}>
                        <td className="table-cell-index">{rowNumber}</td>
                        <td>
                          <span className="device-name-primary">{safeText(device.device_id)}</span>
                        </td>
                        <td>{safeText(device.device_name)}</td>
                        <td>
                          <code className="ip-chip">{safeText(device.management_ip)}</code>
                        </td>
                        <td>
                          <span className="version-pill">
                            {device.config_version !== null && device.config_version !== undefined
                              ? `v${device.config_version}`
                              : '—'}
                          </span>
                        </td>
                        <td>
                          <StatusBadge label={syncMeta.label} tone={syncMeta.tone} />
                        </td>
                        <td
                          className="table-cell-time"
                          title="Backend does not expose a separate applied-config timestamp field"
                        >
                          —
                        </td>
                        <td className="table-cell-time">
                          {formatTimestamp(device.last_successful_sync)}
                        </td>
                        <td className="table-col-actions">
                          <button
                            type="button"
                            className="row-view-btn"
                            onClick={() => setSelectedViewDevice(device)}
                            aria-label={`View synchronization details for ${device.device_id}`}
                          >
                            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                              <path d="M2.2 10s2.9-5 7.8-5 7.8 5 7.8 5-2.9 5-7.8 5-7.8-5-7.8-5Z" />
                              <circle cx="10" cy="10" r="2.3" />
                            </svg>
                            <span>View</span>
                          </button>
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

      <section className="charts-grid sync-charts-grid" aria-label="Synchronization insights charts">
        <SynchronizationStatusChart
          summary={summary}
          loading={loading}
          title="Sync Status Distribution"
          subtitle="Controller desired vs device applied state"
          totalLabel="Devices"
        />
        <VerticalVersionChart devices={devices} loading={loading} />
        <LastSyncRecencyChart
          devices={devices}
          loading={loading}
          lastUpdated={lastUpdated}
        />
      </section>

      {selectedViewDevice ? (
        <SyncDetailModal
          key={selectedViewDevice.id}
          device={selectedViewDevice}
          onClose={() => setSelectedViewDevice(null)}
        />
      ) : null}
    </div>
  );
}
