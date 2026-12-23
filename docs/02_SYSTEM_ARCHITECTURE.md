# 02. System Architecture

## 1. High-Level Architecture

NetPilot follows a **modular monolith controller + distributed simulated device** pattern:

- **Controller (`controller/`):** A single FastAPI application structured into layered modules (API routes, Pydantic schemas, services, monitoring, repositories, and gRPC client). It is **not** a microservices architecture—all control-plane responsibilities live in one process and one SQLite database.
- **Simulated Devices (`device/`):** Five separate runtime containers (`ap-01` through `ap-05`), each independently running a gRPC server and its own isolated SQLite database.
- **Frontend (`frontend/`):** A React + Vite Single-Page Application (**SPA**) served by Nginx, communicating exclusively with the controller over same-origin HTTP/REST.

```mermaid
flowchart LR
    Browser["Web Browser"] -->|"HTTP :5173 (Static SPA + /api/* + /healthz)"| Nginx["Nginx Reverse Proxy (wlan-frontend :80)"]
    Nginx -->|"HTTP proxy_pass http://controller:8000"| Controller["FastAPI Controller (wlan-controller :8000)"]
    Controller <-->|"SQL read/write"| CtrlDB[("SQLite controller_data:/data/controller.db")]

    Controller -->|"gRPC :50051 (172.20.0.11)"| AP1["AP-01 Container (wlan-ap-01)"]
    Controller -->|"gRPC :50051 (172.20.0.12)"| AP2["AP-02 Container (wlan-ap-02)"]
    Controller -->|"gRPC :50051 (172.20.0.13)"| AP3["AP-03 Container (wlan-ap-03)"]
    Controller -->|"gRPC :50051 (172.20.0.14)"| AP4["AP-04 Container (wlan-ap-04)"]
    Controller -->|"gRPC :50051 (172.20.0.15)"| AP5["AP-05 Container (wlan-ap-05)"]

    AP1 <--> DB1[("device1_data:/data/device.db")]
    AP2 <--> DB2[("device2_data:/data/device.db")]
    AP3 <--> DB3[("device3_data:/data/device.db")]
    AP4 <--> DB4[("device4_data:/data/device.db")]
    AP5 <--> DB5[("device5_data:/data/device.db")]
```

---

## 2. Frontend-Controller-Device Communication Architecture

All cross-tier traffic enforces strict protocol separation:

```mermaid
flowchart TB
    subgraph BrowserTier["Browser Client"]
        UI["React Components & Pages"]
        Hook["useOverviewDashboard Hook"]
        API["controllerApi.js (fetch cache: no-store)"]
    end

    subgraph ProxyTier["Frontend Container (wlan-frontend)"]
        NGX["Nginx (/etc/nginx/conf.d/default.conf)"]
    end

    subgraph ControlTier["Controller Container (wlan-controller)"]
        REST["FastAPI Routes (/api/*, /healthz)"]
        SVC["DeviceService & ConfigurationService"]
        MON["HealthMonitorService (asyncio loop)"]
        GRPC_C["GrpcDeviceClient"]
    end

    subgraph DeviceTier["Simulated AP Container (wlan-ap-01..05)"]
        GRPC_S["DeviceGrpcServer + DeviceServiceGrpcServicer"]
        DEV_SVC["DeviceService"]
        DEV_REPO["SQLiteDeviceRepository"]
    end

    UI --> Hook --> API
    API -->|"Same-origin HTTP (production) or localhost:8000 (dev)"| NGX
    NGX -->|"GET / -> /usr/share/nginx/html/index.html"| BrowserTier
    NGX -->|"proxy_pass /api/ and /healthz"| REST
    REST --> SVC
    MON -->|"Echo every 60s + resynchronize"| GRPC_C
    SVC -->|"GetDeviceInfo / GetConfiguration / ApplyConfiguration"| GRPC_C
    GRPC_C -->|"HTTP/2 + Protobuf (deadline 5s)"| GRPC_S --> DEV_SVC --> DEV_REPO
```

- **Production Same-Origin Routing:** In Vite production builds (`import.meta.env.PROD === true`), `getApiBaseUrl()` in [`controllerApi.js`](../frontend/src/services/controllerApi.js) evaluates to `""` so requests hit `/api/...` and `/healthz` on port `5173`. Nginx forwards them to `http://controller:8000` over Docker DNS without exposing internal container hostnames to the browser.
- **Local Development Routing:** In `vite dev` / `vite preview`, [`vite.config.js`](../frontend/vite.config.js) proxies `/api` and `/healthz` to `http://localhost:8000`, and `resolveApiBaseUrl()` falls back to `http://localhost:8000` (supported by FastAPI `CORSMiddleware` using `CORS_ORIGINS`).

---

## 3. Container Deployment Architecture (`wlan_mgmt_net`)

All seven containers attach to a single user-defined Docker bridge network (`wlan_mgmt_net`, subnet `172.20.0.0/24`, gateway `172.20.0.1`) defined in [`docker-compose.yml`](../docker-compose.yml):

```mermaid
flowchart TB
    Host["Docker Host"] -->|"Port 5173 -> 80"| FE["wlan-frontend (nginx:1.27-alpine, dynamic IP)"]
    Host -->|"Port 8000 -> 8000"| CTRL["wlan-controller (172.20.0.2)"]

    subgraph Net["Docker Bridge Network: wlan_mgmt_net (172.20.0.0/24)"]
        FE
        CTRL
        AP1["wlan-ap-01 (172.20.0.11:50051)"]
        AP2["wlan-ap-02 (172.20.0.12:50051)"]
        AP3["wlan-ap-03 (172.20.0.13:50051)"]
        AP4["wlan-ap-04 (172.20.0.14:50051)"]
        AP5["wlan-ap-05 (172.20.0.15:50051)"]
    end

    CTRL --- V0[("controller_data:/data")]
    AP1 --- V1[("device1_data:/data")]
    AP2 --- V2[("device2_data:/data")]
    AP3 --- V3[("device3_data:/data")]
    AP4 --- V4[("device4_data:/data")]
    AP5 --- V5[("device5_data:/data")]
```

---

## 4. Internal Controller Service Architecture

Inside [`controller/app/`](../controller/app), responsibilities are strictly layered so routes never execute raw SQL or gRPC directly:

```mermaid
flowchart TB
    Main["main.py (create_app, lifespan, exception handlers)"]
    Routes["api/routes/ (devices.py, configurations.py, summary.py)"]
    Deps["api/dependencies.py (DI & DTO mappers)"]
    Schemas["schemas/ (Pydantic v2 request/response models)"]
    DevSvc["services/device_service.py"]
    CfgSvc["services/configuration_service.py"]
    Monitor["monitoring/health_monitor.py"]
    DevRepo["repositories/device_repository.py"]
    CfgRepo["repositories/configuration_repository.py"]
    DB["core/database.py (ControllerDatabase + RLock)"]
    GrpcClient["grpc/device_client.py (GrpcDeviceClient)"]
    Models["models/controller.py (dataclasses & constants)"]

    Main --> Routes
    Main --> Monitor
    Routes --> Deps
    Routes --> Schemas
    Deps --> DevSvc
    Deps --> CfgSvc
    Monitor --> DevRepo
    Monitor --> CfgSvc
    Monitor --> GrpcClient
    DevSvc --> DevRepo
    DevSvc --> GrpcClient
    CfgSvc --> DevRepo
    CfgSvc --> CfgRepo
    CfgSvc --> GrpcClient
    DevRepo --> DB
    CfgRepo --> DB
    DevRepo --> Models
    CfgRepo --> Models
    DevSvc --> Models
    CfgSvc --> Models
```

---

## 5. Technology Rationale & Design Boundaries

| Choice | Why Used in NetPilot |
|---|---|
| **REST + JSON (FastAPI)** | Ideal for browser/SPA clients, OpenAPI/Swagger interactive docs (`/docs`), and strict Pydantic request validation (`422` errors). |
| **gRPC + Protocol Buffers** | Strongly typed binary contract (`proto/device.proto`) with explicit `optional` `HasField()` field presence to distinguish SQL `NULL` from `0` or `""`. |
| **SQLite + Docker Volumes** | Zero external database server required; each container owns an independent ACID database backed by named volumes (`controller_data`, `device1_data`–`device5_data`). |
| **Docker & Nginx** | Isolates each simulated AP onto its own static management IP (`172.20.0.11`–`172.20.0.15`), while Nginx eliminates production CORS issues via same-origin proxying. |

### Actual Implementation vs. Architectural Assumptions
- **Verified actual behavior:** Controller uses short-lived `grpc.insecure_channel(target)` context managers per RPC rather than persistent connection pools; `HealthMonitorService` uses `asyncio.to_thread()` around synchronous gRPC/SQLite calls; controller and device codebases each keep their own `core/exceptions.py` and `core/logging.py` so Docker images build independently without cross-importing `controller` ↔ `device`.
- **No direct device REST API:** Simulated devices run `device.app.main` (gRPC only); `fastapi`/`uvicorn`/`pydantic` were intentionally removed from `device/requirements.txt` during cleanup.
