import { useCallback, useMemo, useRef, useState } from 'react';
import ConfigurationPanel from '../components/ConfigurationPanel.jsx';
import ConfigurationSummaryCards from '../components/ConfigurationSummaryCards.jsx';
import DashboardHeader from '../components/DashboardHeader.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import UnsavedChangesModal from '../components/UnsavedChangesModal.jsx';
import {
  SYNC_FILTER_OPTIONS,
  filterConfigurationDevices,
  getSyncBadgeMeta,
  safeText,
} from '../utils/dashboardUtils.js';
import {
  clearConfigDraft,
  loadActiveConfigDraftDeviceId,
} from '../utils/formDraftStorage.js';

const PAGE_SIZE = 10;

function getDeviceIconTone(syncStatus) {
  switch (syncStatus) {
    case 'IN_SYNC':
      return 'success';
    case 'OUT_OF_SYNC':
      return 'danger';
    case 'PENDING':
    default:
      return 'warning';
  }
}

export default function ConfigurationPage({
  dashboard,
  onNavigate,
  onDirtyStateChange,
}) {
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

  const [selectedDeviceId, setSelectedDeviceId] = useState(() =>
    loadActiveConfigDraftDeviceId()
  );
  const [panelTab, setPanelTab] = useState('configuration');
  const [feedbackBanner, setFeedbackBanner] = useState(null);
  const [pendingSwitch, setPendingSwitch] = useState(null);
  const panelDirtyRef = useRef({ isDirty: false, sourceLabel: '' });

  const filteredDevices = useMemo(
    () => filterConfigurationDevices(devices, { searchQuery, syncFilter }),
    [devices, searchQuery, syncFilter]
  );

  const totalPages = Math.max(1, Math.ceil(filteredDevices.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pageStartIndex = (safePage - 1) * PAGE_SIZE;
  const paginatedDevices = filteredDevices.slice(pageStartIndex, pageStartIndex + PAGE_SIZE);

  const selectedDevice = useMemo(
    () => devices.find((item) => item.id === selectedDeviceId) ?? null,
    [devices, selectedDeviceId]
  );

  const hasActiveFilters = searchQuery.trim() !== '' || syncFilter !== 'ALL';

  const clearFilters = () => {
    setSearchQuery('');
    setSyncFilter('ALL');
    setCurrentPage(1);
  };

  const handlePanelDirtyChange = useCallback(
    (nextDirty) => {
      panelDirtyRef.current = {
        isDirty: Boolean(nextDirty?.isDirty),
        sourceLabel: nextDirty?.sourceLabel || 'Configuration',
      };
      onDirtyStateChange?.(nextDirty);
    },
    [onDirtyStateChange]
  );

  const openPanelForDevice = (device, tab) => {
    if (
      selectedDeviceId !== null &&
      device.id !== selectedDeviceId &&
      panelDirtyRef.current.isDirty
    ) {
      setPendingSwitch({
        device,
        tab,
        sourceLabel: panelDirtyRef.current.sourceLabel,
      });
      return;
    }
    setSelectedDeviceId(device.id);
    setPanelTab(tab);
  };

  const handleConfirmSwitchDevice = () => {
    const target = pendingSwitch;
    setPendingSwitch(null);
    if (selectedDeviceId !== null) {
      clearConfigDraft(selectedDeviceId);
    }
    handlePanelDirtyChange({ isDirty: false });
    if (target) {
      setSelectedDeviceId(target.device.id);
      setPanelTab(target.tab);
    }
  };

  const handleSaved = async (feedback) => {
    setFeedbackBanner(feedback);
    await refreshNow();
  };

  const rangeStart = filteredDevices.length === 0 ? 0 : pageStartIndex + 1;
  const rangeEnd = pageStartIndex + paginatedDevices.length;

  return (
    <div className="configuration-page">
      <DashboardHeader
        title="Configuration"
        subtitle="Edit and manage device configurations (SSID, VLAN, MAC, etc.)."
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
        <div
          className={`feedback-banner feedback-banner--${feedbackBanner.tone}`}
          role={feedbackBanner.tone === 'error' ? 'alert' : 'status'}
        >
          <div className="feedback-banner-content">
            <span className="feedback-banner-dot" aria-hidden="true" />
            <span>
              <strong>{feedbackBanner.title}:</strong> {feedbackBanner.message}
            </span>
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

      <ConfigurationSummaryCards summary={summary} loading={loading} />

      <div className={`config-workspace ${selectedDevice ? 'config-workspace--split' : ''}`}>
        <section className="table-card config-table-card" aria-label="Device Configurations">
          <div className="config-table-toolbar">
            <h2 className="table-card-title">Device Configurations</h2>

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
                  aria-label="Search device configurations"
                  placeholder="Search by name, ID or SSID..."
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
              <p className="table-state-title">Unable to load device configurations</p>
              <p className="table-state-desc">{error}</p>
              <button type="button" className="retry-btn" onClick={refreshNow}>
                Retry
              </button>
            </div>
          ) : loading && devices.length === 0 ? (
            <div className="table-state-box">
              <p className="table-state-title">Loading device configurations...</p>
              <p className="table-state-desc">
                Fetching desired configurations and synchronization status from the controller.
              </p>
            </div>
          ) : devices.length === 0 ? (
            <div className="table-state-box">
              <p className="table-state-title">No devices registered yet</p>
              <p className="table-state-desc">
                Register an access point on the Devices page before editing its wireless and
                network configuration.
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
              <p className="table-state-title">No matching device configurations</p>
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
                <table className="devices-table config-table">
                  <thead>
                    <tr>
                      <th>Device</th>
                      <th>Management IP</th>
                      <th>SSID</th>
                      <th>VLAN</th>
                      <th>Config Version</th>
                      <th>Sync Status</th>
                      <th className="table-col-actions">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {paginatedDevices.map((device) => {
                      const syncMeta = getSyncBadgeMeta(device.sync_status);
                      const iconTone = getDeviceIconTone(device.sync_status);
                      const isSelected = selectedDevice?.id === device.id;

                      return (
                        <tr
                          key={device.id ?? device.device_id}
                          className={isSelected ? 'config-row--selected' : 'config-row'}
                          onClick={() => openPanelForDevice(device, 'configuration')}
                        >
                          <td>
                            <div className="config-device-cell">
                              <span
                                className={`config-device-badge config-device-badge--${iconTone}`}
                                aria-hidden="true"
                              >
                                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9">
                                  <rect x="3" y="13" width="18" height="7" rx="2" />
                                  <path d="M7 13V9m5 4V6m5 7V9" strokeLinecap="round" />
                                </svg>
                              </span>
                              <div className="device-name-cell">
                                <span className="device-name-primary">
                                  {safeText(device.device_name, safeText(device.device_id))}
                                </span>
                                <span className="device-name-id">{safeText(device.device_id)}</span>
                              </div>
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
                            className="table-col-actions"
                            onClick={(event) => event.stopPropagation()}
                          >
                            <div className="table-action-buttons">
                              <button
                                type="button"
                                className={`icon-action-btn ${
                                  isSelected && panelTab === 'configuration'
                                    ? 'icon-action-btn--active'
                                    : ''
                                }`}
                                onClick={() => openPanelForDevice(device, 'configuration')}
                                aria-label={`Edit configuration for ${device.device_id}`}
                                title="Edit Configuration"
                              >
                                <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                                  <path
                                    d="M11.5 16.5h5M13.8 4.2a1.7 1.7 0 1 1 2.4 2.4L6.8 16l-3.3.8.8-3.3 9.5-9.3Z"
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                  />
                                </svg>
                              </button>

                              <button
                                type="button"
                                className={`icon-action-btn icon-action-btn--view ${
                                  isSelected && panelTab === 'details'
                                    ? 'icon-action-btn--active'
                                    : ''
                                }`}
                                onClick={() => openPanelForDevice(device, 'details')}
                                aria-label={`View details for ${device.device_id}`}
                                title="View Device Details"
                              >
                                <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                                  <path d="M2.2 10s2.9-5 7.8-5 7.8 5 7.8 5-2.9 5-7.8 5-7.8-5-7.8-5Z" />
                                  <circle cx="10" cy="10" r="2.3" />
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

        {selectedDevice ? (
          <ConfigurationPanel
            key={selectedDevice.id}
            device={selectedDevice}
            activeTab={panelTab}
            onChangeTab={setPanelTab}
            onClose={() => setSelectedDeviceId(null)}
            onSaved={handleSaved}
            onDirtyChange={handlePanelDirtyChange}
          />
        ) : null}
      </div>

      <UnsavedChangesModal
        isOpen={Boolean(pendingSwitch)}
        sourceLabel={pendingSwitch?.sourceLabel || 'Configuration'}
        actionDescription="switch to another device"
        onKeepEditing={() => setPendingSwitch(null)}
        onDiscard={handleConfirmSwitchDevice}
      />
    </div>
  );
}
