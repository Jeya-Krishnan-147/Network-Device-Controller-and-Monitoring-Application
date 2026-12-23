# 06. Configuration and Synchronization Lifecycle

## 1. Desired vs. Applied Configuration Model

NetPilot separates **what an operator wants** from **what a device is running**:

| Aspect | Controller Copy (`controller_data:/data/controller.db`) | Device Copy (`deviceN_data:/data/device.db`) |
|---|---|---|
| **SQLite Table** | `device_configurations` + `device_sync_state` | `applied_configuration` (`id = 1`) |
| **Role** | Operator's **desired configuration** & version | Device's **actually applied configuration** & `applied_version` |
| **Modified By** | `DeviceService.register_device` (initial mirror), `ConfigurationService.update_desired_configuration` | `DeviceService.apply_configuration` via gRPC `ApplyConfiguration` only |
| **Overwritten on Failed Push?** | **Never** — retained for retry / offline recovery | **Never** — invalid or stale updates roll back cleanly |

Each registered device maintains independent synchronization state in `device_sync_state` protected by per-device `threading.Lock` instances (`_state_locks[device_record_id]` and `_sync_locks[device_record_id]`) in [`controller/app/services/configuration_service.py`](../controller/app/services/configuration_service.py).

---

## 2. Configuration Versioning & Merging Rules

When `PUT /api/devices/{id}/config` arrives (`updates` contains only fields explicitly supplied in the JSON body via `payload.model_fields_set`):

1. **Partial Update & Latest-Value Merging:** For each of the 6 fields (`device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, `device_type`), supplied fields replace previous desired values while omitted fields keep their existing controller desired values (or remain `NULL` if never set).
2. **Version Progression:**
   - If the merged settings tuple differs from `existing_cfg.settings_tuple()` **or** `existing_cfg.config_version == 0`, the controller increments `config_version = existing_cfg.config_version + 1`, saves `device_configurations`, and sets `sync_status = PENDING`.
   - If the merged settings equal a non-zero `existing_cfg` (for example, retrying a previously failed version), `config_version` stays unchanged and `mark_sync_attempt_pending()` updates `sync_status = PENDING` and `last_sync_attempt`.

---

## 3. Synchronization Statuses

| Status Constant | UI Label | Exact Meaning in Controller |
|---|---|---|
| `IN_SYNC` | In Sync (Green) | Device acknowledged `ApplyConfiguration` with `success=True` and `applied_version == desired_config_version`, or onboarding / `GetConfiguration` parity verified matching configuration and version. |
| `PENDING` | Pending (Amber) | Desired configuration saved in controller SQLite and synchronization is currently in progress or awaiting gRPC acknowledgment. |
| `OUT_OF_SYNC` | Out of Sync (Red) | Delivery skipped (device already `OFFLINE`), gRPC failed or timed out, device rejected the update, `applied_version` mismatched, or `GetConfiguration` drift was detected. |

---

## 4. State Transitions & Acknowledgment Protection

### State Transition Summary

```mermaid
stateDiagram-v2
    [*] --> IN_SYNC : Onboarding verified (GetConfiguration matches)
    [*] --> OUT_OF_SYNC : Onboarding version mismatch
    IN_SYNC --> PENDING : PUT /config saves new version
    OUT_OF_SYNC --> PENDING : Retry PUT /config or recovery resync starts
    PENDING --> IN_SYNC : Valid ack (success=true & applied_version==desired_version)
    PENDING --> OUT_OF_SYNC : Device OFFLINE, gRPC timeout/error, version mismatch, or superseded
```

### Stale Acknowledgment & Concurrency Protection
Implemented in `ConfigurationService._push_desired_configuration()` and `ConfigurationRepository.mark_in_sync()` / `mark_out_of_sync()` ([`controller/app/repositories/configuration_repository.py`](../controller/app/repositories/configuration_repository.py)):

1. **Pre-Push Supersede Check:** Before pushing over gRPC, if `latest.configuration.config_version > desired_cfg.config_version`, the older attempt exits cleanly without overwriting newer desired state.
2. **Post-RPC Supersede Check:** After `apply_configuration()` returns (or fails), the controller re-reads `latest.configuration.config_version` under `_get_state_lock`. If a newer version was saved while gRPC was in flight, the older ack/error is ignored.
3. **Database `expected_version` Guard:** Both `mark_in_sync(expected_version=...)` and `mark_out_of_sync(expected_version=...)` re-check `SELECT config_version FROM device_configurations` inside `BEGIN IMMEDIATE` SQLite transactions so a stale worker can never transition a newer desired version to `IN_SYNC`.

---

## 5. Lifecycle Sequence Diagrams

### 1. Normal Configuration Update (`IN_SYNC -> PENDING -> IN_SYNC`)

```mermaid
sequenceDiagram
    participant UI as Frontend / Client
    participant API as Controller API & ConfigurationService
    participant DB as Controller SQLite
    participant AP as Simulated AP (gRPC + SQLite)

    UI->>API: PUT /api/devices/1/config (e.g. ssid="NetPilot_01")
    API->>DB: Merge fields, config_version += 1, sync_status = PENDING
    API->>AP: gRPC ApplyConfiguration(desired_cfg, vN)
    AP->>AP: Validate, commit SQLite vN
    AP-->>API: ApplyConfigurationResponse(success=true, applied_version=N)
    API->>DB: mark_in_sync(expected_version=N), clear last_error
    DB-->>API: DeviceSyncState(IN_SYNC)
    API-->>UI: 200 OK (applied=true, sync_status=IN_SYNC, config_version=N)
```

### 2. Device Offline During Configuration Update (`OUT_OF_SYNC` Retention)

```mermaid
sequenceDiagram
    participant UI as Frontend / Client
    participant API as ConfigurationService
    participant DB as Controller SQLite

    UI->>API: PUT /api/devices/3/config (while AP-03 health_status == OFFLINE)
    API->>DB: Merge fields, increment config_version, sync_status = PENDING
    API->>API: Detect health_status == OFFLINE (skip blocking gRPC push)
    API->>DB: mark_out_of_sync(expected_version, "Device is offline; queued...")
    API-->>UI: 200 OK (applied=false, sync_status=OUT_OF_SYNC, desired saved)
```

### 3. Multiple Partial Updates While Offline

```mermaid
sequenceDiagram
    participant UI as Frontend / Client
    participant API as ConfigurationService
    participant DB as Controller SQLite
    participant AP as AP-03 (later ONLINE)

    UI->>API: Update 1: ssid="NetPilot_V1" (AP-03 OFFLINE)
    API->>DB: Save v1 (ssid="NetPilot_V1"), OUT_OF_SYNC
    UI->>API: Update 2: vlan_id=100 (AP-03 OFFLINE)
    API->>DB: Merge with v1 -> Save v2 (ssid="NetPilot_V1", vlan=100), OUT_OF_SYNC
    UI->>API: Update 3: ssid="NetPilot_V2" (AP-03 OFFLINE)
    API->>DB: Merge with v2 -> Save v3 (ssid="NetPilot_V2", vlan=100), OUT_OF_SYNC
    Note over AP,DB: When AP-03 comes online, only latest complete v3 is pushed
    API->>AP: ApplyConfiguration(ssid="NetPilot_V2", vlan=100, config_version=3)
    AP-->>API: success=true, applied_version=3
    API->>DB: mark_in_sync(expected_version=3)
```

### 4. Device Recovery & Automatic Resynchronization

```mermaid
sequenceDiagram
    participant Mon as HealthMonitorService
    participant Cfg as ConfigurationService
    participant DB as Controller SQLite
    participant AP as Simulated AP

    Mon->>AP: Echo(request_id)
    AP-->>Mon: EchoResponse(success=true)
    Mon->>DB: Record OFFLINE -> ONLINE transition
    Mon->>Cfg: resynchronize_device(device_record_id)
    Cfg->>AP: GetConfiguration()
    AP-->>Cfg: applied_version=0 (behind desired v3)
    Cfg->>DB: mark_sync_attempt_pending() -> PENDING
    Cfg->>AP: ApplyConfiguration(latest desired v3)
    AP-->>Cfg: ApplyConfigurationResponse(success=true, applied_version=3)
    Cfg->>DB: mark_in_sync(expected_version=3) -> IN_SYNC
```

### 5. Failed Configuration Synchronization (gRPC Timeout / Rejection)

```mermaid
sequenceDiagram
    participant UI as Frontend / Client
    participant API as ConfigurationService
    participant DB as Controller SQLite
    participant AP as Simulated AP

    UI->>API: PUT /api/devices/1/config
    API->>DB: Save desired vN, sync_status = PENDING
    API->>AP: ApplyConfiguration(vN) [deadline 5s]
    alt RPC Timeout / Unreachable
        AP--xAPI: DEADLINE_EXCEEDED / UNAVAILABLE
        API->>DB: mark_out_of_sync(expected_version=N, last_error=msg)
        API-->>UI: HTTP 502 {"detail": msg, "sync_status": "OUT_OF_SYNC", "config_version": N}
    else Device Rejects or Mismatched Version
        AP-->>API: success=false or applied_version != N
        API->>DB: mark_out_of_sync(expected_version=N, last_error=reason)
        API-->>UI: HTTP 200 (applied=false, sync_status=OUT_OF_SYNC)
    end
```

### Controller Restart Behaviour
Desired configurations (`device_configurations`), sync states (`device_sync_state`), and `config_version` persist in `controller_data:/data/controller.db`. On controller restart, any device left `OUT_OF_SYNC` or `PENDING` retains its latest desired configuration and is automatically reconciled on the next successful `Echo` health-monitoring cycle (or manual retry).
