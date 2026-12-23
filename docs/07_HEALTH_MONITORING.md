# 07. Health Monitoring and Device Status History

## 1. Health Monitoring Architecture

Background availability monitoring is implemented in [`controller/app/monitoring/health_monitor.py`](../controller/app/monitoring/health_monitor.py) (`HealthMonitorService`) and started automatically inside FastAPI's `lifespan` manager ([`controller/app/main.py`](../controller/app/main.py)).

- **Check Mechanism:** Unary gRPC `Echo` RPC via `GrpcDeviceClient.echo()` wrapped in `asyncio.to_thread()` so network/timeout waits never block the FastAPI event loop.
- **Configurable Parameters ([`controller/app/core/config.py`](../controller/app/core/config.py)):**
  - `HEALTH_CHECK_INTERVAL_SECONDS` (default `60.0` seconds)
  - `GRPC_TIMEOUT_SECONDS` (default `5.0` seconds per `Echo` call)
  - `HEALTH_CHECK_FAILURE_THRESHOLD` (default `2` consecutive failed checks)
- **Concurrency & Isolation:**
  - `self._cycle_lock` (`asyncio.Lock`) prevents overlapping monitoring cycles.
  - Each cycle queries `DeviceRepository.list_devices_for_monitoring()` and checks all devices concurrently via `asyncio.gather(..., return_exceptions=True)`, isolating failures per device.
  - `self._failure_counts: dict[int, int]` tracks consecutive failures independently for each `device_record_id`.

---

## 2. Health Statuses vs. Synchronization Statuses

Health status and synchronization status are **orthogonal dimensions**:

| Health Status | Trigger | Synchronization Status | Trigger |
|---|---|---|---|
| `UNKNOWN` | Initial status immediately upon registration (`device_status_history` entry created) until the first Echo cycle completes. | `IN_SYNC` | Verified parity or valid `ApplyConfiguration` ack matching `desired_config_version`. |
| `ONLINE` | `Echo` returns `success=True` (`_failure_counts[id]` resets to `0`). | `PENDING` | Config update saved and gRPC push/ack currently running. |
| `OFFLINE` | `consecutive_failures >= HEALTH_CHECK_FAILURE_THRESHOLD` (`2` by default). | `OUT_OF_SYNC` | Offline device update queued, push failed/timed out, version mismatch, or drift detected. |

---

## 3. Offline Detection & Recovery Sequences

### Offline Detection Sequence (`2` Consecutive Failed Echo Checks)

```mermaid
sequenceDiagram
    participant Mon as HealthMonitorService
    participant AP as AP-03 (172.20.0.13)
    participant DB as Controller SQLite (device_status_history)

    Note over AP: AP-03 container stops
    Mon->>AP: Cycle 1: Echo() [timeout 5s]
    AP--xMon: UNAVAILABLE / DEADLINE_EXCEEDED
    Mon->>Mon: _failure_counts[AP-03] = 1 (< threshold 2; retain ONLINE)
    Note over Mon: Wait HEALTH_CHECK_INTERVAL_SECONDS (60s)
    Mon->>AP: Cycle 2: Echo() [timeout 5s]
    AP--xMon: UNAVAILABLE
    Mon->>Mon: _failure_counts[AP-03] = 2 (>= threshold 2)
    Mon->>DB: record_health_status_transition(OFFLINE, "2 consecutive Echo failures (...)")
    DB->>DB: INSERT (previous_status="ONLINE", status="OFFLINE", changed_at, reason)
```

### Recovery & Automatic Re-Synchronization Sequence

```mermaid
sequenceDiagram
    participant Mon as HealthMonitorService
    participant DB as Controller SQLite
    participant Cfg as ConfigurationService
    participant AP as AP-03 (restarted)

    Mon->>AP: Echo()
    AP-->>Mon: EchoResponse(success=true)
    Mon->>Mon: Reset _failure_counts[AP-03] = 0
    Mon->>DB: record_health_status_transition(ONLINE, "Echo health check succeeded")
    DB->>DB: INSERT (previous_status="OFFLINE", status="ONLINE", changed_at, reason)
    Mon->>Cfg: resynchronize_device(AP-03 id)
    Note over Cfg: Non-blocking _sync_locks[id] prevents concurrent duplicate pushes
    Cfg->>AP: GetConfiguration() -> compare with latest desired config
    alt Desired differs or status is OUT_OF_SYNC / PENDING
        Cfg->>DB: mark_sync_attempt_pending()
        Cfg->>AP: ApplyConfiguration(latest desired config)
        AP-->>Cfg: ApplyConfigurationResponse(success=true, applied_version=vN)
        Cfg->>DB: mark_in_sync(expected_version=vN)
    end
```

---

## 4. Device Status History, Persistence & Migration

Implemented in [`controller/app/repositories/device_repository.py`](../controller/app/repositories/device_repository.py) and [`controller/app/core/database.py`](../controller/app/core/database.py):

- **Table `device_status_history`:** Stores `id`, `device_record_id` (FK → `devices(id) ON DELETE CASCADE`), `previous_status`, `status`, `changed_at`, and `reason`.
- **Deduplication Rule:** `record_health_status_transition()` inspects the latest row (`ORDER BY id DESC LIMIT 1`); if `previous_status == new_status`, it returns `changed=False` without inserting duplicate rows.
- **Reason Formatting:** Controller writes `f"{previous_status} -> {new_status}: {reason}"` (e.g., `"ONLINE -> OFFLINE: 2 consecutive Echo failures (...)"` or `"OFFLINE -> ONLINE: Echo health check succeeded"`).
- **Schema Migration:** On startup, `ControllerDatabase.initialize()` inspects `PRAGMA table_info(device_status_history)` and automatically executes `ALTER TABLE device_status_history ADD COLUMN previous_status TEXT NULL;` on older SQLite files without data loss. When reading legacy rows with `previous_status IS NULL`, `DeviceRepository.get_status_history()` infers fallback prior status only if older rows exist (or sets `""` in `DeviceStatusHistoryItemResponse` for the initial registration entry).
- **History API (`GET /api/devices/{id}/history`):** `DeviceService.get_device_history()` calls `DeviceRepository.get_status_transitions()`, which excludes the initial `previous_status=NULL` registration entry and returns actual status transitions (`UNKNOWN -> ONLINE`, `ONLINE -> OFFLINE`, `OFFLINE -> ONLINE`) newest-first (`ORDER BY id ASC` then reversed).

---

## 5. Frontend Health Visualizations

- **Overview Page ([`frontend/src/pages/OverviewPage.jsx`](../frontend/src/pages/OverviewPage.jsx)):** Displays `SummaryCards` (`Total Devices`, `Online Devices`, `Offline Devices`, `Out of Sync`, `In Sync`, plus dynamic `Unknown Health Status` / `Pending Synchronization` pills when counts `> 0`), the `Device Status Distribution` donut chart (`DeviceStatusChart.jsx`), and the `Registered Devices` table showing per-device health badges (`Online`, `Offline`, `Unknown`).
- **Devices Page (`DeviceDetailModal`):** Fetches `GET /api/devices/{id}/history` when opened and renders the **Device Status History** section (`previous_status → new_status` badges, formatted timestamp, and transition reason) independently from device detail fetching so history errors never block viewing device details.
