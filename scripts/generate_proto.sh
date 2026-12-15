#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROTO_SOURCE="${PROJECT_ROOT}/proto/device.proto"
OUTPUT_DIR="${PROJECT_ROOT}/shared/proto"

if [[ ! -f "${PROTO_SOURCE}" ]]; then
  echo "Error: Proto file not found at ${PROTO_SOURCE}" >&2
  exit 1
fi

if [[ -n "${PYTHON_BIN:-}" ]]; then
  PYTHON_CMD="${PYTHON_BIN}"
elif [[ -x "${PROJECT_ROOT}/.venv/bin/python" ]]; then
  PYTHON_CMD="${PROJECT_ROOT}/.venv/bin/python"
else
  PYTHON_CMD="python3"
fi

mkdir -p "${OUTPUT_DIR}"

# Stage proto under shared/proto/ in a temp include root so protoc natively
# generates package-qualified imports (from shared.proto import device_pb2)
# without modifying generated files or moving proto/device.proto.
TMP_INCLUDE_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_INCLUDE_DIR}"' EXIT

mkdir -p "${TMP_INCLUDE_DIR}/shared/proto"
cp "${PROTO_SOURCE}" "${TMP_INCLUDE_DIR}/shared/proto/device.proto"

"${PYTHON_CMD}" -m grpc_tools.protoc \
  -I"${TMP_INCLUDE_DIR}" \
  --python_out="${PROJECT_ROOT}" \
  --grpc_python_out="${PROJECT_ROOT}" \
  "${TMP_INCLUDE_DIR}/shared/proto/device.proto"

echo "Generated Python gRPC modules in ${OUTPUT_DIR}:"
ls -1 "${OUTPUT_DIR}/device_pb2.py" "${OUTPUT_DIR}/device_pb2_grpc.py"
