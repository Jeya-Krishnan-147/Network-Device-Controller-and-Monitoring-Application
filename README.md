# Network Device Controller and Monitoring Application

## Project Overview

The **Network Device Controller and Monitoring Application** is a centralized system for managing, configuring, and monitoring five simulated network devices. It separates control-plane state (desired configuration stored by the controller) from device-plane state (applied configuration persisted by each device) and provides a modular web dashboard for visibility and operations.

> **Current Status:** Phase 4 Completed — FastAPI controller (`controller/`), SQLite persistence (`devices`, `device_configurations`, `device_sync_state`, `device_status_history`), controller gRPC client, REST endpoints (`/healthz`, `/api/devices`, `/api/devices/{id}/config`, `/api/summary`), `controller/Dockerfile`, controller unit/integration tests, and `docs/CONTROLLER_BACKEND.md` are implemented. Periodic Echo health monitoring loop, 5-device Docker Compose networking, and React dashboard are deferred to later phases.

---

## Main Components

- **Controller (`controller/`):** Central FastAPI backend managing device onboarding, desired configuration state in SQLite, versioned configuration synchronization over gRPC, and periodic health monitoring.
- **Simulated Devices (`device/`):** Five independent containerized device instances (`device1`–`device5`), each exposing a gRPC server, maintaining its own SQLite database on a persistent Docker volume, and storing its applied configuration.
- **Frontend (`frontend/`):** Modular React + Vite (JavaScript) web UI for viewing device inventory, health status, and configuration state.
- **Protocol Contracts (`proto/`):** Shared Protocol Buffers (`.proto`) definitions for controller-to-device gRPC communication.
- **Documentation (`docs/`):** Architecture notes, API/gRPC specifications, and operational guides.

---

## Technology Stack

### Backend
- Python 3.13
- FastAPI
- SQLite
- gRPC (`grpcio`, `grpcio-tools`)
- Protocol Buffers (`protobuf`)
- Pydantic
- Pytest

### Frontend
- React
- JavaScript
- Vite
- Node.js & npm

### Infrastructure
- Docker
- Docker Compose

---

## Architecture Overview

- **Independent Simulated Devices:** Five simulated network devices run in separate Docker containers (`device1` through `device5`).
- **Device Identity & Addressing:** Each device is assigned a unique `DEVICE_ID` and its own static management IP address (final IP addresses and subnet values will be assigned in a later phase). Once onboarded, a device's management IP cannot be modified.
- **Isolated Persistence:** Each device maintains its own SQLite database backed by a dedicated persistent Docker volume.
- **Configuration State & Synchronization:**
  - Initial device configuration starts with `NULL` values.
  - The controller stores the **desired** configuration.
  - Each device stores its **applied** configuration.
  - Configuration synchronization between the controller and devices uses explicit version numbers and acknowledgments.
- **Controller-to-Device Transport:** All communication between the controller and simulated devices uses gRPC and Protocol Buffers.
- **Health Monitoring:**
  - The controller performs periodic gRPC `Echo` health checks every **60 seconds**.
  - Default `Echo` timeout is **5 seconds**.
  - **2 consecutive failed** health checks mark a device as **offline**.

---

## Directory Structure

```text
.
├── controller/
│   ├── app/
│   │   ├── api/
│   │   │   ├── dependencies.py
│   │   │   └── routes/
│   │   │       ├── configurations.py
│   │   │       ├── devices.py
│   │   │       └── summary.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── database.py
│   │   │   ├── exceptions.py
│   │   │   └── logging.py
│   │   ├── grpc/
│   │   │   └── device_client.py
│   │   ├── models/
│   │   │   └── controller.py
│   │   ├── monitoring/
│   │   ├── repositories/
│   │   │   ├── configuration_repository.py
│   │   │   └── device_repository.py
│   │   ├── schemas/
│   │   │   ├── configuration.py
│   │   │   └── device.py
│   │   ├── services/
│   │   │   ├── configuration_service.py
│   │   │   └── device_service.py
│   │   └── main.py
│   ├── tests/
│   │   ├── test_controller_api.py
│   │   ├── test_controller_database.py
│   │   └── test_controller_grpc_client.py
│   ├── Dockerfile
│   └── requirements.txt
├── device/
│   ├── app/
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── exceptions.py
│   │   │   └── logging.py
│   │   ├── grpc_server/
│   │   │   ├── server.py
│   │   │   └── servicer.py
│   │   ├── models/
│   │   │   └── device.py
│   │   ├── repositories/
│   │   │   └── sqlite_repository.py
│   │   ├── services/
│   │   │   └── device_service.py
│   │   └── main.py
│   ├── tests/
│   │   ├── test_device_grpc_integration.py
│   │   └── test_device_unit.py
│   ├── Dockerfile
│   └── requirements.txt
├── docs/
│   ├── CONTROLLER_BACKEND.md
│   ├── GRPC_PROTOCOL.md
│   └── SIMULATED_DEVICE.md
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── assets/
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── layouts/
│   │   ├── pages/
│   │   ├── services/
│   │   └── utils/
│   ├── Dockerfile
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.js
├── proto/
│   └── device.proto
├── scripts/
│   └── generate_proto.sh
├── shared/
│   ├── __init__.py
│   └── proto/
│       └── __init__.py
├── tests/
│   └── test_device_proto_contract.py
├── .env.example
├── .gitignore
├── docker-compose.yml
├── pytest.ini
└── README.md
```

---

## Planned Development Phases

1. **Phase 1 — Project Initialization (Completed):** Directory layout, Python package placeholders, React + Vite setup, configuration skeletons, and documentation.
2. **Phase 2 — gRPC & Protocol Buffers Contract (Completed):** Defined `proto/device.proto` (`DeviceService` with 4 unary RPCs), reproducible Python code generation (`scripts/generate_proto.sh`), contract validation tests, and `docs/GRPC_PROTOCOL.md`.
3. **Phase 3 — Simulated Device Service (Completed):** Implemented the standalone simulated network device (`device/`), SQLite persistence (`device_identity` and initial `NULL` `applied_configuration`), all four `DeviceService` gRPC RPCs, reusable `device/Dockerfile`, unit & real gRPC integration tests, and `docs/SIMULATED_DEVICE.md`.
4. **Phase 4 — Controller Service & REST APIs (Completed):** Implemented controller SQLite persistence (`devices`, `device_configurations`, `device_sync_state`, `device_status_history`), reusable gRPC client, device onboarding & config sync workflows, FastAPI REST endpoints, `controller/Dockerfile`, tests, and `docs/CONTROLLER_BACKEND.md`.
5. **Phase 5 — Health Monitoring Loop & Docker Integration:** Implement periodic 60s Echo health monitor (5s timeout, 2-failure offline threshold) and multi-container Docker Compose orchestration.
6. **Phase 6 — Frontend Dashboard & End-to-End Verification:** Build modular React UI layouts, API service clients, hooks, pages, and components for device management and live monitoring.
