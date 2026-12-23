# NetPilot – Network Device Controller and Monitoring Application

## Project Overview

**NetPilot** is a simulated **Wireless Local Area Network (WLAN) Device Controller and Monitoring Application** for onboarding, configuring, synchronizing, and monitoring five containerized wireless access points (**AP-01** through **AP-05**). It pairs a **FastAPI** modular-monolith controller with five independent **gRPC** simulated AP containers, separating controller-side **desired** configurations from each device's **applied** configuration in isolated **SQLite** databases.

In Docker Compose deployment, an **Nginx** container serves the compiled **React + Vite** Single-Page Application (**SPA**) on port `5173` and reverse-proxies same-origin `/api/` and `/healthz` requests to the controller over `wlan_mgmt_net`.

---

## Project Demonstration

Watch the end-to-end NetPilot demonstration video:

- [Watch NetPilot Project Demo](https://www.image2url.com/r2/default/videos/1798021323224-cd420920-a583-48b0-8595-b437d39c1286.mp4)

---

## Main Features

- **Device Onboarding & Inventory:** Register access points by static IPv4 (`172.20.0.11`–`172.20.0.15`), verify identity (`GetDeviceInfo`) and initial config (`GetConfiguration`) over gRPC, reject duplicate IPs/`device_id`s, and inspect or remove controller registrations.
- **Desired vs. Applied Configuration Management:** Partial or full updates (`device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, `device_type`) with Pydantic validation, immutable `device_id` and `management_ip`, and automatic `config_version` progression.
- **Synchronization Lifecycle & Offline Retention:** Explicit `IN_SYNC`, `PENDING`, and `OUT_OF_SYNC` states, expected-version stale-acknowledgment protection, offline edit merging, and automatic recovery re-synchronization.
- **Health Monitoring & Status History:** Asynchronous background gRPC `Echo` checks (default `60s` interval, `5s` timeout, `2` failures → `OFFLINE`) recording `UNKNOWN`, `ONLINE`, and `OFFLINE` transitions in SQLite (`GET /api/devices/{id}/history`).
- **Interactive Dashboard:** Four views (**Overview**, **Devices**, **Configuration**, **Synchronization**), visibility-aware Auto Refresh (`Off`, `15s`, `30s`, `60s`), `sessionStorage` draft protection, and side-by-side desired vs. live config inspection.

---

## Technology Stack

- **Frontend:** React 19, Vite 8, JavaScript, CSS3, Oxlint, `node --test`, Nginx 1.27
- **Controller Backend:** Python 3.13, FastAPI, Uvicorn, Pydantic v2, SQLite, `grpcio`, `protobuf`, Pytest
- **Simulated Devices:** Python 3.13, `grpcio`, `protobuf`, SQLite, Pytest
- **Infrastructure & Contracts:** Docker, Docker Compose, Protocol Buffers v3 (`proto/device.proto`)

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

---

## Quick Startup

1. Create `.env` from the template:
   ```bash
   cp .env.example .env
   ```
2. Build and start all seven services (`controller`, `ap-01`–`ap-05`, `frontend`):
   ```bash
   docker compose up -d --build
   ```
3. Open the interfaces:
   - **Frontend Dashboard:** `http://localhost:5173`
   - **FastAPI Swagger / OpenAPI UI:** `http://localhost:8000/docs`
   - **Controller Health Check:** `http://localhost:8000/healthz`

*(Named volumes `controller_data` and `device1_data`–`device5_data` persist SQLite state across restarts; avoid `docker compose down -v` unless wiping all databases intentionally.)*

---

## Technical Documentation Index

| # | Document | Topic |
|---:|---|---|
| 01 | [`docs/01_SYSTEM_OVERVIEW.md`](docs/01_SYSTEM_OVERVIEW.md) | System overview, objectives, requirements, stack, and limitations |
| 02 | [`docs/02_SYSTEM_ARCHITECTURE.md`](docs/02_SYSTEM_ARCHITECTURE.md) | High-level, communication, container, and controller architecture + diagrams |
| 03 | [`docs/03_CONTROLLER_BACKEND.md`](docs/03_CONTROLLER_BACKEND.md) | FastAPI controller internals, request pipeline, services, lifespan, and config |
| 04 | [`docs/04_SIMULATED_DEVICE.md`](docs/04_SIMULATED_DEVICE.md) | Simulated AP gRPC server, SQLite persistence, and RPC behavior |
| 05 | [`docs/05_GRPC_AND_PROTOBUF.md`](docs/05_GRPC_AND_PROTOBUF.md) | `proto/device.proto` contract, RPC sequences, stub generation, and timeouts |
| 06 | [`docs/06_CONFIGURATION_AND_SYNC.md`](docs/06_CONFIGURATION_AND_SYNC.md) | Desired vs. applied config, sync states, offline merging, and stale-ack guards |
| 07 | [`docs/07_HEALTH_MONITORING.md`](docs/07_HEALTH_MONITORING.md) | Echo health monitoring loop, offline detection, recovery sync, and status history |
| 08 | [`docs/08_FRONTEND.md`](docs/08_FRONTEND.md) | React + Vite dashboard, routing, draft protection, and visibility-aware refresh |
| 09 | [`docs/09_DATABASE_DESIGN.md`](docs/09_DATABASE_DESIGN.md) | Controller & device SQLite schemas, ER diagrams, migrations, and cascades |
| 10 | [`docs/10_REST_API_REFERENCE.md`](docs/10_REST_API_REFERENCE.md) | Complete FastAPI endpoint reference, validation rules, and JSON examples |
| 11 | [`docs/11_DOCKER_AND_DEPLOYMENT.md`](docs/11_DOCKER_AND_DEPLOYMENT.md) | Docker Compose, static IPs, volumes, Dockerfiles, and Nginx reverse proxy |
| 12 | [`docs/12_TESTING_AND_VERIFICATION.md`](docs/12_TESTING_AND_VERIFICATION.md) | Controller, device, Protobuf contract, and frontend test suites & smoke tests |
| 13 | [`docs/13_DEVELOPER_SETUP.md`](docs/13_DEVELOPER_SETUP.md) | Step-by-step developer installation for macOS/Linux and Windows PowerShell |
| 14 | [`docs/14_TROUBLESHOOTING.md`](docs/14_TROUBLESHOOTING.md) | Common issues, diagnostics, and recovery procedures |

---

## Testing Commands

- **Backend, Device & Protobuf Contract Tests (`68` tests):**
  ```bash
  ./.venv/bin/pytest -v
  ```
- **Frontend Lint, Tests (`36` tests) & Production Build:**
  ```bash
  cd frontend && npm run lint && npm test && npm run build
  ```
- **Docker Compose Configuration Check:**
  ```bash
  docker compose config --quiet
  ```

---

## Repository Structure

```text
.
├── controller/
│   ├── app/                     # FastAPI routes, schemas, services, monitoring, repos, gRPC client
│   ├── tests/                   # 51 controller, monitoring, sync & proto contract tests
│   ├── Dockerfile
│   └── requirements.txt
├── device/
│   ├── app/                     # Simulated AP gRPC server, SQLite repository, service & config
│   ├── tests/                   # 17 device unit & live gRPC integration tests
│   ├── Dockerfile
│   └── requirements.txt
├── docs/                        # 14 numbered technical documentation files (01–14)
├── frontend/
│   ├── public/favicon.svg
│   ├── src/                     # React pages, components, hooks, REST service & utils/tests
│   ├── .dockerignore
│   ├── .oxlintrc.json
│   ├── Dockerfile
│   ├── index.html
│   ├── nginx.conf
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.js
├── proto/device.proto           # Shared Proto3 contract
├── shared/                      # Python package root for generated shared.proto stubs
├── .dockerignore
├── .env.example
├── .gitignore
├── docker-compose.yml
├── pytest.ini
└── README.md
```
