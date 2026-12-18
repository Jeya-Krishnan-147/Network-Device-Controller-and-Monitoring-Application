import { useEffect, useState } from 'react';
import { NAV_ITEMS } from './utils/dashboardUtils.js';
import { useOverviewDashboard } from './hooks/useOverviewDashboard.js';
import DashboardLayout from './layouts/DashboardLayout.jsx';
import ConfigurationPage from './pages/ConfigurationPage.jsx';
import DevicesPage from './pages/DevicesPage.jsx';
import HealthPage from './pages/HealthPage.jsx';
import OverviewPage from './pages/OverviewPage.jsx';
import SynchronizationPage from './pages/SynchronizationPage.jsx';

const VALID_ROUTES = new Set(NAV_ITEMS.map((item) => item.id));

function readRouteFromHash() {
  if (typeof window === 'undefined') {
    return 'overview';
  }
  const raw = window.location.hash.replace(/^#\/?/, '').trim().toLowerCase();
  return VALID_ROUTES.has(raw) ? raw : 'overview';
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
      ) : activeRoute === 'devices' ? (
        <DevicesPage dashboard={dashboard} />
      ) : activeRoute === 'configuration' ? (
        <ConfigurationPage dashboard={dashboard} onNavigate={navigate} />
      ) : activeRoute === 'synchronization' ? (
        <SynchronizationPage dashboard={dashboard} onNavigate={navigate} />
      ) : activeRoute === 'health' ? (
        <HealthPage dashboard={dashboard} onNavigate={navigate} />
      ) : (
        <OverviewPage dashboard={dashboard} onNavigate={navigate} />
      )}
    </DashboardLayout>
  );
}
