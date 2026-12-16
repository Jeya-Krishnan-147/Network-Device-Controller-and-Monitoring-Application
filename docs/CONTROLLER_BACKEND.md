# Controller Backend Documentation (`controller/`)

## 1. Controller Architecture

The central controller is a FastAPI + SQLite + gRPC backend organized into cleanly separated layers inside `controller/app/`:

```text
controller/app/
├── api/
│   ├── dependencies.py          # Dependency providers & domain->schema mappers
│   └── routes/
│       ├── devices.py           # /api/devices CRUD & onboarding routes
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
├── repositories/
│   ├── device_repository.py         # Device, status history & summary queries
│   └── configuration_repository.py  # Desired configuration & sync state persistence
├── schemas/
│   ├── device.py                # Pydantic request/response schemas for devices & summary
│   └── configuration.py         # Pydantic validation for configuration updates (MAC, VLAN, strings)
├── services/
│   ├── device_service.py        # Onboarding workflow & device lifecycle logic
│   └── configuration_service.py # Desired config merge, versioning & gRPC push workflow
└── main.py                      # FastAPI app factory, lifespan, exception handlers & /healthz
```

---

## 2. Layer Responsibilities

- **`api/routes/`**: HTTP routing, request parsing, and response serialization. Routes contain no direct SQL or gRPC calls.
- **`schemas/`**: Pydantic v2 validation (`IPv4Address`, MAC address regex, VLAN `1`–`4094`, non-empty strings, immutable identity protection).
- **`services/`**: Orchestrates onboarding checks, configuration merging/version progression, and gRPC synchronization state transitions.
- **`repositories/`**: Parameterized SQLite queries and atomic database transactions.
- **`grpc/`**: Manages short-lived `grpc.insecure_channel` connections to `<management_ip>:<port>` with deadlines (`GRPC_TIMEOUT_SECONDS`) and translates `grpc.RpcError` into `DeviceCommunicationError`.
- **`core/`**: Environment settings, database lifecycle, exception hierarchy, and logging.

---

## 3. Database Schema

Tables are created automatically during controller startup (`ControllerDatabase.initialize()`) without modifying or deleting existing records:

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
| `sync_status` | `TEXT` | `NOT NULL` (`PENDING` initially) |
| `last_sync_attempt` | `TEXT` | `NULL` |
| `last_successful_sync` | `TEXT` | `NULL` |
| `last_error` | `TEXT` | `NULL` |

### `device_status_history`
| Column | Type | Constraints / Initial Value |
| :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `device_record_id` | `INTEGER` | `NOT NULL`, FK -> `devices(id) ON DELETE CASCADE` |
| `status` | `TEXT` | `NOT NULL` (`UNKNOWN` on registration) |
| `changed_at` | `TEXT` | `NOT NULL` |
| `reason` | `TEXT` | `NULL` |

---

## 4. Device Onboarding Workflow (`POST /api/devices`)

1. Validate `management_ip` as a valid IPv4 address (`422` if invalid).
2. Check if `management_ip` is already registered (`409` if duplicate).
3. Connect to `<management_ip>:<DEVICE_GRPC_PORT>` and invoke `GetDeviceInfo` (`502` if unreachable or timed out).
4. Verify the returned `management_ip` matches the requested IP (`502` on mismatch).
5. Verify the returned `device_id` is not already registered (`409` if duplicate).
6. Call `GetConfiguration` to inspect the device's actual configuration (without calling `ApplyConfiguration`).
7. Atomically insert `devices`, initial `NULL`/`config_version=0` `device_configurations`, `PENDING` `device_sync_state`, and `UNKNOWN` `device_status_history`. If any step fails, no partial database records are created.

---

## 5. gRPC Communication

`GrpcDeviceClient` (`controller/app/grpc/device_client.py`) reuses `shared/proto/device_pb2.py` and `shared/proto/device_pb2_grpc.py` to call:

- `GetDeviceInfo` (used during onboarding)
- `GetConfiguration` (used during onboarding inspection)
- `ApplyConfiguration` (used when pushing desired configuration)
- `Echo` (client method implemented and ready for Phase 5 monitoring)

Every call opens a channel to `<management_ip>:<port>`, enforces `GRPC_TIMEOUT_SECONDS` as its RPC deadline, closes the channel on exit, and maps `grpc.RpcError` to `DeviceCommunicationError`.

---

## 6. Configuration Update Workflow (`PUT /api/devices/{id}/config`)

1. Load the device and its existing desired configuration (`404` if missing).
2. Merge supplied fields with existing desired values (omitted fields stay unchanged; unconfigured fields remain `NULL`).
3. If this is a new change (or the device is currently `IN_SYNC`), increment `config_version` by `1` and persist the desired configuration with `sync_status = PENDING` and `last_sync_attempt`.
4. If this is a retry of the exact same failed/pending desired configuration (`config_version > 0` and `sync_status != IN_SYNC`), retain the same `config_version` and record `last_sync_attempt`.
5. Send the complete desired configuration (leaving `NULL` fields unset in Protobuf) over gRPC `ApplyConfiguration`.
6. If the device returns `success=True` with matching `applied_version`: mark `IN_SYNC`, update `last_successful_sync`, and clear `last_error`.
7. If delivery fails or the device rejects the configuration: retain the desired configuration in SQLite, mark `OUT_OF_SYNC`, and store `last_error` (returning `502` for unreachable/timed-out devices, or `applied=False` when the device responded with rejection).

---

## 7. Desired vs Applied Configuration

- **Controller (`device_configurations`):** Stores the operator's **desired** configuration state. Never overwritten by device responses or failed deliveries.
- **Device (`applied_configuration`):** Stores what the device has **actually applied** in its own SQLite database.

---

## 8. Synchronization Status Meanings

- **`PENDING`:** Initial state upon registration, or an update attempt is currently in progress.
- **`IN_SYNC`:** Device acknowledged `ApplyConfiguration` with `success=True` and `applied_version == desired_config_version`.
- **`OUT_OF_SYNC`:** Delivery failed (unreachable/timeout) or the device did not acknowledge the expected version; desired configuration is retained for retry.

---

## 9. REST API Endpoints

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/healthz` | Controller health check |
| `GET` | `/api/devices` | List all registered devices |
| `POST` | `/api/devices` | Onboard/register a device via gRPC |
| `GET` | `/api/devices/{id}` | Device details and desired configuration |
| `PUT` | `/api/devices/{id}` | Update allowed non-identity metadata |
| `DELETE` | `/api/devices/{id}` | Remove device and cascade controller records |
| `GET` | `/api/devices/{id}/config` | Read controller desired configuration and live device applied configuration |
| `PUT` | `/api/devices/{id}/config` | Update desired config and push over gRPC |
| `GET` | `/api/devices/{id}/history` | Retrieve device health status transition history |
| `GET` | `/api/summary` | Aggregate device health and sync summary |

Interactive OpenAPI / Swagger UI is served at `/docs` and schema JSON at `/openapi.json`.

---

## 10. Environment Variables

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
| `CORS_ORIGINS` | *(empty)* | Comma-separated list of allowed CORS origins for frontend requests. |

---

## 11. Running Locally

```bash
./scripts/generate_proto.sh

CONTROLLER_DATABASE_PATH=./data/controller.db \
GRPC_TIMEOUT_SECONDS=5 \
DEVICE_GRPC_PORT=50051 \
PYTHONPATH=. \
.venv/bin/uvicorn controller.app.main:app --host 0.0.0.0 --port 8000
```

---

## 12. Running Tests

```bash
.venv/bin/pytest -v
```

Or run only controller tests:

```bash
.venv/bin/pytest -v controller/tests
```

---

## 13. Building the Controller Docker Image

Build from the repository root context so `proto/`, `shared/`, and `scripts/` are available:

```bash
docker build -f controller/Dockerfile -t wlan-controller:latest .
```

---

## 14. Deferred to Phase 5

- Periodic 60-second gRPC `Echo` health-monitoring background loop (5s timeout, 2 consecutive failures -> `OFFLINE`, status history transitions).
- Multi-container Docker Compose environment (controller + frontend + 5 devices with static IPs and volumes).
- React frontend dashboard integration.
