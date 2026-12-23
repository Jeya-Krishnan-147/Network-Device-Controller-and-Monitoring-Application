# 03. Controller Backend

## 1. Backend Directory Structure

The controller lives under [`controller/app/`](../controller/app) as a layered Python 3.13 FastAPI application:

```text
controller/
├── Dockerfile
├── requirements.txt
├── app/
│   ├── main.py                              # App factory, lifespan, CORS, /healthz, exception handlers
│   ├── api/
│   │   ├── dependencies.py                  # FastAPI Depends() getters & DTO mapping helpers
│   │   └── routes/
│   │       ├── devices.py                   # /api/devices onboarding, CRUD & history endpoints
│   │       ├── configurations.py            # /api/devices/{id}/config read & update endpoints
│   │       └── summary.py                   # /api/summary dashboard aggregates
│   ├── core/
│   │   ├── config.py                        # ControllerConfig.from_env() validation
│   │   ├── database.py                      # ControllerDatabase (SQLite init, migration, transactions)
│   │   ├── exceptions.py                    # Domain/gRPC/DB exception hierarchy
│   │   └── logging.py                       # Structured stdout logger ("controller")
│   ├── grpc/
│   │   └── device_client.py                 # GrpcDeviceClient (GetDeviceInfo, GetConfiguration, ApplyConfiguration, Echo)
│   ├── models/
│   │   └── controller.py                    # Frozen dataclasses & HEALTH_STATUS_* / SYNC_STATUS_* constants
│   ├── monitoring/
│   │   └── health_monitor.py                # HealthMonitorService async Echo polling & auto re-sync
│   ├── repositories/
│   │   ├── device_repository.py             # Device, status history & summary SQL queries
│   │   └── configuration_repository.py      # Desired config & sync state SQL queries
│   ├── schemas/
│   │   ├── device.py                        # Pydantic v2 models for devices, history & summary
│   │   └── configuration.py                 # Pydantic v2 models & validators for config updates
│   └── services/
│       ├── device_service.py                # Onboarding verification, CRUD & history retrieval
│       └── configuration_service.py         # Config merge, versioning, gRPC push & resynchronization
└── tests/                                   # 51 unit, integration, lifecycle & proto contract tests
```

---

## 2. Request & Execution Flow

Every HTTP request follows a consistent layered pipeline:

```text
Frontend / Client
  │  HTTP + JSON
  ▼
FastAPI Router (api/routes/*.py) + Pydantic Schema Validation (schemas/*.py)
  │  Depends(get_device_service / get_configuration_service)
  ▼
Service Layer (services/device_service.py or configuration_service.py)
  ├──▶ Repository Layer (repositories/*.py) ──▶ ControllerDatabase (SQLite)
  └──▶ gRPC Client (grpc/device_client.py) ──▶ Simulated AP Container (:50051)
  │
  ▼
DTO Mapper (api/dependencies.py) ──▶ Pydantic Response Schema ──▶ JSONResponse
```

---

## 3. Application Entry Point, Lifecycle & Background Tasks

[`controller/app/main.py`](../controller/app/main.py) builds the FastAPI app via `create_app(config: ControllerConfig | None = None)` (instantiating `app = create_app()` at module import time for Uvicorn):

1. **Configuration & Logging:** Calls `ControllerConfig.from_env()` ([`core/config.py`](../controller/app/core/config.py)) and `configure_logging(resolved_config.log_level)` (`"%(asctime)s | %(levelname)s | %(name)s | %(message)s"` to `sys.stdout`).
2. **CORS Middleware:** Configures `CORSMiddleware` with `allow_origins=list(startup_config.cors_origins)`, `allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"]`, `allow_headers=["Content-Type", "Authorization", "Accept"]`, and `allow_credentials=False`. Wildcard `'*'` in `CORS_ORIGINS` is rejected at startup (`ControllerConfigError`).
3. **Exception Handlers (`_register_exception_handlers`):** Translates domain exceptions into consistent JSON error payloads:
   - `InvalidInputError` → HTTP `422` (`{"detail": "..."}`)
   - `DeviceNotFoundError` → HTTP `404`
   - `DuplicateDeviceError` → HTTP `409`
   - `DeviceIdentityMismatchError` → HTTP `502`
   - `DeviceCommunicationError` → HTTP `502` (`{"detail": "..."}` plus optional `sync_status` and `config_version`)
   - `DatabaseError` → HTTP `500`
4. **Lifespan (`lifespan` async context manager):**
   - On startup: initializes `ControllerDatabase`, creates `DeviceRepository`, `ConfigurationRepository`, `GrpcDeviceClient`, `ConfigurationService`, `DeviceService`, and `HealthMonitorService`, stores them on `application.state`, and calls `await health_monitor.start()`.
   - On shutdown: awaits `await health_monitor.stop()` (graceful task cancellation) and closes SQLite via `database.close()`.
5. **Health Probe:** Exposes `GET /healthz` returning `{"status": "ok"}`.

---

## 4. Database Initialization & Transactions

[`controller/app/core/database.py`](../controller/app/core/database.py) wraps Python `sqlite3` with a reentrant lock (`threading.RLock()`):

- Creates parent directories automatically (`self._db_path.parent.mkdir(parents=True, exist_ok=True)`).
- Rejects `:memory:` paths in `ControllerConfig.from_env()` for normal execution.
- Opens connection with `timeout=30.0`, `isolation_level=None` (manual `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK`), `check_same_thread=False`, and `sqlite3.Row`.
- Sets `PRAGMA foreign_keys = ON;`, `PRAGMA busy_timeout = 5000;`, and `PRAGMA synchronous = FULL;`.
- `initialize()` creates all four tables (`devices`, `device_configurations`, `device_sync_state`, `device_status_history`), backfills the `previous_status` column on legacy DBs via `PRAGMA table_info`, and creates indexes `idx_device_status_history_device_id` and `idx_device_sync_state_status`.

---

## 5. Services & Core Workflows

### A. Device Onboarding, Retrieval & Lifecycle (`DeviceService`)
Implemented in [`controller/app/services/device_service.py`](../controller/app/services/device_service.py):

- **`register_device(management_ip)`:**
  1. Checks `get_by_management_ip(management_ip)` → raises `DuplicateDeviceError` (`409`) if present.
  2. Calls `GrpcDeviceClient.get_device_info(management_ip)` (`502` if unreachable or timed out).
  3. Validates non-empty `device_id` and exact IP match (`remote_info.management_ip == management_ip`, otherwise `DeviceIdentityMismatchError` → `502`).
  4. Checks `get_by_device_id(remote_info.device_id)` → raises `DuplicateDeviceError` (`409`) if present.
  5. Calls `GrpcDeviceClient.get_configuration(management_ip)` (never invokes `ApplyConfiguration` during registration) and checks whether `applied_version` is an integer `>= 0` equal to `remote_config.config_version`.
  6. Atomically persists `devices`, initial `device_configurations` mirroring the device's current config/version, `device_sync_state` (`IN_SYNC` when verified, `OUT_OF_SYNC` with diagnostic `last_error` if inconsistent), and initial `UNKNOWN` entry in `device_status_history`.
- **`list_devices()`, `get_device(record_id)`, `get_summary()`:** Query `DeviceRepository` projections.
- **`update_device_metadata(record_id)`:** Updates `devices.updated_at` via `touch_device_updated_at()` without altering `device_id` or `management_ip`.
- **`delete_device(record_id)`:** Deletes the device row; SQLite `ON DELETE CASCADE` removes its `device_configurations`, `device_sync_state`, and `device_status_history` rows.
- **`get_device_history(record_id)`:** Fetches transition history ordered newest-first (`ORDER BY id DESC`).

### B. Configuration Management & Synchronization (`ConfigurationService`)
Implemented in [`controller/app/services/configuration_service.py`](../controller/app/services/configuration_service.py):

- **`get_desired_configuration(device_record_id)`:** Returns controller stored desired configuration plus attempts a live `GetConfiguration` gRPC read from the device (`device_reachable=True/False`). If the device is unreachable, returns controller state gracefully with `device_configuration=None`.
- **`update_desired_configuration(device_record_id, updates)`:** Uses per-device `_get_state_lock` and `_get_sync_lock` to merge partial updates, increment `config_version` only when field values actually change (or `config_version == 0`), mark `PENDING`, short-circuit to `OUT_OF_SYNC` if the device is already known `OFFLINE`, or push via `_push_desired_configuration()` and validate `success` + `applied_version`.
- **`resynchronize_device(device_record_id)`:** Non-blocking lock acquisition (`sync_lock.acquire(blocking=False)`) invoked by `HealthMonitorService` to check parity via `GetConfiguration` and push the latest desired config when `OUT_OF_SYNC` or `PENDING` (or drifted).

### C. Health Monitoring (`HealthMonitorService`)
Implemented in [`controller/app/monitoring/health_monitor.py`](../controller/app/monitoring/health_monitor.py):

- Runs an infinite `asyncio` loop sleeping `interval_seconds` (`60s` default) or waking immediately on `_stop_event`.
- Polls all registered devices concurrently inside `asyncio.gather(..., return_exceptions=True)` while guarding each cycle with `self._cycle_lock`.
- Calls `asyncio.to_thread(self._grpc_client.echo, target.management_ip)` and tracks consecutive failures per device ID in `self._failure_counts`.

---

## 6. Environment Configuration Reference

| Variable | Default | Validation / Purpose |
|---|---|---|
| `CONTROLLER_HOST` | `0.0.0.0` | Uvicorn bind host |
| `CONTROLLER_PORT` | `8000` | Integer `1`–`65535` |
| `CONTROLLER_DATABASE_PATH` | `data/controller.db` | Non-empty file path; `:memory:` rejected (`/data/controller.db` in Docker) |
| `CONTROLLER_LOG_LEVEL` | `INFO` | Python log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `GRPC_TIMEOUT_SECONDS` | `5.0` | Positive float deadline applied to every gRPC call |
| `DEVICE_GRPC_PORT` | `50051` | Integer `1`–`65535`; target port for `<management_ip>:<port>` |
| `HEALTH_CHECK_INTERVAL_SECONDS` | `60.0` | Positive float interval between Echo monitoring cycles |
| `HEALTH_CHECK_FAILURE_THRESHOLD` | `2` | Integer `1`–`100`; consecutive Echo failures before `OFFLINE` |
| `CORS_ORIGINS` | *(empty)* | Comma-separated origins for FastAPI `CORSMiddleware` (`*` forbidden) |
