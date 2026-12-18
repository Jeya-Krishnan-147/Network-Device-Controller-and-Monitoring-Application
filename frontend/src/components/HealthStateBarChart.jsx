export default function HealthStateBarChart({ segments, loading }) {
  const total = segments.reduce((sum, item) => sum + (item.count || 0), 0);
  const maxCount = segments.reduce((max, item) => Math.max(max, item.count || 0), 0);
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
          <h2 className="chart-card-title">Devices by Current State</h2>
          <p className="chart-card-subtitle">
            Registered devices grouped by controller-reported health state
          </p>
        </div>
      </div>

      {loading && total === 0 ? (
        <div className="chart-empty-state">Loading health state breakdown...</div>
      ) : total === 0 ? (
        <div className="chart-empty-state">
          No devices registered yet to display health state counts
        </div>
      ) : (
        <div className="vbar-chart" role="img" aria-label="Devices by Current State">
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
                {segments.map((segment) => {
                  const heightPct =
                    segment.count > 0 ? Math.max(6, Math.round((segment.count / yMax) * 100)) : 0;
                  return (
                    <div key={segment.key} className="vbar-column">
                      <div className="vbar-track">
                        <span className="vbar-count-label">{segment.count}</span>
                        {segment.count > 0 ? (
                          <div
                            className="vbar-fill"
                            style={{
                              height: `${heightPct}%`,
                              backgroundColor: segment.color,
                            }}
                            title={`${segment.label}: ${segment.count} ${
                              segment.count === 1 ? 'device' : 'devices'
                            }`}
                          />
                        ) : (
                          <div className="vbar-zero-bar" aria-hidden="true" />
                        )}
                      </div>
                      <span className="vbar-x-label">{segment.label}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
          <div className="vbar-x-axis-title">Device Health State</div>
        </div>
      )}
    </article>
  );
}
