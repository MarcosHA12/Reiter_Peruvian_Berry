#!/usr/bin/env bash
set -euo pipefail

exec podman logs -f "${@}" arandanos-calidad-backend
