import { AUTO_REFRESH_OPTIONS, formatClockTime } from '../utils/dashboardUtils.js';

export default function DashboardHeader({
  title = 'Overview',
  subtitle = 'Network controller dashboard and device summary',
  lastUpdated,
  refreshIntervalSeconds,
  onChangeRefreshInterval,
  onRefreshNow,
  isRefreshing,
}) {
  return (
    <header className="dashboard-header">
      <div className="dashboard-header-titles">
        <h1 className="dashboard-title">{title}</h1>
        <p className="dashboard-subtitle">{subtitle}</p>
      </div>

      <div className="dashboard-header-controls">
        <div className="header-meta-pill" title="Time of latest successful dashboard fetch">
          <span className="header-meta-label">Last Updated</span>
          <span className="header-meta-value">
            {lastUpdated ? formatClockTime(lastUpdated) : '—'}
          </span>
        </div>

        <label className="refresh-select-group">
          <span className="refresh-select-label">Auto Refresh</span>
          <select
            className="refresh-select"
            aria-label="Auto Refresh"
            value={String(refreshIntervalSeconds)}
            onChange={(event) => onChangeRefreshInterval(Number(event.target.value))}
          >
            {AUTO_REFRESH_OPTIONS.map((option) => (
              <option key={option.value} value={String(option.value)}>
                {option.label}
              </option>
            ))}
          </select>
        </label>

        <button
          type="button"
          className="refresh-now-btn"
          onClick={onRefreshNow}
          disabled={isRefreshing}
          aria-label="Refresh dashboard data"
        >
          <svg
            className={`refresh-icon ${isRefreshing ? 'refresh-icon--spinning' : ''}`}
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            aria-hidden="true"
          >
            <path d="M21 12a9 9 0 1 1-2.64-6.36" strokeLinecap="round" />
            <path d="M21 3v6h-6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span>{isRefreshing ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      </div>
    </header>
  );
}
