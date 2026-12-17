import { useEffect, useState } from 'react';
import { NAV_ITEMS } from './utils/dashboardUtils.js';
import { useOverviewDashboard } from './hooks/useOverviewDashboard.js';
import DashboardLayout from './layouts/DashboardLayout.jsx';
import OverviewPage from './pages/OverviewPage.jsx';

const VALID_ROUTES = new Set(NAV_ITEMS.map((item) => item.id));

const SECTION_DESCRIPTIONS = {
  devices: {
    title: 'Devices',
    subtitle: 'Device onboarding, inventory listing, and management',
    note: 'The Devices management view will be implemented in the next frontend milestone. All device onboarding and CRUD actions continue to operate through the FastAPI controller REST API.',
  },
  configuration: {
    title: 'Configuration',
    subtitle: 'Desired vs live device configuration editing',
    note: 'The Configuration editor view will be implemented in the next frontend milestone.',
  },
  synchronization: {
    title: 'Synchronization',
    subtitle: 'Configuration push tracking and drift diagnostics',
    note: 'The Synchronization workspace will be implemented in the next frontend milestone.',
  },
  health: {
    title: 'Health',
    subtitle: 'Echo health monitoring and transition history',
    note: 'The Health monitoring and status-history view will be implemented in the next frontend milestone.',
  },
};

function readRouteFromHash() {
  if (typeof window === 'undefined') {
    return 'overview';
  }
  const raw = window.location.hash.replace(/^#\/?/, '').trim().toLowerCase();
  return VALID_ROUTES.has(raw) ? raw : 'overview';
}

function SectionPlaceholder({ route, onBackToOverview }) {
  const info = SECTION_DESCRIPTIONS[route] || SECTION_DESCRIPTIONS.devices;

  return (
    <div className="placeholder-page">
      <header className="dashboard-header">
        <div className="dashboard-header-titles">
          <h1 className="dashboard-title">{info.title}</h1>
          <p className="dashboard-subtitle">{info.subtitle}</p>
        </div>
      </header>

      <section className="placeholder-card">
        <span className="placeholder-badge">Navigation Ready</span>
        <h2>{info.title} Section</h2>
        <p>{info.note}</p>
        <button
          type="button"
          className="primary-action-btn"
          onClick={onBackToOverview}
        >
          Back to Overview
        </button>
      </section>
    </div>
  );
}

export default function App() {
  const [activeRoute, setActiveRoute] = useState(readRouteFromHash);
  const dashboard = useOverviewDashboard();

  useEffect(() => {
    const handleHashChange = () => {
      setActiveRoute(readRouteFromHash());
    };
    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, []);

  const navigate = (route) => {
    const target = VALID_ROUTES.has(route) ? route : 'overview';
    setActiveRoute(target);
    if (typeof window !== 'undefined') {
      const nextHash = `#/${target}`;
      if (window.location.hash !== nextHash) {
        window.location.hash = nextHash;
      }
    }
  };

  return (
    <DashboardLayout
      activeRoute={activeRoute}
      onNavigate={navigate}
      controllerOnline={dashboard.controllerOnline}
    >
      {activeRoute === 'overview' ? (
        <OverviewPage dashboard={dashboard} onNavigate={navigate} />
      ) : (
        <SectionPlaceholder
          route={activeRoute}
          onBackToOverview={() => navigate('overview')}
        />
      )}
    </DashboardLayout>
  );
}
