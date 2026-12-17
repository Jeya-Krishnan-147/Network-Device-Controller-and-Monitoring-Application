export default function DonutChart({
  title,
  subtitle,
  segments,
  totalLabel = 'Devices',
  emptyMessage = 'No devices registered yet',
  loading = false,
}) {
  const total = segments.reduce((sum, item) => sum + (item.count || 0), 0);
  const size = 164;
  const strokeWidth = 22;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;

  const { arcs } = segments
    .filter((segment) => segment.count > 0)
    .reduce(
      (acc, segment) => {
        const fraction = total > 0 ? segment.count / total : 0;
        const dashLength = fraction * circumference;
        const dashOffset = -acc.offset;
        acc.arcs.push({
          ...segment,
          dashArray: `${dashLength} ${circumference - dashLength}`,
          dashOffset,
          percentage: total > 0 ? Math.round(fraction * 100) : 0,
        });
        acc.offset += dashLength;
        return acc;
      },
      { arcs: [], offset: 0 }
    );

  return (
    <article className="chart-card">
      <div className="chart-card-header">
        <div>
          <h2 className="chart-card-title">{title}</h2>
          {subtitle ? <p className="chart-card-subtitle">{subtitle}</p> : null}
        </div>
      </div>

      {loading && total === 0 ? (
        <div className="chart-empty-state">Loading chart data...</div>
      ) : total === 0 ? (
        <div className="chart-body">
          <div className="donut-svg-wrapper">
            <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${title}: ${emptyMessage}`}>
              <circle
                cx={size / 2}
                cy={size / 2}
                r={radius}
                fill="none"
                stroke="#e2e8f0"
                strokeWidth={strokeWidth}
              />
            </svg>
            <div className="donut-center-text">
              <span className="donut-center-value">0</span>
              <span className="donut-center-label">{totalLabel}</span>
            </div>
          </div>
          <p className="chart-empty-caption">{emptyMessage}</p>
        </div>
      ) : (
        <div className="chart-body chart-body--donut">
          <div className="donut-svg-wrapper">
            <svg
              width={size}
              height={size}
              viewBox={`0 0 ${size} ${size}`}
              role="img"
              aria-label={`${title} distribution`}
            >
              <circle
                cx={size / 2}
                cy={size / 2}
                r={radius}
                fill="none"
                stroke="#f1f5f9"
                strokeWidth={strokeWidth}
              />
              <g transform={`rotate(-90 ${size / 2} ${size / 2})`}>
                {arcs.map((arc) => (
                  <circle
                    key={arc.key}
                    cx={size / 2}
                    cy={size / 2}
                    r={radius}
                    fill="none"
                    stroke={arc.color}
                    strokeWidth={strokeWidth}
                    strokeDasharray={arc.dashArray}
                    strokeDashoffset={arc.dashOffset}
                    strokeLinecap="butt"
                  >
                    <title>{`${arc.label}: ${arc.count} (${arc.percentage}%)`}</title>
                  </circle>
                ))}
              </g>
            </svg>
            <div className="donut-center-text">
              <span className="donut-center-value">{total}</span>
              <span className="donut-center-label">{totalLabel}</span>
            </div>
          </div>

          <ul className="chart-legend">
            {segments.map((segment) => {
              const pct = total > 0 ? Math.round((segment.count / total) * 100) : 0;
              return (
                <li key={segment.key} className="chart-legend-item">
                  <span className="chart-legend-left">
                    <span
                      className="chart-legend-swatch"
                      style={{ backgroundColor: segment.color }}
                      aria-hidden="true"
                    />
                    <span className="chart-legend-label">{segment.label}</span>
                  </span>
                  <span className="chart-legend-right">
                    <strong>{segment.count}</strong>
                    <span className="chart-legend-pct">{pct}%</span>
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </article>
  );
}
