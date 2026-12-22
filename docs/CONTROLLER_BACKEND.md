# Controller Backend Documentation (`controller/`)

## 1. Controller Architecture

The central controller is a **modular monolith** built with FastAPI, SQLite, and gRPC inside `controller/app/`:

```text
controller/app/
├── api/
│   ├── dependencies.py          # Dependency providers & domain->schema mappers
│   └── routes/
│       ├── devices.py           # /api/devices CRUD, onboarding & status history routes
│       ├── configurations.py    # /api/devices/{id}/config routes
│       └── summary.py           # /api/summary route
├── core/
│   ├── config.py                # Environment configuration & validation
│   ├── database.py              # SQLite schema initialization & transaction manager
│   ├── exceptions.py            # Application-level domain/gRPC/DB exceptions
│   └── logging.py               # Structured stdout logging
├── grpc/
│   └── device_client.py         # Reusable gRPC client (GetDeviceInfo, GetConfiguration, ApplyConfiguration, Echo)
├── models/
│   └── controller.py            # Internal dataclasses & status constants
├── monitoring/
│   └── health_monitor.py        # Async periodic Echo health monitor & recovery re-sync trigger
├── repositories/
│   ├── device_repository.py         # Device, status history & summary queries
│   └── configuration_repository.py  # Desired configuration & sync state persistence
├── schemas/
│   ├── device.py                # Pydantic request/response schemas for devices, history & summary
│   └── configuration.py         # Pydantic validation for configuration updates (MAC, VLAN, strings)
├── services/
│   ├── device_service.py        # Onboarding verification, device lifecycle & history lookup
│   └── configuration_service.py # Desired config merge, versioning, gRPC push & re-sync workflow
└── main.py                      # FastAPI app factory, lifespan, CORS, exception handlers & /healthz
```

---

## 2. Layer Responsibilities

- **`api/routes/`**: HTTP routing, request parsing, and response serialization. Routes contain no direct SQL or gRPC calls.
- **`schemas/`**: Pydantic v2 validation (`IPv4Address`, MAC address regex, VLAN `1`–`4094`, non-empty strings, immutable identity protection).
- **`services/`**: Orchestrates onboarding identity/configuration verification, per-device locked configuration merging/version progression, and gRPC synchronization transitions.
- **`monitoring/`**: Runs `HealthMonitorService` asynchronously in the FastAPI lifespan loop to check device availability via gRPC `Echo`, record health transitions, and reconcile out-of-sync devices when online.
- **`repositories/`**: Parameterized SQLite queries and atomic database transactions with version-guarded sync state updates.
- **`grpc/`**: Manages short-lived `grpc.insecure_channel` connections to `<management_ip>:<port>` with deadlines (`GRPC_TIMEOUT_SECONDS`) and translates `grpc.RpcError` into `DeviceCommunicationError`.
- **`core/`**: Environment settings, database lifecycle, exception hierarchy, and logging.

---

## 3. Database Schema

Tables and indexes are created/migrated automatically during controller startup (`ControllerDatabase.initialize()`) without deleting existing records:

### `devices`
| Column | Type | Constraints |
| :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `device_id` | `TEXT` | `UNIQUE NOT NULL` |
| `management_ip` | `TEXT` | `UNIQUE NOT NULL` |
| `created_at` | `TEXT` | `NOT NULL` (UTC ISO-8601) |
| `updated_at` | `TEXT` | `NOT NULL` (UTC ISO-8601) |

### `device_configurations`
| Column | Type | Constraints / Initial Value |
| :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `device_record_id` | `INTEGER` | `UNIQUE NOT NULL`, FK -> `devices(id) ON DELETE CASCADE` |
| `device_name` | `TEXT` | `NULL` |
| `mac_address` | `TEXT` | `NULL` |
| `ssid` | `TEXT` | `NULL` |
| `vlan_id` | `INTEGER` | `NULL` |
| `location` | `TEXT` | `NULL` |
| `device_type` | `TEXT` | `NULL` |
| `config_version` | `INTEGER` | `NOT NULL DEFAULT 0` |
| `last_config_update` | `TEXT` | `NULL` |
| `updated_at` | `TEXT` | `NOT NULL` |

### `device_sync_state`
| Column | Type | Constraints / Initial Value |
| :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `device_record_id` | `INTEGER` | `UNIQUE NOT NULL`, FK -> `devices(id) ON DELETE CASCADE` |
| `sync_status` | `TEXT` | `NOT NULL` (`IN_SYNC` when onboarding verification passes, or `OUT_OF_SYNC` on mismatch) |
| `last_sync_attempt` | `TEXT` | `NULL` |
| `last_successful_sync` | `TEXT` | `NULL` |
| `last_error` | `TEXT` | `NULL` |

### `device_status_history`
| Column | Type | Constraints / Initial Value |
| :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `device_record_id` | `INTEGER` | `NOT NULL`, FK -> `devices(id) ON DELETE CASCADE` |
| `previous_status` | `TEXT` | `NULL` (populated on status transitions; `NULL` on initial `UNKNOWN` entry) |
| `status` | `TEXT` | `NOT NULL` (`UNKNOWN` on registration) |
| `changed_at` | `TEXT` | `NOT NULL` (UTC ISO-8601) |
| `reason` | `TEXT` | `NULL` |

---

## 4. Device Onboarding Workflow (`POST /api/devices`)

1. Validate `management_ip` as a valid IPv4 address (`422` if invalid).
2. Check if `management_ip` is already registered (`409` if duplicate).
3. Connect to `<management_ip>:<DEVICE_GRPC_PORT>` and invoke `GetDeviceInfo` (`502` if unreachable or timed out).
4. Verify non-empty `device_id` and that the returned `management_ip` matches the requested IP (`502` on mismatch).
5. Verify the returned `device_id` is not already registered (`409` if duplicate).
6. Call `GetConfiguration` (without calling `ApplyConfiguration`) to retrieve the device's existing configuration and verify `applied_version` matches `config_version`.
7. Atomically insert `devices`, `device_configurations` (mirroring the verified device config/version), `device_sync_state` (`IN_SYNC` when verified, `OUT_OF_SYNC` if inconsistent), and an initial `UNKNOWN` entry in `device_status_history`. If any step fails, no partial database records are created.

---

## 5. gRPC Communication

`GrpcDeviceClient` (`controller/app/grpc/device_client.py`) uses `shared/proto/device_pb2.py` and `shared/proto/device_pb2_grpc.py` to call all four `DeviceService` RPCs:

- `GetDeviceInfo` (device onboarding identity verification)
- `GetConfiguration` (onboarding verification and live applied config inspection via `GET /api/devices/{id}/config`)
- `ApplyConfiguration` (pushing desired configuration during updates and automatic re-synchronization)
- `Echo` (periodic background health monitoring)

Every call opens a channel to `<management_ip>:<port>`, enforces `GRPC_TIMEOUT_SECONDS` as its RPC deadline, closes the channel on exit, and maps `grpc.RpcError` to `DeviceCommunicationError`.

---

## 6. Configuration Update & Synchronization Lifecycle (`PUT /api/devices/{id}/config`)

1. Acquire per-device state lock and load the device and its existing desired configuration (`404` if missing).
2. Merge supplied fields with existing desired values (omitted fields stay unchanged; unconfigured fields remain `NULL`).
3. If configuration values changed (or `config_version == 0`), increment `config_version` by `1` and persist desired configuration with `sync_status = PENDING` and `last_sync_attempt`. If values are identical to an existing non-zero desired config, retain `config_version` and mark the new attempt `PENDING`.
4. If the device's health status is currently `OFFLINE`, retain the desired configuration in SQLite, immediately mark `OUT_OF_SYNC` (`expected_version`-guarded), and return `applied=False` without blocking on gRPC.
5. Otherwise, acquire per-device sync lock, verify the attempt was not superseded by a newer update, and push the complete desired configuration over gRPC `ApplyConfiguration`.
6. Mark `IN_SYNC` (updating `last_successful_sync` and clearing `last_error`) **only** when the device returns `success=True` with `applied_version == desired_config_version`, using an expected-version guard so stale responses cannot mark newer updates `IN_SYNC`.
7. If gRPC delivery fails, times out, or returns an unexpected version/rejection, retain the desired configuration, mark `OUT_OF_SYNC`, and store `last_error` (`502` on communication failure, or `applied=False` on device rejection).

---

## 7. Health Monitoring & Automatic Re-Synchronization

`HealthMonitorService` (`controller/app/monitoring/health_monitor.py`) starts automatically in the FastAPI lifespan (`create_app()`) and runs until shutdown:

- Every `HEALTH_CHECK_INTERVAL_SECONDS` (default `60s`), polls all registered devices concurrently via `GrpcDeviceClient.echo` with `GRPC_TIMEOUT_SECONDS` (`5s` default).
- Tracks consecutive failures per device in memory; once `consecutive_failures >= HEALTH_CHECK_FAILURE_THRESHOLD` (default `2`), transitions `health_status` to `OFFLINE` and appends a row to `device_status_history` (`previous_status`, `status`, `changed_at`, `reason`).
- When a device responds with `Echo(success=True)`, resets its failure counter, records any `UNKNOWN -> ONLINE` or `OFFLINE -> ONLINE` transition in `device_status_history`, and invokes `ConfigurationService.resynchronize_device()`.
- `resynchronize_device()` inspects the latest desired config vs. device state; if reconciliation is needed, marks `PENDING`, pushes the latest desired configuration via `ApplyConfiguration`, and validates the returned `applied_version` before marking `IN_SYNC` (or back to `OUT_OF_SYNC` on failure).

---

## 8. REST API Endpoints

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/healthz` | Controller liveness check (`{"status": "ok"}`) |
| `GET` | `/api/devices` | List all registered devices with current health and sync status |
| `POST` | `/api/devices` | Onboard/register a device via gRPC (`management_ip`) |
| `GET` | `/api/devices/{id}` | Device details, desired configuration, and sync state |
| `PUT` | `/api/devices/{id}` | Update allowed non-identity metadata (identity/IP remain immutable) |
| `DELETE` | `/api/devices/{id}` | Remove device registration and cascade controller records |
| `GET` | `/api/devices/{id}/config` | Read controller desired configuration and live device applied configuration (if reachable) |
| `PUT` | `/api/devices/{id}/config` | Update desired config and push over gRPC |
| `GET` | `/api/devices/{id}/history` | Retrieve device online/offline transition history (`previous_status`, `new_status`, `timestamp`, `reason`), newest first |
| `GET` | `/api/summary` | Aggregate device health (`total`, `online`, `offline`, `unknown`) and sync (`in_sync`, `pending`, `out_of_sync`) counts |

Interactive OpenAPI / Swagger UI is served at `/docs` and schema JSON at `/openapi.json`.

---

## 9. Environment Variables & Frontend Integration

| Variable | Default | Description |
| :--- | :--- | :--- |
| `CONTROLLER_DATABASE_PATH` | `data/controller.db` (`/data/controller.db` in Docker) | Persistent SQLite database path. |
| `GRPC_TIMEOUT_SECONDS` | `5` | Timeout/deadline in seconds for gRPC RPCs. |
| `CONTROLLER_LOG_LEVEL` | `INFO` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `CONTROLLER_HOST` | `0.0.0.0` | Bind host for Uvicorn. |
| `CONTROLLER_PORT` | `8000` | Listen port for FastAPI/Uvicorn. |
| `DEVICE_GRPC_PORT` | `50051` | Default gRPC port used when connecting to `<management_ip>:<port>`. |
| `HEALTH_CHECK_INTERVAL_SECONDS` | `60` | Periodic gRPC `Echo` monitoring interval in seconds. |
| `HEALTH_CHECK_FAILURE_THRESHOLD` | `2` | Consecutive `Echo` failures required to mark a device `OFFLINE`. |
| `CORS_ORIGINS` | *(empty)* | Comma-separated list of allowed CORS origins for local frontend development (`*` is rejected). |

- **Docker Compose & Frontend Proxy:** `docker-compose.yml` runs `controller` as `wlan-controller` (`172.20.0.2:8000`) on `wlan_mgmt_net` with volume `controller_data:/data`. The containerized frontend (`wlan-frontend`, `5173:80`) uses Nginx ([`frontend/nginx.conf`](../frontend/nginx.conf)) to proxy same-origin `/api/` and `/healthz` requests to `http://controller:8000`.
- **Local Development:** When running Vite locally (`npm run dev`), `CORS_ORIGINS=http://localhost:5173` (or `vite.config.js` proxy) allows the frontend to reach `http://localhost:8000`.

---

## 10. Running Locally, Testing & Docker Build

```bash
# Generate Python gRPC stubs for local execution (Docker builds do this automatically)
TMP_INC="$(mktemp -d)" && mkdir -p "${TMP_INC}/shared/proto" \
  && cp proto/device.proto "${TMP_INC}/shared/proto/device.proto" \
  && .venv/bin/python -m grpc_tools.protoc -I"${TMP_INC}" --python_out=. --grpc_python_out=. "${TMP_INC}/shared/proto/device.proto" \
  && rm -rf "${TMP_INC}"

# Run controller locally
CONTROLLER_DATABASE_PATH=./data/controller.db \
PYTHONPATH=. \
.venv/bin/uvicorn controller.app.main:app --host 0.0.0.0 --port 8000

# Run controller tests (including proto contract tests) or full suite with `.venv/bin/pytest -v`
.venv/bin/pytest -v controller/tests

# Build controller image from repository root context (generates protobuf stubs inline)
docker build -f controller/Dockerfile -t wlan-controller:latest .
```
