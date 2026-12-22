# NetPilot – Network Device Controller and Monitoring Application

## Project Overview

**NetPilot** is a simulated Network Device Controller and Monitoring Application for onboarding, configuring, synchronizing, and monitoring five containerized wireless access points (`AP-01` through `AP-05`). It pairs a modular-monolith **FastAPI** controller backend with five independent **gRPC** simulated device containers, separating controller-side **desired** configuration from each device's **applied** configuration in isolated SQLite databases.

In production Docker deployment, the React + Vite frontend is served by **Nginx**, which reverse-proxies same-origin `/api/` and `/healthz` requests to the controller over the Docker bridge network (`wlan_mgmt_net`).

---

## Main Components

- **Controller (`controller/`):** FastAPI modular-monolith backend providing REST APIs (`/healthz`, `/api/devices`, `/api/devices/{id}/config`, `/api/devices/{id}/history`, `/api/summary`), SQLite persistence, gRPC client communication, periodic `Echo` health monitoring, and automatic configuration re-synchronization. See [`docs/CONTROLLER_BACKEND.md`](docs/CONTROLLER_BACKEND.md).
- **Simulated AP Devices (`device/`):** Five standalone Docker containers (`wlan-ap-01`–`wlan-ap-05`) running the same Python gRPC server image, each with a unique `DEVICE_ID`, static management IP, and dedicated persistent SQLite volume. See [`docs/SIMULATED_DEVICE.md`](docs/SIMULATED_DEVICE.md).
- **Frontend (`frontend/`):** React + Vite single-page application served via Nginx in Docker (`wlan-frontend` on port `5173`), featuring **Overview**, **Devices**, **Configuration**, and **Synchronization** views, visibility-aware Auto Refresh (`Off`, `15s`, `30s`, `60s`), manual Refresh, form draft protection, and device online/offline history inspection.
- **Protocol Contracts (`proto/`):** Shared Proto3 contract ([`proto/device.proto`](proto/device.proto)) compiled into package-qualified Python gRPC modules (`shared/proto/`) directly during controller and device Docker builds. See [`docs/GRPC_PROTOCOL.md`](docs/GRPC_PROTOCOL.md).

---

## Technology Stack

- **Frontend:** React 19, Vite 8, JavaScript, Oxlint, Node test runner (`node --test`), Nginx 1.27 (production static hosting & reverse proxy)
- **Controller Backend:** Python 3.13, FastAPI, Uvicorn, Pydantic v2, SQLite, gRPC (`grpcio`, `grpcio-tools`), Protocol Buffers (`protobuf`), Pytest
- **Simulated Devices:** Python 3.13, gRPC (`grpcio`, `grpcio-tools`), Protocol Buffers (`protobuf`), SQLite, Pytest
- **Orchestration:** Docker & Docker Compose (`wlan_mgmt_net` bridge network + named persistent volumes)

---

## Architecture Overview

```text
Browser (:5173) ──HTTP──▶ Nginx (wlan-frontend:80)
                             │  /api/* & /healthz
                             ▼
                     FastAPI Controller (wlan-controller:8000, 172.20.0.2)
                             │  gRPC over wlan_mgmt_net (:50051)
                             ├──▶ AP-01 (wlan-ap-01, 172.20.0.11)
                             ├──▶ AP-02 (wlan-ap-02, 172.20.0.12)
                             ├──▶ AP-03 (wlan-ap-03, 172.20.0.13)
                             ├──▶ AP-04 (wlan-ap-04, 172.20.0.14)
                             └──▶ AP-05 (wlan-ap-05, 172.20.0.15)
```

- **Frontend Isolation & Reverse Proxy:** The browser communicates only with the frontend origin; Nginx serves compiled React assets with SPA routing fallback (`try_files $uri $uri/ /index.html`) and proxies `/api/` and `/healthz` to `http://controller:8000`. The frontend never communicates directly with device containers.
- **Device Identity & Static IPs:** Each simulated AP has an immutable `DEVICE_ID` (`AP-01`–`AP-05`) and static IP (`172.20.0.11`–`172.20.0.15` on `172.20.0.0/24`). Duplicate IPs and duplicate `device_id` values are rejected during onboarding.
- **Synchronization Lifecycle (`IN_SYNC`, `PENDING`, `OUT_OF_SYNC`):**
  - On registration, the controller verifies the device's `GetDeviceInfo` and `GetConfiguration` responses and initializes `IN_SYNC` when versions match (or `OUT_OF_SYNC` if verification fails).
  - On configuration update, desired values are persisted with incremented `config_version` (when values change) and marked `PENDING` before pushing via `ApplyConfiguration`; a matching `applied_version` acknowledgment moves the device to `IN_SYNC`, while offline state, timeouts, rejections, or mismatches mark `OUT_OF_SYNC` with the desired configuration retained.
- **Health Monitoring & Automatic Re-Synchronization:**
  - The controller runs an asynchronous background loop sending gRPC `Echo` requests every `HEALTH_CHECK_INTERVAL_SECONDS` (default `60s`, deadline `GRPC_TIMEOUT_SECONDS=5s`).
  - After `HEALTH_CHECK_FAILURE_THRESHOLD` (`2`) consecutive failures, a device transitions to `OFFLINE` and records the transition in `device_status_history`.
  - When a device responds again (`OFFLINE -> ONLINE`), the monitor logs the recovery and invokes `ConfigurationService.resynchronize_device()` to push the latest desired configuration if synchronization is still pending or `OUT_OF_SYNC`.

---

## Directory Structure

```text
.
├── controller/
│   ├── app/
│   │   ├── api/                 # Dependencies, routes (/devices, /config, /history, /summary)
│   │   ├── core/                # Config, SQLite database lifecycle, exceptions, logging
│   │   ├── grpc/                # GrpcDeviceClient
│   │   ├── models/              # Controller dataclasses & status constants
│   │   ├── monitoring/          # Async HealthMonitorService
│   │   ├── repositories/        # Device, history, summary, config & sync repositories
│   │   ├── schemas/             # Pydantic request/response models & validators
│   │   ├── services/            # Device onboarding & versioned sync services
│   │   └── main.py              # FastAPI app factory, lifespan, CORS & /healthz
│   ├── tests/                   # Controller unit, API, DB, monitoring, sync & proto contract tests
│   ├── Dockerfile
│   └── requirements.txt
├── device/
│   ├── app/
│   │   ├── core/                # Device config, exceptions, logging
│   │   ├── grpc_server/         # DeviceServiceGrpcServicer & server lifecycle
│   │   ├── models/              # Device dataclasses
│   │   ├── repositories/        # SQLiteDeviceRepository
│   │   ├── services/            # DeviceService (identity, config versioning, Echo)
│   │   └── main.py              # Device entrypoint & signal handling
│   ├── tests/                   # Device unit & gRPC integration tests
│   ├── Dockerfile
│   └── requirements.txt
├── docs/
│   ├── CONTROLLER_BACKEND.md
│   ├── GRPC_PROTOCOL.md
│   └── SIMULATED_DEVICE.md
├── frontend/
│   ├── public/favicon.svg
│   ├── src/
│   │   ├── components/          # Modals, charts, tables, header, sidebar, status badges
│   │   ├── hooks/               # useOverviewDashboard (polling + visibility recovery)
│   │   ├── layouts/             # DashboardLayout
│   │   ├── pages/               # Overview, Devices, Configuration, Synchronization
│   │   ├── services/            # controllerApi REST client
│   │   ├── utils/               # Dashboard formatters, deviceHistory, formDraftStorage
│   │   ├── App.jsx
│   │   ├── index.css
│   │   └── main.jsx
│   ├── .dockerignore
│   ├── .oxlintrc.json
│   ├── Dockerfile               # Multi-stage Node 22 + Nginx 1.27 build
│   ├── index.html
│   ├── nginx.conf               # SPA routing + /api/ and /healthz reverse proxy
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.js           # Dev/preview proxy to localhost:8000
├── proto/
│   └── device.proto
├── shared/
│   ├── __init__.py
│   └── proto/__init__.py        # Generated *_pb2*.py files are gitignored/dockerignored
├── .dockerignore
├── .env.example
├── .gitignore
├── docker-compose.yml
├── pytest.ini
└── README.md
```

---

## Quick Start (Docker Compose)

1. Create `.env` from `.env.example` (adjusting values if needed):
   ```bash
   cp .env.example .env
   ```
2. Build and start all seven services (`controller`, `ap-01`–`ap-05`, and `frontend`):
   ```bash
   docker compose up -d --build
   ```
3. Access the application:
   - **Frontend Dashboard:** `http://localhost:5173`
   - **Controller API & Swagger Docs:** `http://localhost:8000/docs` (or `/healthz`)

Persistent SQLite volumes (`controller_data` and `device1_data`–`device5_data`) preserve controller state and all five devices' applied configurations across container restarts.

---

## Verification Commands

- **Backend, Device & Proto Contract Tests:**
  ```bash
  .venv/bin/pytest -v
  ```
- **Frontend Lint, Tests & Production Build:**
  ```bash
  cd frontend && npm run lint && npm test && npm run build
  ```
- **Docker Compose Validation:**
  ```bash
  docker compose config --quiet
  ```
