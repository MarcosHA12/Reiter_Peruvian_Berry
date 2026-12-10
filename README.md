# 🫐 Inspección de calidad y condición de arándano cosechado (YOLO)

App móvil (Android/iOS) + servidor que detecta con **YOLO Ultralytics** si cada arándano está
**sano (verde)** o **dañado (rojo)**, registra inspecciones en **SQLite**, genera reportes Excel/CSV y muestra resultados en un **dashboard web** autocontenido.

```text
arandanos-calidad/
├── Containerfile       Imagen OCI multi-stage (Python 3.12 + PyTorch CPU)
├── .containerignore    Exclusiones de build (datos locales, .venv, mobile, modelos)
├── backend/            FastAPI + Uvicorn + YOLO + SQLite + dashboard + integración Reiter
├── deploy/             Manifiestos y scripts para Podman (operativo) y k3s (preparado)
└── mobile/             App cliente Flutter (Android + iOS, no contenerizada)
```

## Arquitectura general

- **Servicio contenerizado único (`arandanos-backend`):** un solo contenedor OCI ejecuta FastAPI y Uvicorn (`--workers 1` en el puerto `8000`) sirviendo la API REST (`/api/*`), el dashboard web (`/`), las imágenes protegidas por firma HMAC (`/uploads/*`), el motor de inferencia YOLO en CPU y los endpoints de integración (`/api/integration/reiter/*`).
- **Cliente externo (`mobile/`):** aplicación Flutter que consume la API por HTTP/HTTPS; no forma parte del despliegue en contenedores.
- **Persistencia externa:** los datos vivos (`inspections.db`, `secret.key`), las imágenes (`uploads/`) y los pesos del modelo (`best.pt`) residen en volúmenes fuera del ciclo de vida del contenedor.

## Clases (fase actual)
| Clase | Color | Regla de etiquetado |
|---|---|---|
| `arandano_sano` | Verde | Fruta sin ningún defecto |
| `arandano_danado` | Rojo | Fruta con cualquier defecto de calidad o condición del póster |

Un cuadro por fruta; ante la duda, no etiquetar. **No** marcar "bajo calibre" como dañado
(requiere medir con referencia de tamaño). El código ya soporta las clases por tipo de defecto
(ver `backend/app/detector.py` y `backend/dataset/GUIA_ETIQUETADO.md`) para una fase futura.

## 1. Entrenar el modelo (obligatorio: el proyecto NO incluye modelo en Git)
1. Etiqueta en Roboflow (2 clases; Train y Valid con ambas) y exporta en formato **YOLOv11**.
2. Sigue `backend/colab/entrenar_colab.py` en Google Colab (GPU T4), celda por celda.
3. Revisa `results.png` (pérdidas estables, mAP50 en alza) y descarga `best.pt`.
4. Cópialo a `backend/models/best.pt`.

## 2. Despliegue contenerizado con Podman (implementado y validado)

### Requisitos previos
- **Podman** `>= 4.x` (validado en Podman `5.8.10` rootless).
- Archivo del modelo entrenado en `backend/models/best.pt`.
- `curl` (opcional, usado por `status.sh`).

### Construcción, volúmenes y ejecución
```bash
# 1. Construir la imagen OCI (Python 3.12-slim-bookworm + PyTorch CPU-only)
./deploy/podman/build.sh

# 2. Inicializar volúmenes persistentes (conserva data/, uploads/ y best.pt sin sobrescribir)
./deploy/podman/init-volumes.sh

# 3. Configurar secretos (obligatorio la primera vez; no subir secret.yaml a Git)
cp deploy/podman/secret.yaml.example deploy/podman/secret.yaml
# Edita ADMIN_PASSWORD y REITER_DASHBOARD_TOKEN en deploy/podman/secret.yaml

# 4. Iniciar el pod con podman kube play
./deploy/podman/up.sh
```

Operación habitual:
- Estado del pod, contenedores, volúmenes y `/health`: `./deploy/podman/status.sh`
- Registros en tiempo real: `./deploy/podman/logs.sh`
- Detener conservando los volúmenes persistentes: `./deploy/podman/down.sh`

### Acceso al sistema
- Dashboard web: `http://localhost:8000/`
- Salud: `http://localhost:8000/health` (debe responder `{"status":"ok","model":"local:models/best.pt"}`)
- Documentación OpenAPI: `http://localhost:8000/docs`

### Persistencia y volúmenes
| Volumen Podman | Ruta en contenedor | Contenido y comportamiento |
|---|---|---|
| `arandanos-data` | `/app/data` | `inspections.db` (SQLite) y `secret.key` (firma HMAC de URLs); lectura/escritura (`rw`). |
| `arandanos-uploads` | `/app/uploads` | Imágenes `original/` y `annotated/`; lectura/escritura (`rw`). |
| `arandanos-models` | `/app/models` | `best.pt`; montado en **solo lectura (`ro`)**. |

### Variables de entorno y consideraciones operativas
Las variables no sensibles se definen en `deploy/podman/configmap.yaml` (y `deploy/k3s/configmap.yaml`) y los secretos en `secret.yaml`:
- `TZ` (`America/Lima`), `MODEL_PATH` (`models/best.pt`), `CONF_THRESHOLD` (`0.35`), `IOU_THRESHOLD` (`0.7`), `IMG_SIZE` (`640`), `ADMIN_USER` (`admin`).
- `ADMIN_PASSWORD` (solo se aplica si la tabla `users` está vacía) y `REITER_DASHBOARD_TOKEN` (Bearer token para `/api/integration/reiter/*`).

> **Advertencias técnicas:**
> - **Ejecución CPU-only:** la imagen excluye CUDA para reducir tamaño y dependencias; la inferencia corre en CPU.
> - **Concurrencia restringida (`--workers 1`, `replicas: 1`):** SQLite, el limitador de intentos de login en memoria y el modelo singleton de YOLO requieren un único proceso y una sola réplica.
> - **Modelo externo en solo lectura:** `best.pt` no se embebe en la imagen; si falta en el volumen, `/health` responderá `200` pero `/api/detect` fallará en la primera inferencia.

Para detalles completos de operación, migración y solución de problemas, consulta [deploy/README.md](deploy/README.md) y [deploy/podman/README.md](deploy/podman/README.md).

## 3. Preparación para k3s (pendiente de prueba en clúster)

Los manifiestos en `deploy/k3s/` (`namespace.yaml`, `configmap.yaml`, `secret.yaml.example`, `pvc.yaml`, `deployment.yaml`, `service.yaml`, `ingress.yaml`) están preparados y validados sintácticamente para reutilizar la misma imagen OCI con:
- `Deployment` con `replicas: 1`, `strategy: Recreate` y `securityContext` no-root (`UID/GID/fsGroup 1000`).
- `PersistentVolumeClaim` (`ReadWriteOnce`, `storageClassName: local-path`).
- `Service` `ClusterIP` e `Ingress` compatible con Traefik (host y TLS configurables).

Esta configuración está lista para migrar, pero aún **no ha sido desplegada ni probada en un clúster k3s real**. Los pasos de migración se detallan en [deploy/README.md](deploy/README.md).

## 4. Ejecución local sin contenedor (Windows / PowerShell)
```powershell
cd backend
.\iniciar_servidor.ps1
```
La primera vez crea el entorno e instala dependencias (varios minutos, descarga PyTorch).
Manual: `py -3.12 -m venv .venv` → `.\.venv\Scripts\Activate.ps1` → `pip install -r requirements.txt`
→ `uvicorn app.main:app --host 0.0.0.0 --port 8000`. Usa Python 3.10–3.12 (no 3.13+).

- Salud: http://localhost:8000/health (debe decir `local:models/best.pt`)
- Dashboard: http://localhost:8000 · API: http://localhost:8000/docs
- Opcionales antes de arrancar: `$env:CONF_THRESHOLD="0.35"`, `$env:IMG_SIZE="640"`, `$env:MODEL_PATH="models/best.pt"`.

## 5. App móvil (Flutter)
```powershell
cd mobile
flutter create --platforms=android,ios --org com.reiter --project-name arandanos_plagas .
flutter pub get
```
`flutter create .` no pisa `lib/` ni `pubspec.yaml`. Después, los permisos:

**Android** – `android/app/src/main/AndroidManifest.xml`:
- antes de `<application`: `<uses-permission android:name="android.permission.INTERNET"/>`
- dentro de `<application`: `android:usesCleartextTraffic="true"` (solo desarrollo; en producción usar HTTPS)

**iOS** (Mac + Xcode) – `ios/Runner/Info.plist`, dentro del `<dict>`:
```xml
<key>NSCameraUsageDescription</key><string>Se usa la cámara para fotografiar fruta.</string>
<key>NSPhotoLibraryUsageDescription</key><string>Se usa la galería para analizar fotos.</string>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsArbitraryLoads</key><true/></dict>
```
Si el build falla por el NDK: instalar `ndk;28.2.13676358` desde Android Studio (SDK Manager > SDK Tools).
Ejecutar: `flutter run`. Si ya tienes tu carpeta `mobile` con `android/` e `ios/` funcionando, solo copia `lib/`.

## 6. Conectar celular y servidor (Ajustes de la app → *Guardar y probar*)
- **USB:** `adb reverse tcp:8000 tcp:8000` (adb en `%LOCALAPPDATA%\Android\Sdk\platform-tools\`) y URL `http://localhost:8000`.
- **Wi-Fi:** `http://IP-DE-LA-LAPTOP:8000` (`ipconfig` → IPv4). Misma red, perfil **privado**, y puerto abierto
  (PowerShell admin): `New-NetFirewallRule -DisplayName "API 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow`.
  Redes de instituciones suelen aislar dispositivos: usar hotspot del celular o USB.
- **Emulador Android:** `http://10.0.2.2:8000`.

## Limitaciones conocidas
- Sin modelo entrenado no hay detección; la calidad depende de fotos y etiquetas (≥150 cuadros por clase para prototipo).
- Captura recomendada: fondo liso mate, luz difusa constante, frutas separadas, objeto de referencia de tamaño.
- Sin HTTPS nativo en Uvicorn: en exposición externa o internet debe servirse detrás de TLS (ej. Traefik Ingress en k3s).
- Ultralytics YOLO usa licencia AGPL-3.0: para uso comercial cerrado revisar la licencia empresarial.
- No define aprobación/rechazo de lote: depende de las especificaciones de Reiter.
- El dashboard cuenta todo `arandano_danado` como "condición/dañado" hasta separar clases por defecto.

## Próximos pasos
Más fotos de campo y reentrenar · separar clases por defecto · medir calibre por geometría ·
HTTPS + despliegue en clúster k3s · reportes por lote.
