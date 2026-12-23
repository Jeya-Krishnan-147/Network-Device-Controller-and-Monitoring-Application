# 13. Installation and Developer Setup

## 1. Prerequisites

- **Git**
- **Docker** & **Docker Compose** (v2+, `docker compose` CLI)
- **Python 3.13** (for local backend/device development and running `pytest`)
- **Node.js `>= 22.12.0`** (or `^20.19.0`, required by Vite 8) & **npm** (for local frontend development, linting, and tests)

---

## 2. Clone & Environment Setup

### macOS / Linux (`bash` / `zsh`)
```bash
git clone <repository-url>
cd project-WLAN
cp .env.example .env
```

### Windows (PowerShell)
```powershell
git clone <repository-url>
cd project-WLAN
Copy-Item .env.example .env
```

Inspect `.env` and adjust ports, intervals, or `CORS_ORIGINS` if needed. Never commit `.env` to Git (excluded by `.gitignore` and `.dockerignore`).

---

## 3. Recommended Startup: Full Stack via Docker Compose

```bash
docker compose up -d --build
docker compose ps
```

- **Frontend Dashboard:** `http://localhost:5173`
- **FastAPI Controller Swagger UI:** `http://localhost:8000/docs`
- **Controller Health Check:** `http://localhost:8000/healthz` (and `http://localhost:5173/healthz` through Nginx)

---

## 4. Local Python Environment (Running Tests or Controller/Device Locally)

### macOS / Linux
```bash
python3 -m venv .venv
.venv/bin/pip install -r controller/requirements.txt

# Generate local Python Protobuf stubs into shared/proto/ (required outside Docker)
TMP_INC="$(mktemp -d)" && mkdir -p "${TMP_INC}/shared/proto" \
  && cp proto/device.proto "${TMP_INC}/shared/proto/device.proto" \
  && .venv/bin/python -m grpc_tools.protoc -I"${TMP_INC}" --python_out=. --grpc_python_out=. "${TMP_INC}/shared/proto/device.proto" \
  && rm -rf "${TMP_INC}"

# Run all 68 backend, device & contract tests
.venv/bin/pytest -v
```

### Windows (PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\pip install -r controller\requirements.txt

$tmp = New-Item -ItemType Directory -Path ([System.IO.Path]::Combine([System.IO.Path]::GetTempPath(), [System.Guid]::NewGuid().ToString()))
New-Item -ItemType Directory -Force -Path "$tmp\shared\proto" | Out-Null
Copy-Item proto\device.proto "$tmp\shared\proto\device.proto"
.venv\Scripts\python -m grpc_tools.protoc -I"$tmp" --python_out=. --grpc_python_out=. "$tmp\shared\proto\device.proto"
Remove-Item -Recurse -Force $tmp

.venv\Scripts\pytest -v
```

---

## 5. Local Frontend Development (`vite dev`)

```bash
cd frontend
npm ci
npm run lint
npm test
npm run dev
```

Vite starts on `http://localhost:5173` and proxies `/api` and `/healthz` to `http://localhost:8000` (configured in [`frontend/vite.config.js`](../frontend/vite.config.js)). Ensure the controller is running (e.g., `docker compose up -d controller ap-01 ap-02 ap-03 ap-04 ap-05`) and `.env` includes `CORS_ORIGINS=http://localhost:5173` if calling port `8000` directly.

---

## 6. Rebuilding Individual Services

```bash
# Rebuild frontend container after React/Nginx edits
docker compose up -d --build frontend

# Rebuild controller or AP device containers after Python/proto edits
docker compose up -d --build controller ap-01 ap-02 ap-03 ap-04 ap-05
```

---

## 7. Common Setup Problems

- **Missing `shared.proto` `device_pb2` import locally:** Regenerate stubs using the `grpc_tools.protoc` staging command in Section 4 (they are gitignored).
- **`CORS_ORIGINS` error on controller startup:** Wildcard `'*'` is rejected by `ControllerConfig`. Set explicit origins such as `CORS_ORIGINS=http://localhost:5173`.
- **Vite build warning/failure on older Node:** Ensure Node.js `>= 20.19.0` or `>= 22.12.0` (`node -v`).
- **Port `5173` conflict between local `npm run dev` and `wlan-frontend` container:** Stop the `frontend` container (`docker compose stop frontend`) before running `npm run dev`, or run `npm run dev -- --port 5174`.
