export default function ConfigurationSummaryCards({ summary, loading }) {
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
      key: 'in_sync',
      label: 'In Sync',
      value: Number(summary?.in_sync_devices ?? 0),
      hint: 'Configuration applied',
      tone: 'success',
      icon: (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="m8.5 12.2 2.4 2.4 4.8-4.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      ),
    },
    {
      key: 'pending',
      label: 'Pending',
      value: Number(summary?.pending_devices ?? 0),
      hint: 'Awaiting synchronization',
      tone: 'warning',
      icon: (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7.5v5l3 2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      ),
    },
    {
      key: 'out_of_sync',
      label: 'Out of Sync',
      value: Number(summary?.out_of_sync_devices ?? 0),
      hint: 'Configuration mismatch',
      tone: 'danger',
      icon: (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="m9.5 9.5 5 5m0-5-5 5" strokeLinecap="round" />
        </svg>
      ),
    },
  ];

  return (
    <section className="config-summary-grid" aria-label="Configuration synchronization summary">
      {cards.map((card) => (
        <article key={card.key} className={`config-summary-card config-summary-card--${card.tone}`}>
          <div className={`config-summary-icon config-summary-icon--${card.tone}`}>
            {card.icon}
          </div>
          <div className="config-summary-body">
            <div className="config-summary-value">{loading ? '—' : card.value}</div>
            <div className="config-summary-label">{card.label}</div>
            <div className="config-summary-hint">{card.hint}</div>
          </div>
        </article>
      ))}
    </section>
  );
}
