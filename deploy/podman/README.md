# Despliegue con Podman (`podman kube play`)

## Uso rápido

```bash
# 1. Construir imagen OCI (Python 3.12 + PyTorch CPU)
./deploy/podman/build.sh

# 2. Crear volúmenes e importar datos existentes (inspections.db, secret.key, uploads/, best.pt)
./deploy/podman/init-volumes.sh

# 3. Configurar secretos (una sola vez)
cp deploy/podman/secret.yaml.example deploy/podman/secret.yaml
# Edita deploy/podman/secret.yaml según tus credenciales

# 4. Iniciar pod
./deploy/podman/up.sh

# 5. Consultar estado y logs
./deploy/podman/status.sh
./deploy/podman/logs.sh

# 6. Detener pod (los volúmenes persistentes se conservan)
./deploy/podman/down.sh
```

## Notas específicas de `podman kube play`

- `podman kube play` no implementa `Service` ni `Ingress` de Kubernetes; por ello `pod.yaml` expone el puerto `8000` mediante `hostPort: 8000`.
- Los `PersistentVolumeClaim` en `pvc.yaml` se mapean a volúmenes nombrados de Podman (`arandanos-data`, `arandanos-uploads`, `arandanos-models`).
- En Podman rootless, `init-volumes.sh` asigna `UID/GID 1000:1000` dentro del namespace de usuario para coincidir con el usuario `appuser` (`1000:1000`) del contenedor.
- Si el host tiene SELinux en modo `enforcing`, añade `seLinuxOptions` o monta con contexto compatible en `pod.yaml`.
