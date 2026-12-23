# 10. REST API Reference

Base URL (through Nginx frontend proxy or direct controller): `http://localhost:5173` (via Nginx) or `http://localhost:8000` (direct FastAPI). Interactive OpenAPI / Swagger UI is available at `GET /docs` (`http://localhost:8000/docs`) and schema JSON at `GET /openapi.json`.

All routes are defined in [`controller/app/main.py`](../controller/app/main.py), [`controller/app/api/routes/devices.py`](../controller/app/api/routes/devices.py), [`controller/app/api/routes/configurations.py`](../controller/app/api/routes/configurations.py), and [`controller/app/api/routes/summary.py`](../controller/app/api/routes/summary.py).

---

## 1. Endpoint Summary

| Method | Path | Success Code | Purpose |
|---|---|---:|---|
| `GET` | `/healthz` | `200` | Controller liveness probe |
| `GET` | `/api/summary` | `200` | Aggregate device health & sync counts |
| `POST` | `/api/devices` | `201` | Register/onboard a device via gRPC |
| `GET` | `/api/devices` | `200` | List all registered devices |
| `GET` | `/api/devices/{device_record_id}` | `200` | Get full device details, desired config, sync state |
| `PUT` | `/api/devices/{device_record_id}` | `200` | Touch device metadata (`updated_at`; identity immutable) |
| `DELETE` | `/api/devices/{device_record_id}` | `200` | Remove device registration & cascade controller records |
| `GET` | `/api/devices/{device_record_id}/config` | `200` | Get controller desired config + live device config |
| `PUT` | `/api/devices/{device_record_id}/config` | `200` | Update desired config and push via gRPC |
| `GET` | `/api/devices/{device_record_id}/history` | `200` | Get health status transitions (newest first) |

---

## 2. Detailed Endpoint Specifications

### `GET /healthz`
- **Parameters:** None.
- **Response (`200 OK`):** `{"status": "ok"}`

### `GET /api/summary`
- **Parameters:** None.
- **Response (`200 OK`, `DeviceSummaryResponse`):**
```json
{
  "total_devices": 5,
  "online_devices": 5,
  "offline_devices": 0,
  "unknown_devices": 0,
  "in_sync_devices": 5,
  "out_of_sync_devices": 0,
  "pending_devices": 0
}
```

### `POST /api/devices`
- **Request Body (`DeviceCreateRequest`, `extra="forbid"`):**
  - `management_ip` (required string, validated as strict IPv4 via `ipaddress.IPv4Address`)
```json
{ "management_ip": "172.20.0.11" }
```
- **Response (`201 Created`, `DeviceDetailResponse`):**
```json
{
  "id": 1,
  "device_id": "AP-01",
  "management_ip": "172.20.0.11",
  "health_status": "UNKNOWN",
  "sync_state": {
    "sync_status": "IN_SYNC",
    "last_sync_attempt": "2026-12-21T08:00:00Z",
    "last_successful_sync": "2026-12-21T08:00:00Z",
    "last_error": null
  },
  "desired_configuration": {
    "device_name": null,
    "mac_address": null,
    "ssid": null,
    "vlan_id": null,
    "location": null,
    "device_type": null,
    "config_version": 0,
    "last_config_update": null
  },
  "created_at": "2026-12-21T08:00:00Z",
  "updated_at": "2026-12-21T08:00:00Z"
}
```
- **Errors:** `422` (invalid IPv4/extra fields), `409` (duplicate IP or `device_id`), `502` (unreachable/timeout/identity mismatch), `500` (DB error).

### `GET /api/devices`
- **Response (`200 OK`, `list[DeviceListItemResponse]`):** Array of registered device summaries (`id`, `device_id`, `management_ip`, `health_status`, `sync_status`, `created_at`, `updated_at`), ordered by `id ASC`.

### `GET /api/devices/{device_record_id}`
- **Path Parameter:** `device_record_id` (`int`).
- **Response (`200 OK`, `DeviceDetailResponse`):** Same schema as `POST /api/devices`.
- **Errors:** `404` (`Device with ID {id} was not found.`), `422` (non-integer path ID).

### `PUT /api/devices/{device_record_id}`
- **Path Parameter:** `device_record_id` (`int`).
- **Request Body (`DeviceMetadataUpdateRequest`, `extra="forbid"`):** `{}` (any attempt to pass `device_id` or `management_ip` fails Pydantic validation with `422`).
- **Response (`200 OK`, `DeviceDetailResponse`):** Updated `updated_at` timestamp; identity unchanged.
- **Errors:** `404`, `422`.

### `DELETE /api/devices/{device_record_id}`
- **Path Parameter:** `device_record_id` (`int`).
- **Response (`200 OK`, `DeviceDeleteResponse`):**
```json
{ "deleted": true, "id": 1, "device_id": "AP-01" }
```
- **Errors:** `404`, `500`.

### `GET /api/devices/{device_record_id}/config`
- **Path Parameter:** `device_record_id` (`int`).
- **Response (`200 OK`, `DesiredConfigurationResponse`):**
```json
{
  "device_record_id": 1,
  "device_id": "AP-01",
  "controller_configuration": {
    "device_name": "AP-01",
    "mac_address": "AA:BB:CC:DD:EE:01",
    "ssid": "NetPilot_01",
    "vlan_id": 150,
    "location": "Floor 1",
    "device_type": "Access Point",
    "config_version": 2,
    "last_config_update": "2026-12-21T08:15:00Z"
  },
  "device_configuration": {
    "device_name": "AP-01",
    "mac_address": "AA:BB:CC:DD:EE:01",
    "ssid": "NetPilot_01",
    "vlan_id": 150,
    "location": "Floor 1",
    "device_type": "Access Point",
    "config_version": 2
  },
  "device_reachable": true,
  "sync_status": "IN_SYNC",
  "last_sync_attempt": "2026-12-21T08:15:00Z",
  "last_successful_sync": "2026-12-21T08:15:00Z",
  "last_error": null
}
```
*(When the AP is unreachable via gRPC, returns `200 OK` with `device_reachable: false` and `device_configuration: null`.)*
- **Errors:** `404` if `device_record_id` is not registered.

### `PUT /api/devices/{device_record_id}/config`
- **Path Parameter:** `device_record_id` (`int`).
- **Request Body (`ConfigurationUpdateRequest`, `extra="forbid"`):** At least one of `device_name`, `mac_address`, `ssid`, `vlan_id`, `location`, `device_type`; explicitly passing `null` is rejected (`422`).
  - String fields: non-empty after `.strip()`.
  - `mac_address`: matches `^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$`.
  - `vlan_id`: integer `1`–`4094` (booleans rejected).
```json
{
  "ssid": "NetPilot_Corp",
  "vlan_id": 150
}
```
- **Response (`200 OK`, `ConfigurationUpdateResponse`):**
```json
{
  "device_record_id": 1,
  "device_id": "AP-01",
  "configuration": { "...": "..." },
  "config_version": 3,
  "sync_status": "IN_SYNC",
  "applied": true,
  "applied_version": 3,
  "message": "Configuration version 3 applied."
}
```
*(If device is already `OFFLINE`, returns `200 OK` with `applied: false`, `applied_version: null`, `sync_status: "OUT_OF_SYNC"`.)*
- **Errors:** `404`, `422`, `502` (live gRPC push failed/timed out; JSON includes `detail`, `sync_status: "OUT_OF_SYNC"`, and `config_version`).

### `GET /api/devices/{device_record_id}/history`
- **Path Parameter:** `device_record_id` (`int`).
- **Response (`200 OK`, `DeviceHistoryResponse`):** Transition events ordered newest first:
```json
{
  "device_record_id": 1,
  "device_id": "AP-01",
  "history": [
    {
      "previous_status": "UNKNOWN",
      "new_status": "ONLINE",
      "timestamp": "2026-12-21T08:01:00Z",
      "reason": "UNKNOWN -> ONLINE: Echo health check succeeded"
    }
  ]
}
```
- **Errors:** `404` if `device_record_id` does not exist.
