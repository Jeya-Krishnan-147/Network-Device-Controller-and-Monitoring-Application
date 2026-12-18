import { useMemo, useState } from 'react';
import DashboardHeader from '../components/DashboardHeader.jsx';
import DeviceHealthOverviewCards from '../components/DeviceHealthOverviewCards.jsx';
import DonutChart from '../components/DonutChart.jsx';
import HealthStateBarChart from '../components/HealthStateBarChart.jsx';
import HealthSummaryCards from '../components/HealthSummaryCards.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import {
  HEALTH_STATUS_FILTER_OPTIONS,
  buildHealthStateDistribution,
  filterHealthDevices,
  formatTimestamp,
  getHealthBadgeMeta,
  safeText,
} from '../utils/dashboardUtils.js';

const PAGE_SIZE = 10;

export default function HealthPage({ dashboard, onNavigate }) {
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
  const [healthFilter, setHealthFilter] = useState('ALL');
  const [currentPage, setCurrentPage] = useState(1);

  const healthSegments = useMemo(
    () => buildHealthStateDistribution(summary),
    [summary]
  );

  const filteredDevices = useMemo(
    () => filterHealthDevices(devices, { searchQuery, healthFilter }),
    [devices, searchQuery, healthFilter]
  );

  const totalPages = Math.max(1, Math.ceil(filteredDevices.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pageStartIndex = (safePage - 1) * PAGE_SIZE;
  const paginatedDevices = filteredDevices.slice(pageStartIndex, pageStartIndex + PAGE_SIZE);

  const hasActiveFilters = searchQuery.trim() !== '' || healthFilter !== 'ALL';

  const clearFilters = () => {
    setSearchQuery('');
    setHealthFilter('ALL');
    setCurrentPage(1);
  };

  const rangeStart = filteredDevices.length === 0 ? 0 : pageStartIndex + 1;
  const rangeEnd = pageStartIndex + paginatedDevices.length;

  return (
    <div className="health-page">
      <DashboardHeader
        title="Health"
        subtitle="Monitor device health, availability and status in real time."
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

      <HealthSummaryCards summary={summary} loading={loading} />

      <section className="health-charts-grid" aria-label="Health status analytics">
        <DonutChart
          title="Device Health Distribution"
          subtitle="Live Echo health status across registered devices"
          segments={healthSegments}
          totalLabel="Devices"
          emptyMessage="Register a device to view health distribution"
          loading={loading}
        />
        <HealthStateBarChart segments={healthSegments} loading={loading} />
      </section>

      <DeviceHealthOverviewCards
        devices={devices}
        loading={loading}
        error={error}
        onNavigate={onNavigate}
      />

      <section className="table-card health-table-card" aria-label="Device Health Status">
        <div className="config-table-toolbar">
          <h2 className="table-card-title">Device Health Status</h2>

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
                aria-label="Search device health status"
                placeholder="Search by Device ID, Name or IP..."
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
                {HEALTH_STATUS_FILTER_OPTIONS.map((option) => (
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
            <p className="table-state-title">Unable to load device health status</p>
            <p className="table-state-desc">{error}</p>
            <button type="button" className="retry-btn" onClick={refreshNow}>
              Retry
            </button>
          </div>
        ) : loading && devices.length === 0 ? (
          <div className="table-state-box">
            <p className="table-state-title">Loading device health status...</p>
            <p className="table-state-desc">
              Fetching Echo availability statuses and latest controller timestamps.
            </p>
          </div>
        ) : devices.length === 0 ? (
          <div className="table-state-box">
            <p className="table-state-title">No devices registered yet</p>
            <p className="table-state-desc">
              Register an access point on the Devices page to monitor live Echo health status.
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
            <p className="table-state-title">No matching device health records</p>
            <p className="table-state-desc">
              Try adjusting your search query or health status filter.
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
                    <th>Health Status</th>
                    <th>Last Response</th>
                  </tr>
                </thead>
                <tbody>
                  {paginatedDevices.map((device, index) => {
                    const healthMeta = getHealthBadgeMeta(device.health_status);
                    const displayLabel =
                      device.health_status === 'UNKNOWN' ? 'Unknown' : healthMeta.label;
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
                          <StatusBadge label={displayLabel} tone={healthMeta.tone} />
                        </td>
                        <td className="table-cell-time">
                          {formatTimestamp(device.last_seen)}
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
    </div>
  );
}
