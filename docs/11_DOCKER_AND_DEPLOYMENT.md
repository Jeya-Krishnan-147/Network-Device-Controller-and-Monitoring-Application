# 11. Docker and Deployment

## 1. Docker Compose Architecture

Defined in [`docker-compose.yml`](../docker-compose.yml), NetPilot orchestrates **7 services**, **1 dedicated bridge network**, and **6 named persistent volumes**:

| Service | Container Name | Image | Context & Dockerfile | Ports | IP / Network | Volume |
|---|---|---|---|---|---|---|
| `controller` | `wlan-controller` | `wlan-controller:latest` | `.` / `controller/Dockerfile` | `8000:8000` | `172.20.0.2` (`wlan_mgmt_net`) | `controller_data:/data` |
| `ap-01` | `wlan-ap-01` | `wlan-device:latest` | `.` / `device/Dockerfile` | `50051/tcp` (internal) | `172.20.0.11` (`wlan_mgmt_net`) | `device1_data:/data` |
| `ap-02` | `wlan-ap-02` | `wlan-device:latest` | `.` / `device/Dockerfile` | `50051/tcp` (internal) | `172.20.0.12` (`wlan_mgmt_net`) | `device2_data:/data` |
| `ap-03` | `wlan-ap-03` | `wlan-device:latest` | `.` / `device/Dockerfile` | `50051/tcp` (internal) | `172.20.0.13` (`wlan_mgmt_net`) | `device3_data:/data` |
| `ap-04` | `wlan-ap-04` | `wlan-device:latest` | `.` / `device/Dockerfile` | `50051/tcp` (internal) | `172.20.0.14` (`wlan_mgmt_net`) | `device4_data:/data` |
| `ap-05` | `wlan-ap-05` | `wlan-device:latest` | `.` / `device/Dockerfile` | `50051/tcp` (internal) | `172.20.0.15` (`wlan_mgmt_net`) | `device5_data:/data` |
| `frontend` | `wlan-frontend` | `wlan-frontend:latest` | `./frontend` / `Dockerfile` | `5173:80` | dynamic (`wlan_mgmt_net`) | — |

- **Network:** `wlan_mgmt_net`, driver `bridge`, IP Address Management (**IPAM**) subnet `172.20.0.0/24`, gateway `172.20.0.1`.
- **Restart Policy:** `restart: unless-stopped` on all 7 services; `frontend` declares `depends_on: [controller]`.

---

## 2. Dockerfiles, Build Contexts & Protobuf Generation

- **Controller ([`controller/Dockerfile`](../controller/Dockerfile)) & Device ([`device/Dockerfile`](../device/Dockerfile)):**
  - Base image `python:3.13-slim`, `WORKDIR /app`, `PYTHONPATH=/app`.
  - Root [`.dockerignore`](../.dockerignore) excludes `.env`, `.venv`, `.git`, `node_modules`, `dist`, `*.db`, `shared/proto/*_pb2*.py`, `controller/tests`, and `device/tests`.
  - Copies `proto/`, `shared/`, and service source, then compiles `proto/device.proto` inline inside `RUN` using a temporary `shared/proto/` staging directory so `protoc` emits package-qualified imports (`from shared.proto import device_pb2`).
- **Frontend ([`frontend/Dockerfile`](../frontend/Dockerfile)):**
  - **Stage 1 (`node:22-alpine`):** Copies `package.json`, `package-lock.json`, runs `npm ci`, copies source (`index.html`, `vite.config.js`, `public/`, `src/`), and builds `/app/dist` (`npm run build`). No `localhost:8000` is baked into the production JS bundle.
  - **Stage 2 (`nginx:1.27-alpine`):** Replaces `/etc/nginx/conf.d/default.conf` with [`frontend/nginx.conf`](../frontend/nginx.conf) and copies `/app/dist` to `/usr/share/nginx/html`.
  - [`frontend/.dockerignore`](../frontend/.dockerignore) excludes host `node_modules`, `dist`, `.env*`, and logs from the `./frontend` build context.

---

## 3. Nginx Reverse Proxy ([`frontend/nginx.conf`](../frontend/nginx.conf))

- Listens on port `80`, serves static React assets from `/usr/share/nginx/html`.
- `location / { try_files $uri $uri/ /index.html; }` enables SPA client-side routing without redirect loops.
- `location /api/` and `location = /healthz` proxy directly to `http://controller:8000` (resolved via Docker embedded DNS on `wlan_mgmt_net`) preserving original request paths, setting `Host`, `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto`, with `proxy_intercept_errors off` so FastAPI JSON error responses pass straight through.

---

## 4. Environment Variable Handling

Root `.env` (created from [`.env.example`](../.env.example)) is used **only by Docker Compose for variable interpolation**—it is never copied into images or mounted blindly as a global `env_file`. Each service receives only its explicit environment variables:
- `controller`: `CONTROLLER_HOST`, `CONTROLLER_PORT`, `CONTROLLER_DATABASE_PATH`, `CONTROLLER_LOG_LEVEL`, `GRPC_TIMEOUT_SECONDS`, `DEVICE_GRPC_PORT`, `HEALTH_CHECK_INTERVAL_SECONDS`, `HEALTH_CHECK_FAILURE_THRESHOLD`, `CORS_ORIGINS`.
- `ap-01`–`ap-05`: `DEVICE_ID` (`AP_0X_DEVICE_ID`), `MANAGEMENT_IP` (`AP_0X_MANAGEMENT_IP`), `GRPC_PORT`, `DEVICE_DATABASE_PATH`, `LOG_LEVEL`, `GRPC_MAX_WORKERS`.
- `frontend`: No runtime environment variables (`environment: null`).

---

## 5. Operational Docker Compose Commands

```bash
# Validate Compose syntax & interpolation
docker compose config --quiet

# Build all images
docker compose build

# Rebuild an individual service (e.g., frontend or controller)
docker compose build frontend
docker compose build controller ap-01

# Start all 7 containers in detached mode
docker compose up -d

# Check container status and port mappings
docker compose ps

# View logs (all or individual service)
docker compose logs -f controller
docker compose logs --tail 50 ap-01 frontend

# Stop or restart containers (e.g., to test offline AP behavior)
docker compose stop ap-03
docker compose start ap-03
docker compose restart controller

# Stop and remove containers WITHOUT deleting persistent SQLite volumes
docker compose down
```

> **DATA LOSS WARNING:** Running `docker compose down -v` deletes `controller_data` and `device1_data`–`device5_data`, permanently erasing all registered devices, controller desired configurations, status history, and each AP's applied SQLite state. Never run `-v` unless resetting the lab intentionally.
