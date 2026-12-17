import { NAV_ITEMS } from '../utils/dashboardUtils.js';

function NavIcon({ name }) {
  switch (name) {
    case 'grid':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
          <rect x="3" y="3" width="7" height="7" rx="1.5" />
          <rect x="14" y="3" width="7" height="7" rx="1.5" />
          <rect x="3" y="14" width="7" height="7" rx="1.5" />
          <rect x="14" y="14" width="7" height="7" rx="1.5" />
        </svg>
      );
    case 'server':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
          <rect x="3" y="4" width="18" height="6" rx="1.5" />
          <rect x="3" y="14" width="18" height="6" rx="1.5" />
          <circle cx="7" cy="7" r="1" fill="currentColor" stroke="none" />
          <circle cx="7" cy="17" r="1" fill="currentColor" stroke="none" />
        </svg>
      );
    case 'sliders':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
          <line x1="4" y1="6" x2="20" y2="6" />
          <circle cx="9" cy="6" r="2.2" fill="#0f172a" />
          <line x1="4" y1="12" x2="20" y2="12" />
          <circle cx="15" cy="12" r="2.2" fill="#0f172a" />
          <line x1="4" y1="18" x2="20" y2="18" />
          <circle cx="10" cy="18" r="2.2" fill="#0f172a" />
        </svg>
      );
    case 'sync':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
          <path d="M21 12a9 9 0 0 0-15.5-6.3L3 8" />
          <path d="M3 3v5h5" />
          <path d="M3 12a9 9 0 0 0 15.5 6.3L21 16" />
          <path d="M16 16h5v5" />
        </svg>
      );
    case 'pulse':
    default:
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
          <path d="M3 12h4l2.5-6 4 12 2.5-6H21" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
  }
}

export default function Sidebar({
  activeRoute,
  onNavigate,
  controllerOnline,
  isOpen,
  onClose,
}) {
  const statusLabel =
    controllerOnline === null
      ? 'Checking Controller'
      : controllerOnline
        ? 'Controller Online'
        : 'Controller Offline';

  const statusClass =
    controllerOnline === null
      ? 'sidebar-status--checking'
      : controllerOnline
        ? 'sidebar-status--online'
        : 'sidebar-status--offline';

  return (
    <>
      {isOpen ? (
        <div
          className="sidebar-backdrop"
          onClick={onClose}
          aria-hidden="true"
        />
      ) : null}

      <aside className={`sidebar ${isOpen ? 'sidebar--open' : ''}`} aria-label="Primary navigation">
        <div className="sidebar-brand">
          <div className="sidebar-logo" aria-hidden="true">
            <svg viewBox="0 0 28 28" fill="none">
              <rect x="2" y="2" width="24" height="24" rx="7" fill="#2563eb" />
              <path
                d="M8.5 16.5a7.8 7.8 0 0 1 11 0M11 19a4.3 4.3 0 0 1 6 0M6.5 13.5a11 11 0 0 1 15 0"
                stroke="#ffffff"
                strokeWidth="1.9"
                strokeLinecap="round"
              />
              <circle cx="14" cy="21" r="1.4" fill="#ffffff" />
            </svg>
          </div>
          <div className="sidebar-brand-text">
            <span className="sidebar-brand-name">NetPilot</span>
            <span className="sidebar-brand-sub">WLAN Controller</span>
          </div>
          <button
            type="button"
            className="sidebar-close-btn"
            onClick={onClose}
            aria-label="Close navigation menu"
          >
            ✕
          </button>
        </div>

        <nav className="sidebar-nav">
          {NAV_ITEMS.map((item) => {
            const isActive = activeRoute === item.id;
            return (
              <button
                key={item.id}
                type="button"
                className={`sidebar-nav-item ${isActive ? 'sidebar-nav-item--active' : ''}`}
                aria-current={isActive ? 'page' : undefined}
                onClick={() => {
                  onNavigate(item.id);
                  onClose();
                }}
              >
                <span className="sidebar-nav-icon">
                  <NavIcon name={item.icon} />
                </span>
                <span className="sidebar-nav-label">{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div className={`sidebar-status ${statusClass}`}>
            <span className="sidebar-status-dot" aria-hidden="true" />
            <span className="sidebar-status-text">{statusLabel}</span>
          </div>
          <div className="sidebar-version">
            <span>NetPilot Controller</span>
            <span>v0.4.0</span>
          </div>
        </div>
      </aside>
    </>
  );
}
