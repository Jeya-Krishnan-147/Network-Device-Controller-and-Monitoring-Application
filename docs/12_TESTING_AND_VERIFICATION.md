# 12. Testing and Verification

## 1. Automated Test Architecture

NetPilot maintains **104 verified automated tests** across Python and JavaScript without modifying production behavior:

| Suite | Runner | Test Count (Verified) | Location |
|---|---|---:|---|
| Controller & Proto Contract | `.venv/bin/pytest controller/tests` | **51 passed** | [`controller/tests/`](../controller/tests) |
| Simulated AP Device | `.venv/bin/pytest device/tests` | **17 passed** | [`device/tests/`](../device/tests) |
| **Combined Python Suite** | `.venv/bin/pytest` | **68 passed** | Configured in [`pytest.ini`](../pytest.ini) |
| Frontend Unit Tests | `npm test` (`node --test src/**/*.test.js`) | **36 passed** | [`frontend/src/`](../frontend/src) |

*(Note: Controller FastAPI `TestClient` runs currently emit 1 pre-existing `StarletteDeprecationWarning` regarding `httpx`.)*

---

## 2. Python Test Coverage Breakdown

### Controller & Contract Tests (`51` tests across `10` files)
- [`test_controller_api.py`](../controller/tests/test_controller_api.py) (`4`): `/healthz`, `/openapi.json`, onboarding validation/duplicates/no-partial-records, device CRUD, IP immutability, `/api/summary`, config update lifecycle.
- [`test_sync_lifecycle.py`](../controller/tests/test_sync_lifecycle.py) (`5`): Onboarding parity, 5-device independence (`AP-01`–`AP-05`), real gRPC timeout → `OUT_OF_SYNC`, concurrent stale-ack safety, recovery re-sync lifecycle.
- [`test_offline_config_retention.py`](../controller/tests/test_offline_config_retention.py) (`6`): Non-blocking offline updates, multi-edit field merging while offline, real device recovery auto re-sync, retention across controller restart, stale-ack protection.
- [`test_health_monitoring.py`](../controller/tests/test_health_monitoring.py) (`8`): Monitoring config validation, 2-failure threshold (`UNKNOWN`/`ONLINE` → `OFFLINE`), per-device error isolation, concurrent re-sync deduplication, single-loop start/stop.
- [`test_health_monitoring_integration.py`](../controller/tests/test_health_monitoring_integration.py) (`2`): End-to-end gRPC `Echo` failure/recovery + auto re-sync and FastAPI `lifespan` non-blocking REST responsiveness under slow device.
- [`test_device_status_history.py`](../controller/tests/test_device_status_history.py) (`4`): `GET /api/devices/{id}/history` (`404`, empty, newest-first, no duplicate rows), live gRPC transitions, legacy DB `previous_status` migration.
- [`test_backend_improvements.py`](../controller/tests/test_backend_improvements.py) (`6`): Dual controller/device `GET /config`, unreachable fallback, strict 3 sync statuses, `CORS_ORIGINS` parsing & wildcard rejection, `.env.example` consistency.
- [`test_controller_grpc_client.py`](../controller/tests/test_controller_grpc_client.py) (`3`): All 4 RPCs against real `DeviceGrpcServer`, unreachable error handling, RPC timeout handling.
- [`test_controller_database.py`](../controller/tests/test_controller_database.py) (`5`): Schema/index init, initial registration defaults, persistence across reopen, unique constraints, cascade deletes.
- [`test_device_proto_contract.py`](../controller/tests/test_device_proto_contract.py) (`8`): Proto3 `HasField()` `NULL` vs `0`/`""` distinction, serialization roundtrips, 4 unary RPC descriptor checks, subpackage import contexts.

### Simulated Device Tests (`17` tests across `2` files)
- [`test_device_unit.py`](../device/tests/test_device_unit.py) (`15`): Env/IPv4/`:memory:` config validation, single-identity trigger, `ApplyConfiguration` atomicity, version rejection (`< current`), idempotency (`== current`), rollback on DB/input errors.
- [`test_device_grpc_integration.py`](../device/tests/test_device_grpc_integration.py) (`2`): Full 4-RPC live server lifecycle + persistence across restart, subprocess `device.app.main` startup and graceful shutdown.

---

## 3. Frontend Test & Lint Coverage

- [`frontend/src/hooks/useOverviewDashboard.test.js`](../frontend/src/hooks/useOverviewDashboard.test.js) (`4`): Elapsed interval calculation, timer reset across `15`/`30`/`60`s, `Off` mode disabling timers & `visibilitychange`, returning to visible tab catch-up refresh & duplicate prevention.
- [`frontend/src/services/controllerApi.test.js`](../frontend/src/services/controllerApi.test.js) (`9`): Base URL resolution (`PROD` relative paths vs dev fallback), `cache: 'no-store'` on `GET`, `/healthz`, `/api/summary`, onboarding `409`/`422`/`502`, delete, config GET/PUT, device history.
- [`frontend/src/utils/dashboardUtils.test.js`](../frontend/src/utils/dashboardUtils.test.js) (`16`): Refresh options, formatters, badges, chart aggregations, search/filters, MAC/VLAN/form validation, save outcome interpretation, sync recency.
- [`frontend/src/utils/deviceHistory.test.js`](../frontend/src/utils/deviceHistory.test.js) (`3`): Newest-first sorting, invalid/empty payload handling, status badge mapping.
- [`frontend/src/utils/formDraftStorage.test.js`](../frontend/src/utils/formDraftStorage.test.js) (`4`): Session draft persistence, per-device draft isolation, equality/dirty tracking, storage error resilience.

---

## 4. Running Tests, Linting & Manual Verification

```bash
# 1. Python tests (requires local Protobuf stubs generated into shared/proto/)
./.venv/bin/pytest -v
./.venv/bin/pytest -v controller/tests
./.venv/bin/pytest -v device/tests

# 2. Frontend lint, unit tests, and production build
cd frontend
npm run lint
npm test
npm run build

# 3. Docker Compose validation and builds
docker compose config --quiet
docker compose build controller ap-01 frontend
```

### Manual Smoke Testing
- **Via Swagger UI (`http://localhost:8000/docs`):** Check `GET /healthz`, onboard `172.20.0.11` via `POST /api/devices`, inspect `GET /api/devices/1/config`, update SSID via `PUT /api/devices/1/config`, and inspect `GET /api/devices/1/history`.
- **Via Web Frontend (`http://localhost:5173`):** Verify `Overview` cards and charts, register `172.20.0.11`–`172.20.0.15` in `Devices`, inspect **Device Status History** in the View modal, edit config in `Configuration`, compare desired vs. applied config in `Synchronization`, and test `docker compose stop ap-03` / `start ap-03` to observe `OFFLINE` detection (`~120s` default) and recovery re-sync.
