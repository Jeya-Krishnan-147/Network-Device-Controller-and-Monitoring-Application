import { useCallback, useEffect, useRef, useState } from 'react';
import UnsavedChangesModal from './components/UnsavedChangesModal.jsx';
import { useOverviewDashboard } from './hooks/useOverviewDashboard.js';
import DashboardLayout from './layouts/DashboardLayout.jsx';
import ConfigurationPage from './pages/ConfigurationPage.jsx';
import DevicesPage from './pages/DevicesPage.jsx';
import OverviewPage from './pages/OverviewPage.jsx';
import SynchronizationPage from './pages/SynchronizationPage.jsx';
import { NAV_ITEMS } from './utils/dashboardUtils.js';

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
  const [dirtyState, setDirtyState] = useState({
    isDirty: false,
    sourceLabel: '',
    onDiscard: null,
  });
  const [pendingRoute, setPendingRoute] = useState(null);

  const dashboard = useOverviewDashboard();
  const activeRouteRef = useRef(activeRoute);
  const dirtyStateRef = useRef(dirtyState);

  useEffect(() => {
    activeRouteRef.current = activeRoute;
  }, [activeRoute]);

  useEffect(() => {
    dirtyStateRef.current = dirtyState;
  }, [dirtyState]);

  const commitNavigation = useCallback((target) => {
    const validTarget = VALID_ROUTES.has(target) ? target : 'overview';
    setActiveRoute(validTarget);
    if (typeof window !== 'undefined') {
      const nextHash = `#/${validTarget}`;
      if (window.location.hash !== nextHash) {
        window.location.hash = nextHash;
      }
    }
  }, []);

  useEffect(() => {
    const handleHashChange = () => {
      const nextRoute = readRouteFromHash();
      if (nextRoute === activeRouteRef.current) {
        return;
      }

      if (dirtyStateRef.current.isDirty) {
        const currentHash = `#/${activeRouteRef.current}`;
        if (window.location.hash !== currentHash) {
          window.location.hash = currentHash;
        }
        setPendingRoute(nextRoute);
        return;
      }

      setActiveRoute(nextRoute);
    };

    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, []);

  const navigate = useCallback(
    (route) => {
      const target = VALID_ROUTES.has(route) ? route : 'overview';
      if (target === activeRouteRef.current) {
        return;
      }

      if (dirtyStateRef.current.isDirty) {
        setPendingRoute(target);
        return;
      }

      commitNavigation(target);
    },
    [commitNavigation]
  );

  const handleDirtyStateChange = useCallback((nextState) => {
    setDirtyState(
      nextState?.isDirty
        ? {
            isDirty: true,
            sourceLabel: nextState.sourceLabel || 'this form',
            onDiscard: nextState.onDiscard || null,
          }
        : { isDirty: false, sourceLabel: '', onDiscard: null }
    );
  }, []);

  const handleDiscardAndNavigate = useCallback(() => {
    const target = pendingRoute;
    const discardCallback = dirtyStateRef.current.onDiscard;
    setPendingRoute(null);
    setDirtyState({ isDirty: false, sourceLabel: '', onDiscard: null });
    if (typeof discardCallback === 'function') {
      discardCallback();
    }
    if (target) {
      commitNavigation(target);
    }
  }, [pendingRoute, commitNavigation]);

  return (
    <DashboardLayout
      activeRoute={activeRoute}
      onNavigate={navigate}
      controllerOnline={dashboard.controllerOnline}
    >
      {activeRoute === 'overview' ? (
        <OverviewPage dashboard={dashboard} onNavigate={navigate} />
      ) : activeRoute === 'devices' ? (
        <DevicesPage
          dashboard={dashboard}
          onDirtyStateChange={handleDirtyStateChange}
        />
      ) : activeRoute === 'configuration' ? (
        <ConfigurationPage
          dashboard={dashboard}
          onNavigate={navigate}
          onDirtyStateChange={handleDirtyStateChange}
        />
      ) : activeRoute === 'synchronization' ? (
        <SynchronizationPage dashboard={dashboard} onNavigate={navigate} />
      ) : (
        <OverviewPage dashboard={dashboard} onNavigate={navigate} />
      )}

      <UnsavedChangesModal
        isOpen={Boolean(pendingRoute)}
        sourceLabel={dirtyState.sourceLabel}
        actionDescription="switch pages"
        onKeepEditing={() => setPendingRoute(null)}
        onDiscard={handleDiscardAndNavigate}
      />
    </DashboardLayout>
  );
}
