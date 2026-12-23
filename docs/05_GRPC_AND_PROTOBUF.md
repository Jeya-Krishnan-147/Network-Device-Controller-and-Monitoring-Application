# 05. gRPC and Protocol Buffer Communication

## 1. Why gRPC and Protocol Buffers Are Used

While the React frontend communicates with the FastAPI controller over REST/JSON, controller-to-device communication uses **gRPC** and **Protocol Buffers (Proto3)** defined in [`proto/device.proto`](../proto/device.proto):

- **Strict Binary Contract:** Both `controller` and `device` compile from the exact same `.proto` source (`wlan.device.v1.DeviceService`), preventing schema drift across containers.
- **Explicit `NULL` vs. Default Distinction (`optional`):** Standard Proto3 scalar fields default to `""` or `0`. Marking every field in `DeviceConfiguration` and `applied_version` as `optional` lets Python callers inspect `.HasField("ssid")` / `.HasField("vlan_id")` so SQL `NULL` (unset) is never confused with `""` or `0`.
- **Low-Overhead Periodic Health Checks:** Binary HTTP/2 unary `Echo` calls allow lightweight 60-second health checks with tight RPC deadlines (`GRPC_TIMEOUT_SECONDS=5.0`).
- **Acknowledgment Semantics:** `ApplyConfigurationResponse` carries both `success` and `applied_version`, allowing the controller to verify version parity rather than assuming transport success equals applied state.

---

## 2. Service & Message Definitions (`proto/device.proto`)

**Package:** `wlan.device.v1` | **Service:** `DeviceService` (4 unary RPCs, no streaming RPCs)

| RPC Method | Request Message | Response Message | Purpose |
|---|---|---|---|
| `GetDeviceInfo` | `DeviceInfoRequest` | `DeviceInfoResponse` | Fetch immutable `device_id` and `management_ip` |
| `ApplyConfiguration` | `ApplyConfigurationRequest` | `ApplyConfigurationResponse` | Push desired config and await `applied_version` ack |
| `GetConfiguration` | `GetConfigurationRequest` | `GetConfigurationResponse` | Inspect device's currently applied config & version |
| `Echo` | `EchoRequest` | `EchoResponse` | Periodic liveness health check |

### Exact Message Fields

- **`DeviceInfoRequest`**: `optional string request_id = 1`
- **`DeviceInfoResponse`**: `string device_id = 1`, `string management_ip = 2`
- **`DeviceConfiguration`**:
  - `optional string device_name = 1`
  - `optional string mac_address = 2`
  - `optional string ssid = 3`
  - `optional int32 vlan_id = 4`
  - `optional string location = 5`
  - `optional string device_type = 6`
  - `optional int64 config_version = 7`
- **`ApplyConfigurationRequest`**: `DeviceConfiguration configuration = 1`, `optional string request_id = 2`
- **`ApplyConfigurationResponse`**: `bool success = 1`, `optional int64 applied_version = 2`, `string message = 3`
- **`GetConfigurationRequest`**: `optional string request_id = 1`
- **`GetConfigurationResponse`**: `DeviceConfiguration configuration = 1`, `optional int64 applied_version = 2`
- **`EchoRequest`**: `string request_id = 1`
- **`EchoResponse`**: `string request_id = 1`, `string device_id = 2`, `bool success = 3`, `string timestamp = 4`

---

## 3. Controller Client, Device Server, Timeouts & Error Handling

### Controller Client ([`controller/app/grpc/device_client.py`](../controller/app/grpc/device_client.py))
- `GrpcDeviceClient(default_port=50051, timeout_seconds=5.0)` opens a short-lived `with grpc.insecure_channel(f"{management_ip}:{port}") as channel:` per RPC call, generates a UUID `request_id` if omitted, and passes `timeout=self._timeout_seconds` to the stub method.
- `_handle_rpc_error()` maps `grpc.RpcError` codes into `DeviceCommunicationError`:
  - `StatusCode.DEADLINE_EXCEEDED` → `"gRPC <operation> to <target> timed out after <timeout>s."`
  - `StatusCode.UNAVAILABLE` → `"Device at <target> is unreachable during <operation>: <details>"`
  - Any other `StatusCode` → `"gRPC <operation> to <target> failed (<code>): <details>"`

### Device Server ([`device/app/grpc_server/`](../device/app/grpc_server))
- [`server.py`](../device/app/grpc_server/server.py) creates `grpc.server(ThreadPoolExecutor(max_workers=10))`, binds `0.0.0.0:<GRPC_PORT>` (`add_insecure_port`), and supports `stop(grace=5.0)`.
- [`servicer.py`](../device/app/grpc_server/servicer.py) converts domain validation errors to `StatusCode.INVALID_ARGUMENT`, missing/mismatched identity to `StatusCode.NOT_FOUND`, and persistence/unexpected exceptions to `StatusCode.INTERNAL`.

---

## 4. Protobuf Code Generation & Generated Stubs

Generated files (`shared/proto/device_pb2.py` and `shared/proto/device_pb2_grpc.py`) are excluded from Git (`.gitignore`) and Docker build contexts (`.dockerignore`)—only [`shared/__init__.py`](../shared/__init__.py) and [`shared/proto/__init__.py`](../shared/proto/__init__.py) are tracked in Git.

Both [`controller/Dockerfile`](../controller/Dockerfile) and [`device/Dockerfile`](../device/Dockerfile) generate the Python stubs inline during `docker build` by staging `proto/device.proto` inside a temporary `shared/proto/` directory so `protoc` natively generates package-qualified imports (`from shared.proto import device_pb2`):

```bash
TMP_INCLUDE_DIR="$(mktemp -d)" && mkdir -p "${TMP_INCLUDE_DIR}/shared/proto" \
  && cp proto/device.proto "${TMP_INCLUDE_DIR}/shared/proto/device.proto" \
  && .venv/bin/python -m grpc_tools.protoc \
       -I"${TMP_INCLUDE_DIR}" \
       --python_out=. \
       --grpc_python_out=. \
       "${TMP_INCLUDE_DIR}/shared/proto/device.proto" \
  && rm -rf "${TMP_INCLUDE_DIR}"
```

---

## 5. Sequence Diagrams for All Four Unary RPCs

### 1. Device Information Retrieval (`GetDeviceInfo`)

```mermaid
sequenceDiagram
    participant Ctrl as Controller (GrpcDeviceClient)
    participant Svc as Device (DeviceServiceGrpcServicer)
    participant Repo as Device SQLite (device_identity)

    Ctrl->>Svc: GetDeviceInfo(request_id=uuid) [timeout=5s]
    Svc->>Repo: get_identity() + compare with DeviceConfig
    alt Identity valid
        Repo-->>Svc: DeviceIdentity(device_id, management_ip)
        Svc-->>Ctrl: DeviceInfoResponse(device_id, management_ip)
    else Missing or mismatched identity
        Svc-->>Ctrl: gRPC NOT_FOUND -> DeviceCommunicationError (502)
    end
```

### 2. Configuration Application (`ApplyConfiguration`)

```mermaid
sequenceDiagram
    participant Ctrl as Controller (GrpcDeviceClient)
    participant Svc as Device (DeviceServiceGrpcServicer)
    participant DB as Device SQLite (applied_configuration)

    Ctrl->>Svc: ApplyConfiguration(configuration, config_version, request_id)
    Svc->>Svc: Extract fields via HasField() & validate VLAN/strings
    Svc->>DB: BEGIN IMMEDIATE -> check current config_version
    alt incoming > current
        DB->>DB: UPDATE applied_configuration SET ..., config_version=incoming
        DB-->>Svc: COMMIT
        Svc-->>Ctrl: ApplyConfigurationResponse(success=true, applied_version=incoming)
    else incoming == current & matching settings
        DB-->>Svc: ROLLBACK (no-op)
        Svc-->>Ctrl: ApplyConfigurationResponse(success=true, applied_version=current)
    else incoming < current or mismatch at same version
        DB-->>Svc: ROLLBACK
        Svc-->>Ctrl: ApplyConfigurationResponse(success=false, applied_version=current)
    end
```

### 3. Configuration Retrieval (`GetConfiguration`)

```mermaid
sequenceDiagram
    participant Ctrl as Controller (GrpcDeviceClient)
    participant Svc as Device (DeviceServiceGrpcServicer)
    participant DB as Device SQLite (applied_configuration)

    Ctrl->>Svc: GetConfiguration(request_id=uuid)
    Svc->>DB: SELECT ... FROM applied_configuration WHERE id = 1
    DB-->>Svc: AppliedConfiguration (NULLs for unconfigured fields)
    Svc->>Svc: Populate only non-NULL fields on Protobuf message
    Svc-->>Ctrl: GetConfigurationResponse(configuration, applied_version)
```

### 4. Health Echo Request (`Echo`)

```mermaid
sequenceDiagram
    participant Mon as HealthMonitorService
    participant Client as GrpcDeviceClient
    participant Svc as Device (DeviceServiceGrpcServicer)

    Mon->>Client: echo(management_ip) [via asyncio.to_thread]
    Client->>Svc: Echo(request_id=uuid) [timeout=5s]
    alt Device reachable & non-empty request_id
        Svc-->>Client: EchoResponse(request_id, device_id, success=true, timestamp)
        Client-->>Mon: RemoteEchoResult
    else Timeout / Unreachable
        Client-->>Mon: Raise DeviceCommunicationError
    end
```
