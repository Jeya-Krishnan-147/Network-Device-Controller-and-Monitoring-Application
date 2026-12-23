# 14. Troubleshooting and FAQ

---

### 1. Docker Containers Not Starting
- **Symptoms:** `docker compose up -d` fails or a container immediately exits (`Exited (1)`).
- **Possible Causes:** Invalid `.env` values (`DEVICE_ID` empty, invalid `MANAGEMENT_IP`, `CORS_ORIGINS=*`, `:memory:` DB path), or `controller_data`/`deviceN_data` volume permission/identity mismatch.
- **Diagnostics:**
  ```bash
  docker compose ps
  docker compose logs --tail 50 controller ap-01
  ```
- **Solution:** Validate `.env` against [`.env.example`](../.env.example). If a device logs `DeviceIdentityMismatchError`, confirm `AP_0X_DEVICE_ID` and `AP_0X_MANAGEMENT_IP` match the identity stored when that volume was initialized.

### 2. Port Conflicts (`5173` or `8000`)
- **Symptoms:** Error binding `0.0.0.0:5173` or `0.0.0.0:8000` when starting Compose or local `vite dev` / `uvicorn`.
- **Possible Causes:** Local `npm run dev` or `uvicorn` process is already occupying `:5173` or `:8000`.
- **Diagnostics:** `lsof -i :5173 -i :8000` (macOS/Linux) or `netstat -ano | findstr :5173` (Windows).
- **Solution:** Stop the conflicting local server (or `docker compose stop frontend` during local Vite dev) before starting the container.

### 3. Controller Unavailable (`Controller Offline` in Sidebar / `502` from Nginx)
- **Symptoms:** Sidebar shows `Controller Offline`, or browser receives HTTP `502 Bad Gateway` on `/api/*`.
- **Possible Causes:** `wlan-controller` container is stopped, crashed, or not attached to `wlan_mgmt_net`.
- **Diagnostics:**
  ```bash
  docker compose ps controller
  curl -i http://localhost:8000/healthz
  curl -i http://localhost:5173/healthz
  docker compose logs --tail 50 controller frontend
  ```
- **Solution:** Start or restart `controller` (`docker compose up -d controller`) and verify `controller` and `frontend` share `wlan_mgmt_net`.

### 4. Simulated AP Device Unavailable / gRPC Connection Failures
- **Symptoms:** Onboarding returns `502` (`Device at 172.20.0.1X:50051 is unreachable` or `timed out after 5.0s`), or health stays `OFFLINE`.
- **Possible Causes:** Target AP container is stopped, wrong static IP entered (`172.20.0.11`–`172.20.0.15`), or wrong `DEVICE_GRPC_PORT`.
- **Diagnostics:**
  ```bash
  docker compose ps
  docker network inspect wlan_mgmt_net
  docker compose logs --tail 40 ap-03
  ```
- **Solution:** Ensure the target AP container is running and attached to `wlan_mgmt_net` at its expected static IP (`172.20.0.11`–`172.20.0.15`), and `DEVICE_GRPC_PORT` matches `GRPC_PORT=50051`.

### 5. Configuration Remaining `OUT_OF_SYNC`
- **Symptoms:** Device shows `Out of Sync` after `PUT /api/devices/{id}/config`.
- **Possible Causes:** Device was `OFFLINE` during update, `ApplyConfiguration` timed out (`5s`), device rejected invalid/stale version, or a newer version superseded an in-flight push.
- **Diagnostics:** Check `Last Synchronization Error` in `SyncDetailModal` or call `GET /api/devices/{id}/config` and `docker compose logs --tail 40 controller`.
- **Solution:** Ensure the target AP is running and reachable (`ONLINE`); `HealthMonitorService` automatically calls `resynchronize_device()` on the next successful Echo cycle, or click **Save Changes** again in the Configuration panel to trigger an immediate retry.

### 6. Device Appears Slow to Transition `OFFLINE` or Recover `ONLINE`
- **Symptoms:** After running `docker compose stop ap-03` or `docker compose start ap-03`, the dashboard does not change within a few seconds.
- **Possible Causes:** Default monitoring uses `HEALTH_CHECK_INTERVAL_SECONDS=60` and `HEALTH_CHECK_FAILURE_THRESHOLD=2` (up to `~120s` to mark `OFFLINE`, up to `60s` to detect recovery), plus frontend Auto Refresh defaults to `30s`.
- **Diagnostics:** `docker compose logs -f controller` (watch `controller.monitoring` cycles).
- **Solution:** Wait for two `Echo` cycles (`OFFLINE`) or one cycle (`ONLINE`), or click **Refresh** after `controller.monitoring` logs the transition. Returning to a backgrounded browser tab triggers visibility catch-up refresh automatically once the selected Auto Refresh interval has elapsed.

### 7. SQLite Persistence or Volume Issues
- **Symptoms:** Devices disappear after `docker compose down`, or SQLite errors appear.
- **Possible Causes:** `docker compose down -v` was used (deleting named volumes), or `:memory:` was configured in `.env`.
- **Diagnostics:** `docker volume ls` (verify `controller_data`, `device1_data`–`device5_data`).
- **Solution:** Always stop containers with `docker compose down` (without `-v`) and keep file paths under `/data/*.db` inside containers.

### 8. Protobuf Import Errors Locally (`ModuleNotFoundError: No module named 'shared.proto.device_pb2'`)
- **Symptoms:** Running `.venv/bin/pytest` fails importing `device_pb2` / `device_pb2_grpc`.
- **Possible Causes:** Generated stubs are gitignored and not yet compiled locally (or `protoc` ran without staging `shared/proto/` include root, producing bare `import device_pb2`).
- **Solution:** Run the staged `protoc` command from [13. Installation and Developer Setup](13_DEVELOPER_SETUP.md) from the repository root.

### 9. Frontend API or Nginx Proxy Errors
- **Symptoms:** Browser hits `http://localhost:8000` in production or sees `404`/`502` or CORS errors.
- **Possible Causes:** `VITE_API_BASE_URL` was accidentally set to `http://localhost:8000` during `docker compose build frontend`, or `wlan-frontend` is running an older image.
- **Diagnostics:** `docker compose logs --tail 50 frontend` and browser DevTools Network tab.
- **Solution:** Ensure `frontend` has no `VITE_API_BASE_URL` override in `docker-compose.yml` during production builds so `getApiBaseUrl()` uses same-origin relative paths (`/api/*`, `/healthz`) proxied by `nginx.conf`, then run `docker compose up -d --build frontend`.

### 10. Common Test Failures
- **Frontend tests fail on Node `< 20.19`:** Upgrade Node.js to `22.x` LTS.
- **Pytest tests fail importing `controller` / `device`:** Run pytest from repository root (`./.venv/bin/pytest`), where `pytest.ini` configures `pythonpath = .` and `testpaths = controller/tests device/tests`.
