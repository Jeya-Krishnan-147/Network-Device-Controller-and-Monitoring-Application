# Network Device Controller and Monitoring Application

## Project Overview

The **Network Device Controller and Monitoring Application** is a centralized system for managing, configuring, and monitoring five simulated network devices. It separates control-plane state (desired configuration stored by the controller) from device-plane state (applied configuration persisted by each device) and provides a modular web dashboard for visibility and operations.

> **Current Status:** Phase 1 — Project directory structure and baseline configuration initialized. Application logic, gRPC contracts, database models, and container builds are not implemented yet.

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
│   │   │   └── routes/
│   │   ├── core/
│   │   ├── grpc/
│   │   ├── models/
│   │   ├── monitoring/
│   │   ├── repositories/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── main.py
│   ├── tests/
│   ├── Dockerfile
│   └── requirements.txt
├── device/
│   ├── app/
│   │   ├── core/
│   │   ├── grpc_server/
│   │   ├── models/
│   │   ├── repositories/
│   │   ├── services/
│   │   └── main.py
│   ├── tests/
│   ├── Dockerfile
│   └── requirements.txt
├── docs/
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
├── .env.example
├── .gitignore
├── docker-compose.yml
└── README.md
```

---

## Planned Development Phases

1. **Phase 1 — Project Initialization (Current):** Directory layout, Python package placeholders, React + Vite setup, configuration skeletons, and documentation.
2. **Phase 2 — gRPC & Protocol Buffers Contract:** Define `.proto` schemas (Echo health check, configuration push/sync with version numbers and acknowledgments) and code generation workflow.
3. **Phase 3 — Simulated Device Service:** Implement device SQLite persistence (starting with `NULL` config), gRPC server handlers, and unit tests.
4. **Phase 4 — Controller Service & Monitoring:** Implement controller SQLite persistence (desired state), device onboarding (immutable management IP), config synchronization, 60s Echo health monitor (5s timeout, 2-failure offline threshold), and FastAPI endpoints.
5. **Phase 5 — Frontend Dashboard:** Build modular UI layouts, API service clients, hooks, pages, and components for device management and live monitoring.
6. **Phase 6 — Containerization & Integration:** Finalize Dockerfiles, Docker Compose networking (static management IPs/subnets), persistent volumes, and end-to-end verification.
