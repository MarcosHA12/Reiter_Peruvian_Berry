#!/usr/bin/env bash
set -euo pipefail

echo "=== Estado del Pod ==="
podman pod ps --filter name=arandanos-calidad

echo ""
echo "=== Contenedores ==="
podman ps -a --filter pod=arandanos-calidad

echo ""
echo "=== Volúmenes ==="
podman volume ls --filter name=arandanos-

echo ""
echo "=== Healthcheck HTTP ==="
if command -v curl >/dev/null 2>&1; then
  curl -fsS http://localhost:8000/health || echo "Endpoint /health no disponible"
  echo ""
fi
