import ConfigurationVersionChart from '../components/ConfigurationVersionChart.jsx';
import DashboardHeader from '../components/DashboardHeader.jsx';
import DeviceStatusChart from '../components/DeviceStatusChart.jsx';
import RegisteredDevicesTable from '../components/RegisteredDevicesTable.jsx';
import SummaryCards from '../components/SummaryCards.jsx';
import SynchronizationStatusChart from '../components/SynchronizationStatusChart.jsx';

export default function OverviewPage({ dashboard, onNavigate }) {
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

  return (
    <div className="overview-page">
      <DashboardHeader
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

      <SummaryCards summary={summary} loading={loading} />

      <section className="charts-grid" aria-label="Network analytics charts">
        <DeviceStatusChart summary={summary} loading={loading} />
        <SynchronizationStatusChart summary={summary} loading={loading} />
        <ConfigurationVersionChart devices={devices} loading={loading} />
      </section>

      <RegisteredDevicesTable
        devices={devices}
        loading={loading}
        error={error}
        onRetry={refreshNow}
        onNavigate={onNavigate}
      />
    </div>
  );
}
