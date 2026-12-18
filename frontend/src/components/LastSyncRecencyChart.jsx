import {
  buildLastSyncRecencyRows,
  formatTimestamp,
} from '../utils/dashboardUtils.js';

export default function LastSyncRecencyChart({ devices, loading, lastUpdated }) {
  const referenceMs = lastUpdated instanceof Date ? lastUpdated.getTime() : undefined;
  const rows = buildLastSyncRecencyRows(devices, referenceMs);

  return (
    <article className="chart-card">
      <div className="chart-card-header">
        <div>
          <h2 className="chart-card-title">Last Successful Synchronization</h2>
          <p className="chart-card-subtitle">
            Relative recency based on last acknowledged sync
          </p>
        </div>
      </div>

      {loading && rows.length === 0 ? (
        <div className="chart-empty-state">Loading synchronization timestamps...</div>
      ) : rows.length === 0 ? (
        <div className="chart-empty-state">
          No registered devices to track synchronization recency
        </div>
      ) : (
        <div className="recency-list" aria-label="Last Successful Synchronization">
          {rows.map((row) => (
            <div
              key={row.id}
              className="recency-row"
              title={
                row.lastSuccessfulSync
                  ? `Last successful sync: ${formatTimestamp(row.lastSuccessfulSync)}`
                  : 'No successful synchronization recorded yet'
              }
            >
              <span className="recency-device-label" title={row.deviceId}>
                {row.label}
              </span>
              <div className="recency-bar-track" aria-hidden="true">
                {row.barPercent > 0 ? (
                  <div
                    className={`recency-bar-fill recency-bar-fill--${row.tone}`}
                    style={{ width: `${row.barPercent}%` }}
                  />
                ) : null}
              </div>
              <span
                className={`recency-time-label ${
                  row.valid ? '' : 'recency-time-label--muted'
                }`}
              >
                {row.relativeLabel}
              </span>
            </div>
          ))}
        </div>
      )}
    </article>
  );
}
