# syntax=docker/dockerfile:1
# Build from repository root so proto/ and shared/ are accessible:
#   docker build -f controller/Dockerfile -t wlan-controller .

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    CONTROLLER_HOST=0.0.0.0 \
    CONTROLLER_PORT=8000 \
    CONTROLLER_DATABASE_PATH=/data/controller.db \
    GRPC_TIMEOUT_SECONDS=5 \
    CONTROLLER_LOG_LEVEL=INFO \
    DEVICE_GRPC_PORT=50051 \
    HEALTH_CHECK_INTERVAL_SECONDS=60 \
    HEALTH_CHECK_FAILURE_THRESHOLD=2 \
    CORS_ORIGINS=

WORKDIR /app

COPY controller/requirements.txt /app/controller/requirements.txt
RUN pip install --no-cache-dir -r /app/controller/requirements.txt

COPY proto/ /app/proto/
COPY shared/ /app/shared/
COPY controller/ /app/controller/

RUN mkdir -p /app/shared/proto \
    && TMP_INCLUDE_DIR="$(mktemp -d)" \
    && mkdir -p "${TMP_INCLUDE_DIR}/shared/proto" \
    && cp /app/proto/device.proto "${TMP_INCLUDE_DIR}/shared/proto/device.proto" \
    && python -m grpc_tools.protoc \
         -I"${TMP_INCLUDE_DIR}" \
         --python_out=/app \
         --grpc_python_out=/app \
         "${TMP_INCLUDE_DIR}/shared/proto/device.proto" \
    && rm -rf "${TMP_INCLUDE_DIR}" \
    && mkdir -p /data

VOLUME ["/data"]

EXPOSE 8000

CMD ["uvicorn", "controller.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
