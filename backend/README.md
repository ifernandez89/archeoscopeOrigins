# ArcheoScope Origins API (backend Python)

Backend científico histórico de teledetección satelital y análisis subsuperficial recuperado y rehabilitado como núcleo independiente de `archeoscopeOrigins`.

Incluye una API FastAPI con 36 rutas, integraciones de sensores remotos, tomografía inferencial territorial (TIMT) y generación de mapas de anomalías. Esta restauración es una base para investigación; no certifica la precisión científica de las inferencias ni confirma la existencia física de estructuras enterradas.

## Requisitos e instalación en Windows

Se requiere Python 3.11 o superior. Desde la raíz del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Iniciar la API:

```powershell
.\backend\start_backend.ps1
# o vía Bun:
bun run api:dev
```

La API escucha en `http://127.0.0.1:8003` y la documentación Swagger/OpenAPI está en `/docs`. El script usa exclusivamente `.venv` y no instala paquetes globales.

### Perfil ML / HRM opcional

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-ml.txt
```

TensorFlow 2.15 (del manifiesto histórico) no dispone de wheel nativo para Windows; las funciones experimentales que lo requieran deben ejecutarse en WSL/Linux. Sin `torch`, el router experimental `/world` (HRM-World) se omite sin afectar los endpoints satelitales ni TIMT.

## Configuración, credenciales y base de datos (`archeoscopeorigins_bd`)

- La API puede iniciar y **escanear coordenadas con datos satelitales reales sin base de datos**, leyendo las credenciales directamente desde `.env` mediante `CredentialsManager.get_credential_or_env()` (`OPENTOPOGRAPHY_API_KEY`, `EARTHDATA_USERNAME`/`EARTHDATA_PASSWORD`, `COPERNICUS_MARINE_*`, `CDS_API_KEY`).
- Microsoft Planetary Computer (`Sentinel-2`, `Sentinel-1 SAR`, `Landsat-9`) requiere el paquete `planetary-computer` (incluido en `backend/requirements.txt`) y no necesita API key.
- Para persistir análisis (`/api/scientific/analyses/*`), sitios y candidatos (`/api/scientific/sites/*`) o credenciales encriptadas en `api_credentials`, configurá `DATABASE_URL` apuntando a `archeoscopeorigins_bd` en `.env` y ejecutá:

```powershell
bun run db:setup
```

- Cuando PostgreSQL no está disponible, `CredentialsManager` y los pools usan timeout corto y backoff temporal para evitar bloqueos al iniciar.
- Si `EARTHDATA_USERNAME` y `EARTHDATA_PASSWORD` están configurados, el conector `ICESat-2` prioriza el login con usuario/clave sobre un `EARTHDATA_TOKEN` JWT potencialmente vencido en `.env`.

## Pruebas locales

```powershell
bun run api:check
bun run api:test
```

O directamente con Python:

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
```

## Alcance conocido de la rehabilitación

- Pruebas unitarias cubren el manejo offline/backoff de PostgreSQL, el fallback automático a `.env` en todos los conectores satelitales, el parser `HIGH_RES` de `OpenTopography`/`SRTM` y el endpoint `/data-sources`.
- `POST /api/scientific/analyze` fue validado en vivo sobre la meseta de Giza (`29.9742..29.9842, 31.1292..31.1392`) con datos reales de Sentinel-2 L2A, Sentinel-1 RTC SAR, Landsat-9 térmico y OpenTopography SRTMGL1 30 m (`50,79 m` media, `12–125 m`).
- El SQL de `backend/data/archaeological_reference_layer.py` venía truncado en el historial original y sigue fallando explícitamente al inicializarse hasta que se restaure su esquema.
- Las capas satelitales observan señales remotas indirectas; no sustituyen estudios geofísicos o prospección arqueológica en campo.
