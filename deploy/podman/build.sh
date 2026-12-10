#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE="${IMAGE:-localhost/arandanos-backend:latest}"

echo "Construyendo imagen OCI: ${IMAGE}"
podman build -t "${IMAGE}" -f "${ROOT_DIR}/Containerfile" "${ROOT_DIR}"
