function CardIcon({ variant }) {
  switch (variant) {
    case 'total':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
          <rect x="3" y="4" width="18" height="6" rx="1.5" />
          <rect x="3" y="14" width="18" height="6" rx="1.5" />
          <circle cx="7" cy="7" r="1" fill="currentColor" stroke="none" />
          <circle cx="7" cy="17" r="1" fill="currentColor" stroke="none" />
        </svg>
      );
    case 'online':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M8.5 12.5 11 15l4.8-5.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
    case 'offline':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M9 9l6 6M15 9l-6 6" strokeLinecap="round" />
        </svg>
      );
    case 'out-of-sync':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <path d="M12 9v4" strokeLinecap="round" />
          <circle cx="12" cy="16.5" r="1" fill="currentColor" stroke="none" />
          <path
            d="M10.3 3.9 2.6 17.3A2 2 0 0 0 4.3 20.3h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"
            strokeLinejoin="round"
          />
        </svg>
      );
    case 'in-sync':
    default:
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <path d="M21 12a9 9 0 0 0-15.5-6.3L3 8" strokeLinecap="round" />
          <path d="M3 3v5h5" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M3 12a9 9 0 0 0 15.5 6.3L21 16" strokeLinecap="round" />
          <path d="M16 16h5v5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
  }
}

export default function SummaryCards({ summary, loading }) {
  const safeSummary = summary || {
    total_devices: 0,
    online_devices: 0,
    offline_devices: 0,
    unknown_devices: 0,
    in_sync_devices: 0,
    out_of_sync_devices: 0,
    pending_devices: 0,
  };

  const cards = [
    {
      key: 'total',
      title: 'Total Devices',
      value: safeSummary.total_devices ?? 0,
      tone: 'primary',
      icon: 'total',
      hint: 'Registered with controller',
    },
    {
      key: 'online',
      title: 'Online Devices',
      value: safeSummary.online_devices ?? 0,
      tone: 'success',
      icon: 'online',
      hint: 'Echo health check passing',
    },
    {
      key: 'offline',
      title: 'Offline Devices',
      value: safeSummary.offline_devices ?? 0,
      tone: 'danger',
      icon: 'offline',
      hint: 'Unreachable after failures',
    },
    {
      key: 'out-of-sync',
      title: 'Out of Sync',
      value: safeSummary.out_of_sync_devices ?? 0,
      tone: 'danger',
      icon: 'out-of-sync',
      hint: 'Desired config awaiting apply',
    },
    {
      key: 'in-sync',
      title: 'In Sync',
      value: safeSummary.in_sync_devices ?? 0,
      tone: 'success',
      icon: 'in-sync',
      hint: 'Device version matches desired',
    },
  ];

  const unknownCount = safeSummary.unknown_devices ?? 0;
  const pendingCount = safeSummary.pending_devices ?? 0;

  return (
    <section aria-label="Device summary metrics">
      <div className="summary-cards-grid">
        {cards.map((card) => (
          <article key={card.key} className={`summary-card summary-card--${card.tone}`}>
            <div className="summary-card-top">
              <span className="summary-card-label">{card.title}</span>
              <span className={`summary-card-icon summary-card-icon--${card.tone}`}>
                <CardIcon variant={card.icon} />
              </span>
            </div>
            <div className="summary-card-value">
              {loading && !summary ? '—' : card.value}
            </div>
            <div className="summary-card-hint">{card.hint}</div>
          </article>
        ))}
      </div>

      {unknownCount > 0 || pendingCount > 0 ? (
        <div className="summary-extra-strip" role="status" aria-live="polite">
          {unknownCount > 0 ? (
            <span className="summary-extra-pill summary-extra-pill--unknown">
              <span className="summary-extra-dot" />
              Unknown Health Status: <strong>{unknownCount}</strong>
            </span>
          ) : null}
          {pendingCount > 0 ? (
            <span className="summary-extra-pill summary-extra-pill--pending">
              <span className="summary-extra-dot" />
              Pending Synchronization: <strong>{pendingCount}</strong>
            </span>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
