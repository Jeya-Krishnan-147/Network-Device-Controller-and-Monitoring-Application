# 09. Database Design

NetPilot uses **six independent SQLite databases**: one controller database (`controller_data:/data/controller.db`) and one per simulated AP container (`device1_data:/data/device.db` through `device5_data:/data/device.db`). Both layers configure `isolation_level=None` with explicit `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK`, `PRAGMA busy_timeout = 5000`, `PRAGMA synchronous = FULL`, `timeout=30.0`, `check_same_thread=False`, and `threading.RLock`.

---

## 1. Controller Database (`controller_data:/data/controller.db`)

Initialized by [`ControllerDatabase.initialize()`](../controller/app/core/database.py) with `PRAGMA foreign_keys = ON;`.

```mermaid
erDiagram
    devices ||--|| device_configurations : "has desired config (ON DELETE CASCADE)"
    devices ||--|| device_sync_state : "has sync state (ON DELETE CASCADE)"
    devices ||--o{ device_status_history : "records health history (ON DELETE CASCADE)"

    devices {
        INTEGER id PK
        TEXT device_id UK
        TEXT management_ip UK
        TEXT created_at
        TEXT updated_at
    }

    device_configurations {
        INTEGER id PK
        INTEGER device_record_id FK "UNIQUE NOT NULL"
        TEXT device_name
        TEXT mac_address
        TEXT ssid
        INTEGER vlan_id
        TEXT location
        TEXT device_type
        INTEGER config_version
        TEXT last_config_update
        TEXT updated_at
    }

    device_sync_state {
        INTEGER id PK
        INTEGER device_record_id FK "UNIQUE NOT NULL"
        TEXT sync_status
        TEXT last_sync_attempt
        TEXT last_successful_sync
        TEXT last_error
    }

    device_status_history {
        INTEGER id PK
        INTEGER device_record_id FK
        TEXT previous_status
        TEXT status
        TEXT changed_at
        TEXT reason
    }
```

### Controller Tables, Constraints & Indexes

1. **`devices`**:
   - `id INTEGER PRIMARY KEY AUTOINCREMENT`
   - `device_id TEXT UNIQUE NOT NULL`
   - `management_ip TEXT UNIQUE NOT NULL`
   - `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL` (UTC ISO-8601)
2. **`device_configurations`** (Controller **desired** configuration):
   - `id INTEGER PRIMARY KEY AUTOINCREMENT`
   - `device_record_id INTEGER UNIQUE NOT NULL` (`FOREIGN KEY (device_record_id) REFERENCES devices(id) ON DELETE CASCADE`)
   - Nullable configuration fields: `device_name TEXT NULL`, `mac_address TEXT NULL`, `ssid TEXT NULL`, `vlan_id INTEGER NULL`, `location TEXT NULL`, `device_type TEXT NULL`
   - `config_version INTEGER NOT NULL DEFAULT 0`, `last_config_update TEXT NULL`, `updated_at TEXT NOT NULL`
3. **`device_sync_state`**:
   - `id INTEGER PRIMARY KEY AUTOINCREMENT`
   - `device_record_id INTEGER UNIQUE NOT NULL` (`FOREIGN KEY ... ON DELETE CASCADE`)
   - `sync_status TEXT NOT NULL` (`IN_SYNC`, `PENDING`, or `OUT_OF_SYNC`)
   - `last_sync_attempt TEXT NULL`, `last_successful_sync TEXT NULL`, `last_error TEXT NULL`
   - Index: `idx_device_sync_state_status ON device_sync_state (sync_status)`
4. **`device_status_history`**:
   - `id INTEGER PRIMARY KEY AUTOINCREMENT`
   - `device_record_id INTEGER NOT NULL` (`FOREIGN KEY ... ON DELETE CASCADE`)
   - `previous_status TEXT NULL`, `status TEXT NOT NULL`, `changed_at TEXT NOT NULL`, `reason TEXT NULL`
   - Index: `idx_device_status_history_device_id ON device_status_history (device_record_id, id DESC)`

### Migrations & Cascading Deletes
- **Idempotent Migration:** `ControllerDatabase.initialize()` runs `PRAGMA table_info(device_status_history)` and adds `previous_status TEXT NULL` via `ALTER TABLE` if missing on older databases.
- **Cascading Delete:** `DELETE FROM devices WHERE id = ?` cascades automatically to `device_configurations`, `device_sync_state`, and `device_status_history` because `PRAGMA foreign_keys = ON` is enabled on initialization.

---

## 2. Simulated Device Databases (`device1_data`–`device5_data:/data/device.db`)

Initialized by [`SQLiteDeviceRepository.initialize()`](../device/app/repositories/sqlite_repository.py).

```mermaid
erDiagram
    device_identity {
        TEXT device_id PK
        TEXT management_ip
        TEXT created_at
    }

    applied_configuration {
        INTEGER id PK
        TEXT device_name
        TEXT mac_address
        TEXT ssid
        INTEGER vlan_id
        TEXT location
        TEXT device_type
        INTEGER config_version
        TEXT last_config_update
    }
```

### Device Tables & Protections
1. **`device_identity`**:
   - `device_id TEXT PRIMARY KEY`, `management_ip TEXT NOT NULL`, `created_at TEXT NOT NULL`
   - Trigger `enforce_single_device_identity` (`BEFORE INSERT WHEN (SELECT COUNT(*) FROM device_identity) >= 1`) guarantees only one identity exists per DB. On startup, mismatches against runtime `DEVICE_ID` / `MANAGEMENT_IP` raise `DeviceIdentityMismatchError`.
2. **`applied_configuration`** (Device **applied** configuration):
   - `id INTEGER PRIMARY KEY CHECK (id = 1)`
   - All 6 configurable fields initialized to `NULL`, `config_version INTEGER NOT NULL DEFAULT 0`, `last_config_update TEXT NULL`.

---

## 3. Controller Desired vs. Device Applied Configuration

| Comparison | `controller.db` (`device_configurations`) | `device.db` (`applied_configuration`) |
|---|---|---|
| **Cardinality** | One row per registered device (`1..N`) | Single row (`id = 1`) for that container |
| **Source of Truth** | Latest configuration requested by operator | Configuration verified & persisted by the device |
| **Updated While AP Offline?** | Yes (saved and queued as `OUT_OF_SYNC`) | No (remains at last applied version until re-sync) |
