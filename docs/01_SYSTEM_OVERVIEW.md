# 01. System Overview

## 1. What NetPilot Is

**NetPilot** is a simulated **Wireless Local Area Network (WLAN) Device Controller and Monitoring Application**. It provides a centralized control plane and web dashboard for onboarding, configuring, synchronizing, and monitoring five independent containerized wireless access points (**AP-01** through **AP-05**).

NetPilot separates **control-plane state** (desired configurations managed by the controller) from **device-plane state** (applied configurations persisted locally by each simulated access point). Operators interact exclusively with a React web user interface (**UI**) or FastAPI Representational State Transfer (**REST**) Application Programming Interface (**API**), while the controller communicates with the simulated devices exclusively using Google Remote Procedure Call (**gRPC**) and Protocol Buffers (**Protobuf**).

---

## 2. Why the Project Was Developed & Problems It Solves

Managing multiple network devices introduces classic distributed-systems challenges:

1. **Split Desired vs. Applied State:** Saving a configuration in a central controller does not automatically mean the remote device applied it. NetPilot tracks both states separately and verifies explicit version acknowledgments before marking a device `IN_SYNC`.
2. **Offline Device Updates:** Network devices temporarily disconnect or reboot. NetPilot allows operators to save partial configuration edits while a device is offline, retains and merges those desired settings in controller storage, and pushes the latest complete state automatically when the device recovers.
3. **Concurrent / Stale Acknowledgments:** If an operator saves configuration version `v2` while `v1` is still in flight or retrying, a delayed `v1` response must not incorrectly mark the device `IN_SYNC`. NetPilot enforces expected-version guards and per-device locks.
4. **Continuous Availability Visibility:** Operators need near-real-time device health (`ONLINE`, `OFFLINE`, `UNKNOWN`) and an audit trail of status transitions without manually polling every access point.
5. **Reproducible Multi-Device Simulation:** Testing controller behavior against five isolated devices without physical hardware requires separate containers, static management Internet Protocol (**IP**) addresses, and isolated persistent databases.

---

## 3. Project Objectives

- Provide a centralized modular-monolith controller (`controller/`) managing five independent simulated AP containers (`device/`).
- Enforce strict protocol boundaries:
  - **Browser ↔ Nginx ↔ Controller:** HTTP / JavaScript Object Notation (**JSON**) over REST.
  - **Controller ↔ Simulated APs:** HTTP/2 binary gRPC using a shared Proto3 contract ([`proto/device.proto`](../proto/device.proto)).
- Maintain independent per-device SQLite persistence backed by Docker named volumes so container restarts preserve both controller records and device applied configurations.
- Offer an intuitive single-page React dashboard for inventory, onboarding, configuration editing, synchronization analytics, and health status history.

---

## 4. Major Features

| Feature Area | Implemented Capabilities | Primary Source References |
|---|---|---|
| **Device Onboarding** | Onboard devices by IPv4 management IP; verify `device_id` and `management_ip` via `GetDeviceInfo`; inspect initial config/version via `GetConfiguration`; reject duplicate IP, duplicate `device_id`, or unreachable devices without partial DB writes. | [`controller/app/services/device_service.py`](../controller/app/services/device_service.py) |
| **Configuration Management** | Partial or full updates for `device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, and `device_type`; strict Pydantic v2 validation; immutable `device_id` and `management_ip`; automatic `config_version` increment on real changes. | [`controller/app/services/configuration_service.py`](../controller/app/services/configuration_service.py), [`controller/app/schemas/configuration.py`](../controller/app/schemas/configuration.py) |
| **Synchronization Lifecycle** | Explicit `IN_SYNC`, `PENDING`, and `OUT_OF_SYNC` tracking; offline queueing; expected-version acknowledgment validation; automatic recovery re-synchronization. | [`controller/app/repositories/configuration_repository.py`](../controller/app/repositories/configuration_repository.py) |
| **Health Monitoring & History** | Asynchronous background gRPC `Echo` checks (default `60s` interval, `5s` timeout, `2` consecutive failures → `OFFLINE`); transition history (`UNKNOWN`, `ONLINE`, `OFFLINE`) persisted with timestamps and reasons. | [`controller/app/monitoring/health_monitor.py`](../controller/app/monitoring/health_monitor.py) |
| **Web Dashboard** | Four-view React + Vite SPA (`Overview`, `Devices`, `Configuration`, `Synchronization`); visibility-aware Auto Refresh (`Off`, `15s`, `30s`, `60s`); `sessionStorage` draft protection; Device Details modal with status transition history; Sync comparison modal. | [`frontend/src/App.jsx`](../frontend/src/App.jsx), [`frontend/src/hooks/useOverviewDashboard.js`](../frontend/src/hooks/useOverviewDashboard.js) |
| **Container Orchestration** | Seven-service Docker Compose stack on a dedicated bridge network (`wlan_mgmt_net`, `172.20.0.0/24`) with Nginx reverse proxy and six persistent SQLite volumes. | [`docker-compose.yml`](../docker-compose.yml), [`frontend/nginx.conf`](../frontend/nginx.conf) |

---

## 5. Technology Stack

| Layer | Technologies | Notes |
|---|---|---|
| **Frontend** | React 19, Vite 8, JavaScript (ES modules), CSS3, Nginx 1.27 | Built via Node.js 22 (`npm run build`), served via Nginx with reverse proxying for `/api/` and `/healthz`. |
| **Controller Backend** | Python 3.13, FastAPI, Uvicorn, Pydantic v2, `sqlite3`, `grpcio`, `protobuf` | Modular monolith exposing REST endpoints and running async `HealthMonitorService` inside FastAPI lifespan. |
| **Simulated Devices** | Python 3.13, `grpcio`, `protobuf`, `sqlite3`, `ThreadPoolExecutor` | Lightweight gRPC servers without FastAPI/HTTP overhead; each binds `0.0.0.0:50051`. |
| **Contracts & Serialization** | Protocol Buffers v3 (`proto/device.proto`), `grpcio-tools` | Python stubs (`shared/proto/device_pb2*.py`) generated inline during Docker builds. |
| **Containerization** | Docker, Docker Compose | One controller container, five AP containers, one Nginx frontend container. |
| **Testing & Linting** | Pytest (Python), Node built-in test runner (`node --test`), Oxlint | `68` Python tests (`51` controller + `17` device) and `36` frontend unit tests. |

---

## 6. System Components & Overall Working Principle

NetPilot consists of **three runtime tiers**:

1. **Frontend Container (`wlan-frontend`, port `5173 -> 80`):** Serves static React assets and proxies `/api/*` and `/healthz` over Docker DNS to `http://controller:8000`.
2. **Controller Container (`wlan-controller`, `172.20.0.2:8000`):** Handles HTTP requests, validates payloads, persists controller state in `controller_data:/data/controller.db`, invokes `GrpcDeviceClient` to manage APs on port `50051`, and runs `HealthMonitorService` in the background.
3. **Simulated AP Containers (`wlan-ap-01`–`wlan-ap-05`, `172.20.0.11`–`172.20.0.15:50051`):** Five identical device images configured via environment variables (`DEVICE_ID`, `MANAGEMENT_IP`), each persisting identity and applied configuration in its own `/data/device.db` SQLite volume (`device1_data`–`device5_data`).

In normal operation, a user accesses `http://localhost:5173` in a browser, registers each AP by its static management IP (`172.20.0.11`–`172.20.0.15`), edits Wi-Fi settings (such as Service Set Identifier (**SSID**) or Virtual Local Area Network (**VLAN**) ID), and monitors live health and synchronization status across the dashboard.

---

## 7. Functional & Non-Functional Requirements

### Functional Requirements
- Register and remove access points in controller management without stopping simulated containers.
- Enforce uniqueness on both `management_ip` and `device_id`, and reject modification of `device_id` or `management_ip` after onboarding.
- Support partial configuration edits across six fields (`device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, `device_type`).
- Distinguish controller desired config (`device_configurations`) from device applied config (`applied_configuration`).
- Detect unreachable devices after configurable consecutive `Echo` failures and trigger automatic configuration reconciliation on recovery.
- Provide aggregate summary counts (`/api/summary`) and per-device transition history (`/api/devices/{id}/history`).

### Non-Functional Requirements
- **Data Persistence:** Controller and device SQLite connections use `PRAGMA synchronous = FULL` and explicit `BEGIN IMMEDIATE` transactions backed by persistent Docker volumes.
- **Concurrency Safety:** Per-device state and synchronization locks (`threading.Lock`) plus SQLite `RLock` protect concurrent REST updates and background monitoring loops.
- **Non-Blocking Monitoring:** Synchronous gRPC calls in `HealthMonitorService` execute via `asyncio.to_thread()` so REST endpoints remain responsive even when a device times out.
- **Build & Runtime Hygiene:** Secrets and `.env` are excluded from Git and Docker contexts; backend test suites (`controller/tests/`, `device/tests/`) are excluded from Docker images via `.dockerignore`.

---

## 8. System Limitations

- **Simulated Devices:** `device/` simulates configuration storage and gRPC responses in SQLite; it does not emit real IEEE 802.11 radio frames or configure OS network interfaces.
- **No Authentication / Role-Based Access Control (RBAC):** FastAPI endpoints and the React UI do not currently implement user login, tokens, or API authentication.
- **Unencrypted Internal Transport:** gRPC channels use `grpc.insecure_channel` on the isolated `wlan_mgmt_net` Docker bridge, and Nginx listens on HTTP port `80` (no TLS/HTTPS termination configured).
- **In-Memory Consecutive Failure Counter:** `HealthMonitorService._failure_counts` is held in controller memory (`0` on controller restart), while persisted `device_status_history` and configurations survive restarts.
- **Device Metadata Updates (`PUT /api/devices/{id}`):** Refreshes the `updated_at` timestamp only; configurable properties (`device_name`, `location`, `device_type`, `ssid`, `vlan_id`, `mac_address`) are updated via `PUT /api/devices/{id}/config`.
- **Single-Row Device Identity:** Each device container's SQLite database enforces a single identity row via a `BEFORE INSERT` trigger matching its runtime `DEVICE_ID` and `MANAGEMENT_IP`.
