# syntax=docker/dockerfile:1
# Build from repository root so proto/ and shared/ are accessible:
#   docker build -f device/Dockerfile -t wlan-device .

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    GRPC_PORT=50051 \
    DEVICE_DATABASE_PATH=/data/device.db

WORKDIR /app

COPY device/requirements.txt /app/device/requirements.txt
RUN pip install --no-cache-dir -r /app/device/requirements.txt

COPY proto/ /app/proto/
COPY shared/ /app/shared/
COPY device/ /app/device/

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

EXPOSE 50051

CMD ["python", "-m", "device.app.main"]
