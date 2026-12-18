export default function StatusBadge({ label, tone }) {
  return (
    <span className={`status-badge status-badge--${tone}`}>
      <span className="status-badge-dot" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
