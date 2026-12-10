#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ ! -f "${DIR}/secret.yaml" ]; then
  echo "ERROR: Falta ${DIR}/secret.yaml."
  echo "Crea uno a partir de la plantilla:"
  echo "  cp ${DIR}/secret.yaml.example ${DIR}/secret.yaml"
  exit 1
fi

echo "Desplegando pod arandanos-calidad con podman kube play..."
podman kube play \
  --configmap "${DIR}/configmap.yaml" \
  <(awk 'FNR==1 && NR!=1 {print "---"} {print}' "${DIR}/secret.yaml" "${DIR}/pvc.yaml" "${DIR}/pod.yaml")
