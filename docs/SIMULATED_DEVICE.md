# Simulated Network Device Service (`device/`)

## 1. Device Architecture

The `device/` application implements a standalone, containerized simulated access point following a modular layered design:

```text
device/app/
├── core/
│   ├── config.py        # Environment loading & validation (DEVICE_ID, IPv4 MANAGEMENT_IP, ports, DB path)
│   ├── exceptions.py    # Domain & persistence exceptions
│   └── logging.py       # Device-scoped structured stdout logging
├── models/
│   └── device.py        # Internal dataclasses (DeviceIdentity, AppliedConfiguration, ApplyConfigResult)
├── repositories/
│   └── sqlite_repository.py  # Thread-safe SQLite schema init, identity enforcement & transactional config updates
├── services/
│   └── device_service.py     # Business logic: identity checks, config validation, version checks, Echo
├── grpc_server/
│   ├── servicer.py      # DeviceServiceGrpcServicer translating Protobuf <-> domain & exceptions -> gRPC codes
│   └── server.py        # gRPC server binding (0.0.0.0), ThreadPoolExecutor, graceful shutdown
└── main.py              # Process entrypoint, signal handling (SIGINT/SIGTERM), lifecycle cleanup
```

All controller-to-device communication enters through the shared `wlan.device.v1.DeviceService` gRPC contract generated from [`proto/device.proto`](../proto/device.proto) into `shared/proto/`.

---

## 2. Environment Variables

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `DEVICE_ID` | Yes | — | Unique identifier for the simulated device (e.g. `AP-01`). Startup fails if missing or blank. |
| `MANAGEMENT_IP` | Yes | — | Static IPv4 management address for the device (e.g. `172.20.0.11`). Validated strictly as IPv4 at startup and immutable via RPCs. |
| `GRPC_PORT` | No | `50051` | TCP port the gRPC server binds on (`0.0.0.0:<GRPC_PORT>`). Valid range: `1`–`65535`. |
| `DEVICE_DATABASE_PATH` | No | `data/device.db` (`/data/device.db` in Docker) | Persistent SQLite file path. `:memory:` is rejected for normal execution. |
| `LOG_LEVEL` | No | `INFO` | Python logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `GRPC_MAX_WORKERS` | No | `10` | Thread pool worker count for concurrent gRPC requests (`1`–`256`). |

---

## 3. SQLite Schema & Initial State

During startup, `SQLiteDeviceRepository.initialize()` creates the database directory and tables (if missing) without clearing existing persisted data:

### `device_identity`
| Column | Type | Constraints |
| :--- | :--- | :--- |
| `device_id` | `TEXT` | `PRIMARY KEY` |
| `management_ip` | `TEXT` | `NOT NULL` |
| `created_at` | `TEXT` | `NOT NULL` (UTC ISO-8601) |

A `BEFORE INSERT` trigger (`enforce_single_device_identity`) ensures at most one identity row exists per database. On restart, if the persisted `device_id` or `management_ip` conflicts with runtime environment variables, startup aborts with `DeviceIdentityMismatchError`.

### `applied_configuration`
| Column | Type | Initial State |
| :--- | :--- | :--- |
| `id` | `INTEGER` | `1` (`PRIMARY KEY CHECK (id = 1)`) |
| `device_name` | `TEXT` | `NULL` |
| `mac_address` | `TEXT` | `NULL` |
| `ssid` | `TEXT` | `NULL` |
| `vlan_id` | `INTEGER` | `NULL` |
| `location` | `TEXT` | `NULL` |
| `device_type` | `TEXT` | `NULL` |
| `config_version` | `INTEGER` | `0` (`NOT NULL DEFAULT 0`) |
| `last_config_update` | `TEXT` | `NULL` |

---

## 4. Implemented gRPC Methods (`DeviceService`)

1. **`GetDeviceInfo(DeviceInfoRequest) -> DeviceInfoResponse`**
   - Reads the validated identity from `device_identity` and returns `device_id` and `management_ip`.
2. **`ApplyConfiguration(ApplyConfigurationRequest) -> ApplyConfigurationResponse`**
   - Validates presence of `configuration`, positive `config_version` (`> 0`), non-empty optional string fields when present, and IEEE 802.1Q `vlan_id` range (`1`–`4094`) when present.
   - Extracts optional fields via Protobuf `HasField()`, storing omitted fields as SQL `NULL`.
   - Executes inside an atomic `BEGIN IMMEDIATE` ... `COMMIT` SQLite transaction and returns `success=True` with `applied_version` only after commit succeeds.
   - Never modifies `device_id` or `management_ip`.
3. **`GetConfiguration(GetConfigurationRequest) -> GetConfigurationResponse`**
   - Reads row `id = 1` directly from `applied_configuration` and populates only non-`NULL` Protobuf fields so unset values remain distinct from `""` or `0`.
4. **`Echo(EchoRequest) -> EchoResponse`**
   - Validates non-empty `request_id` and immediately returns `(request_id, device_id, success=True, timestamp=<UTC ISO-8601>)` without touching SQLite.

---

## 5. Configuration Persistence & Version Handling

- **Initial Version:** `0` with all configurable fields set to SQL `NULL`.
- **Newer Version (`incoming > current`):** Validated, persisted with a UTC `last_config_update` timestamp, committed atomically, and acknowledged with `success=True, applied_version=incoming`.
- **Older Version (`incoming < current`):** Rejected cleanly with `success=False` and `applied_version=current`; database remains untouched.
- **Repeated Same Version (`incoming == current`):**
  - If all configuration fields match the currently applied configuration, treated as an idempotent no-op (`success=True, applied_version=current`) without modifying `last_config_update` or creating duplicate rows.
  - If fields differ for the same version number, rejected safely (`success=False, applied_version=current`) without overwriting stored configuration.
- **Invalid Payloads & DB Errors:** Mapped to gRPC `INVALID_ARGUMENT` / `INTERNAL`; SQLite transactions are rolled back so existing persisted state is never corrupted.

---

## 6. Running One Device Locally

Ensure Python gRPC stubs have been generated (Docker builds handle this automatically):

```bash
TMP_INC="$(mktemp -d)" && mkdir -p "${TMP_INC}/shared/proto" \
  && cp proto/device.proto "${TMP_INC}/shared/proto/device.proto" \
  && .venv/bin/python -m grpc_tools.protoc -I"${TMP_INC}" --python_out=. --grpc_python_out=. "${TMP_INC}/shared/proto/device.proto" \
  && rm -rf "${TMP_INC}"
```

Start a single simulated device locally using the project virtual environment:

```bash
DEVICE_ID=AP-01 \
MANAGEMENT_IP=172.20.0.11 \
GRPC_PORT=50051 \
DEVICE_DATABASE_PATH=./data/device_01.db \
PYTHONPATH=. \
.venv/bin/python -m device.app.main
```

Stop cleanly with `Ctrl+C` (`SIGINT`) or `SIGTERM` to trigger graceful gRPC shutdown and SQLite connection closure.

---

## 7. Running Tests

Run all device unit tests, gRPC integration tests, and Protocol Buffer contract tests from the repository root:

```bash
.venv/bin/pytest -v
```

Or run only device tests:

```bash
.venv/bin/pytest -v device/tests
```

---

## 8. Building & Running the Device Docker Image

Build the reusable device image from the repository root (so `proto/` and `shared/` are included in the build context; Protobuf stubs are generated inline during the build):

```bash
docker build -f device/Dockerfile -t wlan-device:latest .
```

In [`docker-compose.yml`](../docker-compose.yml), services `ap-01` through `ap-05` (`wlan-ap-01`–`wlan-ap-05`) all run from `wlan-device:latest`, each configured with:
- its own `DEVICE_ID` (`AP-01`–`AP-05`),
- its own static `MANAGEMENT_IP` (`172.20.0.11`–`172.20.0.15`) on `wlan_mgmt_net`, and
- its own dedicated persistent Docker volume (`device1_data`–`device5_data`) mounted at `/data` (`DEVICE_DATABASE_PATH=/data/device.db`).
