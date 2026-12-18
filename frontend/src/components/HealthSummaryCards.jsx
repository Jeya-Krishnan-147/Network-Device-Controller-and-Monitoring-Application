export default function HealthSummaryCards({ summary, loading }) {
  const cards = [
    {
      key: 'total',
      label: 'Total Devices',
      value: Number(summary?.total_devices ?? 0),
      hint: 'Registered access points',
      tone: 'primary',
      icon: (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
          <rect x="3" y="13" width="18" height="7" rx="2" />
          <path d="M7 13V9m5 4V6m5 7V9" strokeLinecap="round" />
          <circle cx="7.5" cy="16.5" r="1" fill="currentColor" stroke="none" />
          <circle cx="11.5" cy="16.5" r="1" fill="currentColor" stroke="none" />
        </svg>
      ),
    },
    {
      key: 'online',
      label: 'Online Devices',
      value: Number(summary?.online_devices ?? 0),
      hint: 'Reachable and healthy',
      tone: 'success',
      icon: (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <path d="M3 12h4l2.5-6 4 12 2.5-6H21" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      ),
    },
    {
      key: 'offline',
      label: 'Offline Devices',
      value: Number(summary?.offline_devices ?? 0),
      hint: 'Currently unreachable',
      tone: 'danger',
      icon: (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="m9.5 9.5 5 5m0-5-5 5" strokeLinecap="round" />
        </svg>
      ),
    },
    {
      key: 'unknown',
      label: 'Unknown Devices',
      value: Number(summary?.unknown_devices ?? 0),
      hint: 'Status not reported',
      tone: 'neutral',
      icon: (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M9.6 9.5a2.5 2.5 0 0 1 4.8.8c0 1.6-2.4 2-2.4 3.4" strokeLinecap="round" />
          <circle cx="12" cy="16.8" r="1" fill="currentColor" stroke="none" />
        </svg>
      ),
    },
  ];

  return (
    <section className="config-summary-grid" aria-label="Device health summary">
      {cards.map((card) => (
        <article key={card.key} className={`config-summary-card config-summary-card--${card.tone}`}>
          <div className={`config-summary-icon config-summary-icon--${card.tone}`}>
            {card.icon}
          </div>
          <div className="config-summary-body">
            <div className="config-summary-value">{loading && !summary ? '—' : card.value}</div>
            <div className="config-summary-label">{card.label}</div>
            <div className="config-summary-hint">{card.hint}</div>
          </div>
        </article>
      ))}
    </section>
  );
}
