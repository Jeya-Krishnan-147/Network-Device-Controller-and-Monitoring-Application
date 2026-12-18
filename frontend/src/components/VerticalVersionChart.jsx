import { buildVersionDistribution } from '../utils/dashboardUtils.js';

export default function VerticalVersionChart({ devices, loading }) {
  const buckets = buildVersionDistribution(devices);
  const maxCount = buckets.reduce((max, item) => Math.max(max, item.count), 0);
  const yMax = Math.max(1, maxCount);

  const tickValues = [];
  const step = yMax <= 5 ? 1 : Math.ceil(yMax / 4);
  for (let v = yMax; v >= 0; v -= step) {
    tickValues.push(v);
  }
  if (tickValues[tickValues.length - 1] !== 0) {
    tickValues.push(0);
  }

  return (
    <article className="chart-card">
      <div className="chart-card-header">
        <div>
          <h2 className="chart-card-title">Configuration Version Distribution</h2>
          <p className="chart-card-subtitle">
            Devices grouped by current configuration version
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
        <div className="vbar-chart" role="img" aria-label="Configuration Version Distribution">
          <div className="vbar-y-axis-title">Number of Devices</div>
          <div className="vbar-plot-area">
            <div className="vbar-y-ticks" aria-hidden="true">
              {tickValues.map((tick) => (
                <span key={tick} className="vbar-y-tick">
                  {tick}
                </span>
              ))}
            </div>

            <div className="vbar-bars-stage">
              <div className="vbar-gridlines" aria-hidden="true">
                {tickValues.map((tick) => (
                  <div key={tick} className="vbar-gridline" />
                ))}
              </div>

              <div className="vbar-columns">
                {buckets.map((bucket) => {
                  const heightPct = Math.round((bucket.count / yMax) * 100);
                  return (
                    <div key={bucket.version} className="vbar-column">
                      <div className="vbar-track">
                        <span className="vbar-count-label">{bucket.count}</span>
                        <div
                          className="vbar-fill"
                          style={{ height: `${Math.max(6, heightPct)}%` }}
                          title={`${bucket.label}: ${bucket.count} ${
                            bucket.count === 1 ? 'device' : 'devices'
                          }`}
                        />
                      </div>
                      <span className="vbar-x-label">{bucket.label}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
          <div className="vbar-x-axis-title">Configuration Version</div>
        </div>
      )}
    </article>
  );
}
