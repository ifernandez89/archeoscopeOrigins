# ArcheoScope Origins

Backend científico de teledetección satelital y análisis subsuperficial recuperado y rehabilitado como repositorio independiente (separado del proyecto 3D posterior `ArcheoScope`).

Incluye una API FastAPI, integraciones con proveedores satelitales (Earth Engine, NASA Earthdata, Copernicus, Planetary Computer, OpenTopography), procesamiento SAR/GPR, detección de vacíos subsuperficiales y generación de mapas de anomalías.

> Esta recuperación es una base de trabajo para rehabilitación e investigación; no certifica la precisión científica de las inferencias ni confirma la existencia física de estructuras enterradas.

## Estructura

- `backend/`: API FastAPI, pipelines de análisis satelital/subsuperficial, conectores de datos, mapas de anomalías y pruebas unitarias.
- `backend/README.md`: guía detallada de instalación, configuración, perfil ML opcional y alcance conocido.

## Inicio rápido (Windows / PowerShell)

Requiere Python 3.11 o superior. Desde la raíz del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Iniciar el servidor FastAPI en `http://127.0.0.1:8003` (documentación Swagger en `/docs`):

```powershell
.\backend\start_backend.ps1
```

## Pruebas locales

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests
```

## Configuración y credenciales

- Las credenciales locales (como `DATABASE_URL` o claves de proveedores satelitales) deben colocarse en un archivo `.env` en la raíz del repositorio. `.env` está ignorado por Git y nunca se versiona.
- La API puede iniciar en modo limitado sin PostgreSQL ni credenciales satelitales externas para pruebas básicas (`/`, `/status/detailed`, `/docs`).
- Las dependencias opcionales de entrenamiento HRM/ML están separadas en `backend/requirements-ml.txt`.

## Licencia

Ver [LICENSE](LICENSE) (CC BY-NC 4.0 — © 2026 Ignacio Fernandez).
