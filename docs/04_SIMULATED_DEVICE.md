# 04. Simulated Network Device

## 1. Device Architecture

Each simulated access point (`AP-01` through `AP-05`) runs the standalone Python application under [`device/app/`](../device/app) inside its own Docker container (`wlan-ap-01`–`wlan-ap-05`). Unlike the controller, the device application runs **only a gRPC server**—it does not run FastAPI or Uvicorn.

```text
device/
├── Dockerfile                        # Builds wlan-device:latest with inline protoc step
├── requirements.txt                  # grpcio, grpcio-tools, protobuf, pytest
├── app/
│   ├── main.py                       # Runtime init, SIGINT/SIGTERM handling, graceful shutdown
│   ├── core/
│   │   ├── config.py                 # DeviceConfig.from_env() strict validation
│   │   ├── exceptions.py             # DeviceError hierarchy
│   │   └── logging.py                # Device-scoped logger prefixing "[<DEVICE_ID>]"
│   ├── models/
│   │   └── device.py                 # DeviceIdentity, AppliedConfiguration, ApplyConfigResult
│   ├── repositories/
│   │   └── sqlite_repository.py      # SQLiteDeviceRepository (identity trigger + atomic config updates)
│   ├── services/
│   │   └── device_service.py         # DeviceService (identity verification, validation, Echo)
│   └── grpc_server/
│       ├── server.py                 # DeviceGrpcServer (ThreadPoolExecutor + insecure port bind)
│       └── servicer.py               # DeviceServiceGrpcServicer (Proto <-> domain mapping)
└── tests/                            # 17 unit & live gRPC integration tests
```

---

## 2. Entry Point, Startup & Shutdown Lifecycle

Implemented in [`device/app/main.py`](../device/app/main.py):

1. **`create_runtime()`:**
   - Loads and validates `DeviceConfig` via `DeviceConfig.from_env()`.
   - Configures stdout logging tagged with `[<DEVICE_ID>]` (`%(asctime)s | %(levelname)s | [<DEVICE_ID>] %(name)s | %(message)s`).
   - Initializes `SQLiteDeviceRepository` with `DeviceIdentity(device_id, management_ip)`.
   - Instantiates `DeviceService` and `DeviceGrpcServer` bound to `0.0.0.0:<GRPC_PORT>` with `max_workers=GRPC_MAX_WORKERS`.
2. **`main()`:**
   - Calls `create_runtime()`. If `DeviceError` occurs (e.g., missing `DEVICE_ID` or DB identity conflict), writes to `stderr` and exits with status `1`.
   - Registers `SIGINT` and `SIGTERM` signal handlers setting `threading.Event` (`stop_event`).
   - Starts the gRPC server (`server.start()`) and waits in a 1-second loop until `stop_event` is set.
   - In `finally`, gracefully stops the gRPC server (`server.stop(grace=5.0)`, allowing in-flight RPCs up to 5 seconds to complete) and closes SQLite (`repository.close()`).

---

## 3. Configuration & Environment Variables

Implemented in [`device/app/core/config.py`](../device/app/core/config.py):

| Variable | Required | Default | Validation / Purpose |
|---|---|---|---|
| `DEVICE_ID` | Yes | — | Unique device identifier (e.g., `AP-01`). Startup aborts with `DeviceConfigError` if missing or blank. |
| `MANAGEMENT_IP` | Yes | — | Static IPv4 address (e.g., `172.20.0.11`). Validated with `ipaddress.IPv4Address`; immutable across RPCs. |
| `GRPC_PORT` | No | `50051` | Integer `1`–`65535`; server binds `0.0.0.0:<GRPC_PORT>`. |
| `DEVICE_DATABASE_PATH` | No | `data/device.db` | Non-empty file path (`/data/device.db` inside Docker). `:memory:` and `file::memory:` are rejected. |
| `LOG_LEVEL` | No | `INFO` | Standard Python logging level. |
| `GRPC_MAX_WORKERS` | No | `10` | Integer `1`–`256` for `ThreadPoolExecutor` worker pool. |

---

## 4. Device Identity & SQLite Persistence

Implemented in [`device/app/repositories/sqlite_repository.py`](../device/app/repositories/sqlite_repository.py):

- Each container mounts its own dedicated persistent Docker volume at `/data` (`device1_data` through `device5_data`), so `/data/device.db` inside `wlan-ap-01` is completely isolated from `wlan-ap-02`–`wlan-ap-05`.
- Connections configure `timeout=30.0`, `isolation_level=None`, `check_same_thread=False`, `PRAGMA busy_timeout = 5000`, `PRAGMA synchronous = FULL`, and thread synchronization via `threading.RLock`.
- **`device_identity` table:** Stores a single row (`device_id TEXT PRIMARY KEY, management_ip TEXT NOT NULL, created_at TEXT NOT NULL`), protected by a SQLite `BEFORE INSERT` trigger (`enforce_single_device_identity`). On container restart, if stored `device_id` or `management_ip` differs from environment variables, startup aborts with `DeviceIdentityMismatchError`.
- **`applied_configuration` table:** Stores a single row (`id INTEGER PRIMARY KEY CHECK (id = 1)`), initialized on first boot with all configurable fields (`device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, `device_type`) as SQL `NULL`, `config_version = 0`, and `last_config_update = NULL`.

---

## 5. Implemented gRPC Methods & Actual Behaviour

Handled by `DeviceServiceGrpcServicer` ([`device/app/grpc_server/servicer.py`](../device/app/grpc_server/servicer.py)) delegating to `DeviceService` ([`device/app/services/device_service.py`](../device/app/services/device_service.py)):

1. **`GetDeviceInfo(DeviceInfoRequest) -> DeviceInfoResponse`**
   - Fetches identity from `device_identity` and verifies it matches runtime `DeviceConfig`.
   - Returns `device_id` and `management_ip`.
   - Maps identity mismatch to `NOT_FOUND` and DB errors to `INTERNAL`.
2. **`ApplyConfiguration(ApplyConfigurationRequest) -> ApplyConfigurationResponse`**
   - Requires `request.HasField("configuration")` and `pb_cfg.HasField("config_version")` (`INVALID_ARGUMENT` otherwise).
   - Validates `config_version > 0`, non-empty strings for populated string fields (`device_name`, `mac_address`, `ssid`, `location`, `device_type`), and integer `1 <= vlan_id <= 4094` when present. Unset optional Protobuf fields become Python `None` / SQL `NULL`.
   - Enforces version progression atomically inside `BEGIN IMMEDIATE`:
     - **`incoming < current`:** Rolls back and returns `ApplyConfigResult(success=False, applied_version=current)` — database untouched.
     - **`incoming == current` and identical settings:** Rolls back and returns `success=True, applied_version=current` (idempotent no-op, `last_config_update` unchanged).
     - **`incoming == current` with different settings:** Rolls back and returns `success=False, applied_version=current` (prevents silent overwrite of an already-applied version).
     - **`incoming > current`:** Updates `applied_configuration WHERE id = 1` with UTC `last_config_update`, commits, and returns `success=True, applied_version=incoming`.
3. **`GetConfiguration(GetConfigurationRequest) -> GetConfigurationResponse`**
   - Reads `applied_configuration WHERE id = 1`, populates only non-`None` fields onto Protobuf `DeviceConfiguration`, sets `config_version` and `applied_version = config.config_version`.
4. **`Echo(EchoRequest) -> EchoResponse`**
   - Validates non-empty `request_id` (`INVALID_ARGUMENT` if blank) and immediately returns `(request_id, device_id, success=True, timestamp=<UTC ISO-8601>)` without querying SQLite.

---

## 6. Container Identity Matrix

| Compose Service | Container Name | `DEVICE_ID` | Static `MANAGEMENT_IP` | Internal Port | Volume |
|---|---|---|---|---:|---|
| `ap-01` | `wlan-ap-01` | `AP-01` | `172.20.0.11` | `50051` | `device1_data:/data` |
| `ap-02` | `wlan-ap-02` | `AP-02` | `172.20.0.12` | `50051` | `device2_data:/data` |
| `ap-03` | `wlan-ap-03` | `AP-03` | `172.20.0.13` | `50051` | `device3_data:/data` |
| `ap-04` | `wlan-ap-04` | `AP-04` | `172.20.0.14` | `50051` | `device4_data:/data` |
| `ap-05` | `wlan-ap-05` | `AP-05` | `172.20.0.15` | `50051` | `device5_data:/data` |
