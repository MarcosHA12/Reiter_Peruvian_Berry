# Guía de Contenerización y Despliegue (`arandanos-calidad`)

## 1. Requisitos previos

- **Podman** `>= 4.x` (probado en Podman `5.8.10` rootless).
- `curl` (opcional, para `status.sh`).
- Para migración a **k3s**: clúster k3s operativo con `local-path` StorageClass y Traefik Ingress Controller (incluidos por defecto en k3s).
- Archivo del modelo entrenado en `backend/models/best.pt` (no incluido en Git ni en la imagen OCI).

## 2. Estructura de directorios

```text
arandanos-calidad/
├── .containerignore
├── Containerfile
└── deploy/
    ├── README.md
    ├── podman/
    │   ├── README.md
    │   ├── build.sh
    │   ├── init-volumes.sh
    │   ├── up.sh
    │   ├── down.sh
    │   ├── status.sh
    │   ├── logs.sh
    │   ├── configmap.yaml
    │   ├── secret.yaml.example
    │   ├── pvc.yaml
    │   └── pod.yaml
    └── k3s/
        ├── namespace.yaml
        ├── configmap.yaml
        ├── secret.yaml.example
        ├── pvc.yaml
        ├── deployment.yaml
        ├── service.yaml
        └── ingress.yaml
```

## 3. Construcción de la imagen

La imagen usa multi-stage build sobre `python:3.12-slim-bookworm`, instala **PyTorch y torchvision CPU-only** desde `https://download.pytorch.org/whl/cpu` y ejecuta `uvicorn` como usuario no-root (`appuser`, UID/GID `1000`) con `--workers 1`.

```bash
./deploy/podman/build.sh
```

## 4. Preparación de volúmenes y datos existentes

El script `init-volumes.sh` crea los volúmenes `arandanos-data`, `arandanos-uploads` y `arandanos-models`, copia sin sobrescribir `backend/data/inspections.db`, `backend/data/secret.key`, `backend/uploads/` y `backend/models/best.pt`, y ajusta permisos `1000:1000`:

```bash
./deploy/podman/init-volumes.sh
```

## 5. Despliegue con Podman

```bash
cp deploy/podman/secret.yaml.example deploy/podman/secret.yaml
./deploy/podman/up.sh
```

Acceso:
- Dashboard web: `http://localhost:8000/`
- Salud: `http://localhost:8000/health`
- Documentación OpenAPI: `http://localhost:8000/docs`
- App móvil Flutter: configurar URL `http://<IP-DEL-SERVIDOR>:8000` (o `http://localhost:8000` con `adb reverse tcp:8000 tcp:8000`).

## 6. Despliegue en k3s (validado)

> **Importante:** Nunca ejecutes Podman y k3s simultáneamente contra los mismos datos, ya que SQLite y el estado en memoria requieren una sola instancia activa. Detén Podman antes con `./deploy/podman/down.sh`.

1. Importa la imagen OCI en el namespace `k8s.io` de `containerd` (o publícala en un registry y actualiza `image:` en `deploy/k3s/deployment.yaml`):
   ```bash
   podman save localhost/arandanos-backend:latest | sudo /usr/local/bin/k3s ctr -n k8s.io images import -
   ```
2. Configura `deploy/k3s/secret.yaml` desde `secret.yaml.example` y revisa `deploy/k3s/ingress.yaml` (por defecto responde en la IP del nodo vía Traefik; `host` y `tls` quedan comentados para producción).
3. Aplica los manifiestos:
   ```bash
   kubectl apply -f deploy/k3s/namespace.yaml
   kubectl apply -f deploy/k3s/configmap.yaml
   kubectl apply -f deploy/k3s/secret.yaml
   kubectl apply -f deploy/k3s/pvc.yaml
   kubectl apply -f deploy/k3s/deployment.yaml
   kubectl apply -f deploy/k3s/service.yaml
   kubectl apply -f deploy/k3s/ingress.yaml
   ```
4. **Acceso vía Traefik:** En el clúster local (`ms-dos`), Traefik expone el Ingress en `http://172.27.45.47/` (puerto `80:30622/TCP`, `443:32013/TCP`).
5. **Reversión a Podman:** Los volúmenes originales de Podman (`arandanos-data`, `arandanos-uploads`, `arandanos-models`) se conservan intactos; para revertir, retira el `Deployment`/`Service`/`Ingress` en k3s (`kubectl delete -f deploy/k3s/ingress.yaml -f deploy/k3s/service.yaml -f deploy/k3s/deployment.yaml`) y ejecuta `./deploy/podman/up.sh`.

## 7. Variables de configuración

| Variable | Origen | Valor por defecto | Uso |
|---|---|---|---|
| `TZ` | ConfigMap | `America/Lima` | Zona horaria local del contenedor y reportes Excel |
| `MODEL_PATH` | ConfigMap | `models/best.pt` | Ruta al modelo YOLO (relativa a `/app`) |
| `CONF_THRESHOLD` | ConfigMap | `0.35` | Umbral de confianza de detección |
| `IOU_THRESHOLD` | ConfigMap | `0.7` | Umbral IoU configurado en `detector.py` |
| `IMG_SIZE` | ConfigMap | `640` | Resolución de inferencia YOLO |
| `ADMIN_USER` | ConfigMap | `admin` | Usuario administrador inicial (solo si `users` está vacía) |
| `ADMIN_PASSWORD` | Secret | *(opcional)* | Contraseña inicial si `users` está vacía |
| `REITER_DASHBOARD_TOKEN` | Secret | `""` | Bearer token para `/api/integration/reiter/*` |

## 8. Solución de problemas habituales

- **Error de permisos en `/app/data` o `/app/uploads`:** Ejecuta `./deploy/podman/init-volumes.sh` para asegurar `chown -R 1000:1000`.
- **Error `No se encontró el modelo 'models/best.pt'` en `/api/detect`:** Verifica que `backend/models/best.pt` exista y ejecuta `./deploy/podman/init-volumes.sh`.
- **Integración Reiter devuelve `401`:** `REITER_DASHBOARD_TOKEN` está vacío o no coincide con el header `Authorization: Bearer <token>`.
- **Múltiples workers/réplicas bloquean SQLite:** Mantener siempre `--workers 1`, `replicas: 1` y `strategy: Recreate`.
