import { buildVersionDistribution } from '../utils/dashboardUtils.js';

export default function ConfigurationVersionChart({ devices, loading }) {
  const buckets = buildVersionDistribution(devices);
  const maxCount = buckets.reduce((max, item) => Math.max(max, item.count), 0);

  return (
    <article className="chart-card">
      <div className="chart-card-header">
        <div>
          <h2 className="chart-card-title">Configuration Version Distribution</h2>
          <p className="chart-card-subtitle">
            Devices grouped by current desired config version
          </p>
        </div>
      </div>

      {loading && buckets.length === 0 ? (
        <div className="chart-empty-state">Loading version distribution...</div>
      ) : buckets.length === 0 ? (
        <div className="chart-empty-state">
          No configuration version data available yet
        </div>
      ) : (
        <div className="version-chart-body" role="img" aria-label="Configuration Version Distribution">
          <div className="version-bars-list">
            {buckets.map((bucket) => {
              const widthPct = maxCount > 0 ? Math.max(8, Math.round((bucket.count / maxCount) * 100)) : 0;
              return (
                <div key={bucket.version} className="version-bar-row">
                  <div className="version-bar-meta">
                    <span className="version-bar-label">{bucket.label}</span>
                    <span className="version-bar-count">
                      {bucket.count} {bucket.count === 1 ? 'device' : 'devices'}
                    </span>
                  </div>
                  <div className="version-bar-track">
                    <div
                      className="version-bar-fill"
                      style={{ width: `${widthPct}%` }}
                      title={`${bucket.label}: ${bucket.count} device(s)`}
                    />
                  </div>
                </div>
              );
            })}
          </div>
          <p className="version-chart-footnote">
            Computed from registered device configuration records
          </p>
        </div>
      )}
    </article>
  );
}
