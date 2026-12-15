# syntax=docker/dockerfile:1
# Build from repository root so proto/, shared/, and scripts/ are accessible:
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
COPY scripts/generate_proto.sh /app/scripts/generate_proto.sh
COPY device/ /app/device/

RUN chmod +x /app/scripts/generate_proto.sh \
    && /app/scripts/generate_proto.sh \
    && mkdir -p /data

VOLUME ["/data"]

EXPOSE 50051

CMD ["python", "-m", "device.app.main"]
