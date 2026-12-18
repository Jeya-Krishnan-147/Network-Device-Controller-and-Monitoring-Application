import {
  formatTimestamp,
  getHealthBadgeMeta,
  safeText,
} from '../utils/dashboardUtils.js';
import StatusBadge from './StatusBadge.jsx';

export default function DeviceHealthOverviewCards({
  devices,
  loading,
  error,
  onNavigate,
}) {
  return (
    <section className="health-overview-section" aria-label="Device Health Overview">
      <div className="health-section-header">
        <div>
          <h2 className="table-card-title">Device Health Overview</h2>
          <p className="table-card-subtitle">
            Current availability status and latest controller timestamp for each registered device
          </p>
        </div>
      </div>

      {error && devices.length === 0 ? (
        <div className="health-overview-empty">
          Unable to load individual device health cards while the controller API is unreachable.
        </div>
      ) : loading && devices.length === 0 ? (
        <div className="health-overview-empty">Loading device health cards...</div>
      ) : devices.length === 0 ? (
        <div className="health-overview-empty">
          <span>No registered devices to monitor yet.</span>
          <button
            type="button"
            className="primary-action-btn"
            onClick={() => onNavigate('devices')}
          >
            Go to Devices
          </button>
        </div>
      ) : (
        <div className="health-cards-strip">
          {devices.map((device) => {
            const meta = getHealthBadgeMeta(device.health_status);
            const displayLabel =
              device.health_status === 'UNKNOWN' ? 'Unknown' : meta.label;
            const displayName = safeText(device.device_name, safeText(device.device_id));

            return (
              <article
                key={device.id ?? device.device_id}
                className={`health-device-card health-device-card--${meta.tone}`}
              >
                <div className="health-device-card-top">
                  <div className="health-device-identity">
                    <span
                      className={`health-device-ap-icon health-device-ap-icon--${meta.tone}`}
                      aria-hidden="true"
                    >
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9">
                        <rect x="3" y="13" width="18" height="7" rx="2" />
                        <path d="M7 13V9m5 4V6m5 7V9" strokeLinecap="round" />
                      </svg>
                    </span>
                    <div className="health-device-titles">
                      <span className="health-device-name" title={displayName}>
                        {displayName}
                      </span>
                      <span className="health-device-ip">
                        {safeText(device.management_ip)}
                      </span>
                    </div>
                  </div>

                  <span
                    className={`health-device-pulse health-device-pulse--${meta.tone}`}
                    aria-hidden="true"
                  >
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M3 12h4l2.5-6 4 12 2.5-6H21" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </span>
                </div>

                <div className="health-device-badge-row">
                  <StatusBadge label={displayLabel} tone={meta.tone} />
                </div>

                <div className="health-device-footer">
                  <span className="health-device-footer-label">Last Response</span>
                  <span className="health-device-footer-time">
                    {formatTimestamp(device.last_seen)}
                  </span>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
