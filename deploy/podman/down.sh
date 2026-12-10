#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Deteniendo pod arandanos-calidad (conservando volúmenes persistentes)..."
if [ -f "${DIR}/secret.yaml" ]; then
  podman kube down <(awk 'FNR==1 && NR!=1 {print "---"} {print}' "${DIR}/secret.yaml" "${DIR}/pvc.yaml" "${DIR}/pod.yaml")
else
  podman kube down <(awk 'FNR==1 && NR!=1 {print "---"} {print}' "${DIR}/pvc.yaml" "${DIR}/pod.yaml")
fi
