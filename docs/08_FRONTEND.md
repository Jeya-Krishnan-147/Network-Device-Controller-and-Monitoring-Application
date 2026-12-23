# 08. Frontend Documentation

## 1. Frontend Directory Structure

The web dashboard is a React 19 + Vite 8 JavaScript SPA located under [`frontend/`](../frontend):

```text
frontend/
├── Dockerfile                    # Multi-stage Node 22 builder -> Nginx 1.27 runtime
├── .dockerignore                 # Excludes node_modules, dist, .env*, logs, editor files
├── .oxlintrc.json                # Oxlint rules (react/rules-of-hooks, react/only-export-components)
├── index.html                    # Root HTML referencing /favicon.svg and /src/main.jsx
├── nginx.conf                    # Production static hosting + SPA fallback + /api/ & /healthz proxy
├── package.json                  # React 19, Vite 8, Oxlint, node --test
├── vite.config.js                # Local dev/preview proxy (/api & /healthz -> localhost:8000)
├── public/favicon.svg
└── src/
    ├── main.jsx                  # React StrictMode mount importing index.css and App.jsx
    ├── App.jsx                   # Hash router (#/overview, #/devices, #/configuration, #/synchronization)
    ├── index.css                 # Application design system and responsive layout styles
    ├── layouts/
    │   └── DashboardLayout.jsx   # Responsive shell combining Sidebar + mobile topbar + main area
    ├── pages/
    │   ├── OverviewPage.jsx      # Summary cards, status/sync/version charts, registered devices table
    │   ├── DevicesPage.jsx       # Search/filter inventory table, Register/View/Delete modals
    │   ├── ConfigurationPage.jsx # Split table + right-side ConfigurationPanel workspace
    │   └── SynchronizationPage.jsx # Sync summary, table, 3 sync charts & SyncDetailModal
    ├── components/               # 19 reusable UI components
    ├── hooks/
    │   └── useOverviewDashboard.js # Central snapshot fetch, interval polling, visibility recovery
    ├── services/
    │   └── controllerApi.js      # REST API client (same-origin prod paths, cache: no-store on GET)
    └── utils/
        ├── dashboardUtils.js     # Formatting, badge meta, filters, validation, chart builders
        ├── deviceHistory.js      # History sorting newest-first & status badge mapping
        └── formDraftStorage.js   # sessionStorage draft persistence & dirty comparison helpers
```

---

## 2. Entry Point, Routing & Navigation

- **Entry Point ([`main.jsx`](../frontend/src/main.jsx)):** Mounts `<App />` inside React `<StrictMode>` with [`index.css`](../frontend/src/index.css).
- **Hash Routing ([`App.jsx`](../frontend/src/App.jsx)):** Uses URL hash routing (`#/overview`, `#/devices`, `#/configuration`, `#/synchronization`) so deep links and page refreshes work cleanly with both Vite and Nginx without server-side URL rewriting issues.
- **Navigation Protection:** `App.jsx` tracks form `dirtyState` from `DevicesPage` and `ConfigurationPage`. Attempting to switch routes (via sidebar click or browser hash change) while a form has unsaved edits triggers `UnsavedChangesModal` (`Keep Editing` or `Discard & Switch`).
- **Sidebar ([`Sidebar.jsx`](../frontend/src/components/Sidebar.jsx)):** Displays the 4 navigation items, mobile drawer backdrop, controller status indicator (`Controller Online`, `Controller Offline`, or `Checking Controller`), and version footer (`v0.4.0`). Health monitoring information is integrated directly into **Overview** and **Devices** (no separate Health route).

---

## 3. Page Capabilities & Components

### A. Overview ([`OverviewPage.jsx`](../frontend/src/pages/OverviewPage.jsx))
- **Summary Cards (`SummaryCards.jsx`):** Total Devices, Online Devices, Offline Devices, Out of Sync, In Sync, plus conditional status pills when `unknown_devices > 0` or `pending_devices > 0`.
- **Charts:** `DeviceStatusChart.jsx` & `SynchronizationStatusChart.jsx` (using `DonutChart.jsx`) and `ConfigurationVersionChart.jsx`.
- **Table:** `RegisteredDevicesTable.jsx` showing device details, health/sync badges, config version, last-seen timestamp, and quick navigation menu.

### B. Devices ([`DevicesPage.jsx`](../frontend/src/pages/DevicesPage.jsx))
- Searchable (name, device ID, management IP, SSID) and filterable (health status, sync status) paginated table (`10` per page).
- **`RegisterDeviceModal.jsx`:** Accepts IPv4 `management_ip`, explains the gRPC onboarding steps, validates IPv4 locally (`isValidIpv4`), submits `POST /api/devices`, and shows gRPC/duplicate/validation errors cleanly. Supports `sessionStorage` draft restoration and unsaved-changes confirmation.
- **`DeviceDetailModal.jsx`:** Fetches `GET /api/devices/{id}` and `GET /api/devices/{id}/history` independently. Displays controller record metadata, desired config, `last_error`, and the **Device Status History** list (`previous_status → new_status` badges, formatted timestamp, and transition reason, sorted newest-first via [`deviceHistory.js`](../frontend/src/utils/deviceHistory.js)). History errors do not block viewing device details.
- **`DeleteDeviceModal.jsx`:** Confirms controller unregistration (`DELETE /api/devices/{id}`), clarifying that the Docker AP container itself is not deleted or stopped.

### C. Configuration ([`ConfigurationPage.jsx`](../frontend/src/pages/ConfigurationPage.jsx))
- Displays `ConfigurationSummaryCards.jsx`, searchable/filterable table, and right-side [`ConfigurationPanel.jsx`](../frontend/src/components/ConfigurationPanel.jsx) (`Configuration` and `Details` tabs).
- `Device ID` and `Management IP` remain read-only; editable fields are `device_name`, `ssid`, `vlan_id`, `mac_address`, `location`, and `device_type`.
- Form state (`formValues`, `baselineValues`) stays isolated from periodic dashboard polling so auto-refresh never overwrites unsaved user input. Unsaved edits persist per device in `sessionStorage` (`formDraftStorage.js`).
- Distinguishes outcomes via `interpretConfigurationSaveResult()` and `interpretConfigurationSaveError()` (e.g., applied & `IN_SYNC`, saved while `OFFLINE` and queued as `OUT_OF_SYNC`, or `502` gRPC failure).

### D. Synchronization ([`SynchronizationPage.jsx`](../frontend/src/pages/SynchronizationPage.jsx))
- Renders `ConfigurationSummaryCards.jsx`, searchable/filterable synchronization table, three charts (`SynchronizationStatusChart.jsx`, `VerticalVersionChart.jsx`, `LastSyncRecencyChart.jsx`), and [`SyncDetailModal.jsx`](../frontend/src/components/SyncDetailModal.jsx) showing **Controller Desired Configuration** (`Controller SQLite`) side by side with **Device Applied Configuration** (`Live via gRPC` or `Unreachable`).

---

## 4. API Communication, Auto Refresh & Visibility Handling

- **API Client ([`controllerApi.js`](../frontend/src/services/controllerApi.js)):**
  - `getApiBaseUrl()` returns `""` in Vite production builds (`import.meta.env.PROD`) so browser requests go same-origin (`/api/*`, `/healthz`) through Nginx, while `resolveApiBaseUrl()` defaults to `http://localhost:8000` in dev/Node tests (unless `VITE_API_BASE_URL` overrides it).
  - `requestJson()` sets `cache: 'no-store'` on all `GET` requests so browsers never return stale cached device/summary payloads.
  - `fetchOverviewSnapshot()` fetches `/healthz`, `/api/summary`, `/api/devices`, and per-device `/api/devices/{id}` details in parallel, falling back gracefully to list fields if an individual detail call fails.
- **State, Polling & Visibility Recovery ([`useOverviewDashboard.js`](../frontend/src/hooks/useOverviewDashboard.js)):**
  - Runs at the root in `App.jsx` and shares `dashboard` state (`summary`, `devices`, `controllerOnline`, `loading`, `isRefreshing`, `error`, `lastUpdated`, `refreshIntervalSeconds`, `setRefreshIntervalSeconds`, `refreshNow`) across all 4 pages.
  - **Auto Refresh Selector (`DashboardHeader.jsx`):** `Off` (`0`), `15 seconds`, `30 seconds` (default), `60 seconds`.
  - **Overlap & Stale Request Guards:** `inFlightRef` prevents overlapping automatic polls; manual `Refresh` (`force: true`) aborts any prior in-flight `AbortController` and uses monotonically increasing `requestIdRef` so superseded responses are discarded.
  - **Visibility Recovery (`createAutoRefreshBinding`):** Registers a `document` `visibilitychange` listener alongside `window.setInterval`. When returning to a visible tab after `>= refreshIntervalSeconds * 1000` since `lastRefreshAttemptAtRef`, it triggers an immediate `loadSnapshot({ force: false })` and restarts the interval timer. When set to `Off` (`0`), neither the timer nor the visibility listener is registered.
