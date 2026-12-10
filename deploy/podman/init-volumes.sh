#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE="${IMAGE:-localhost/arandanos-backend:latest}"

for vol in arandanos-data arandanos-uploads arandanos-models; do
  if ! podman volume exists "${vol}"; then
    echo "Creando volumen ${vol}..."
    podman volume create "${vol}" >/dev/null
  else
    echo "Volumen ${vol} ya existe."
  fi
done

echo "Inicializando /app/data (conservando datos existentes)..."
podman run --rm --user 0:0 \
  -v "${ROOT_DIR}/backend/data:/src:ro" \
  -v "arandanos-data:/dst" \
  "${IMAGE}" sh -c '
    for f in inspections.db secret.key; do
      if [ -f "/src/$f" ] && [ ! -e "/dst/$f" ]; then
        cp -p "/src/$f" "/dst/$f"
        echo "  Copiado $f"
      elif [ -e "/dst/$f" ]; then
        echo "  Se conserva /dst/$f existente"
      fi
    done
    chown -R 1000:1000 /dst
  '

echo "Inicializando /app/uploads (conservando imágenes existentes)..."
podman run --rm --user 0:0 \
  -v "${ROOT_DIR}/backend/uploads:/src:ro" \
  -v "arandanos-uploads:/dst" \
  "${IMAGE}" sh -c '
    mkdir -p /dst/original /dst/annotated
    for sub in original annotated; do
      if [ -d "/src/$sub" ]; then
        for file in "/src/$sub"/*; do
          [ -e "$file" ] || continue
          base="$(basename "$file")"
          if [ ! -e "/dst/$sub/$base" ]; then
            cp -p "$file" "/dst/$sub/$base"
          fi
        done
      fi
    done
    chown -R 1000:1000 /dst
  '

echo "Inicializando /app/models (best.pt)..."
if [ -f "${ROOT_DIR}/backend/models/best.pt" ]; then
  podman run --rm --user 0:0 \
    -v "${ROOT_DIR}/backend/models/best.pt:/src/best.pt:ro" \
    -v "arandanos-models:/dst" \
    "${IMAGE}" sh -c '
      if [ ! -e "/dst/best.pt" ]; then
        cp -p /src/best.pt /dst/best.pt
        echo "  Copiado best.pt"
      else
        echo "  Se conserva /dst/best.pt existente"
      fi
      chown -R 1000:1000 /dst
    '
else
  echo "AVISO: No se encontró backend/models/best.pt. Colócalo en el volumen arandanos-models antes de inferir."
fi

echo "Volúmenes listos."
