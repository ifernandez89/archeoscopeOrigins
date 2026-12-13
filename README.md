# ArcheoScope Origins

Backend científico original de teledetección satelital y análisis subsuperficial de **ArcheoScope**, rehabilitado como repositorio independiente (separado del proyecto 3D posterior `ArcheoScope`).

Incluye una API FastAPI (36 endpoints), conectores satelitales en vivo (Microsoft Planetary Computer, OpenTopography, NASA Earthdata/AppEEARS, Copernicus Marine, Copernicus CDS/ERA5), tomografía inferencial territorial (TIMT), generación de mapas de anomalías y tooling de base de datos + CLI gestionado con **Bun**.

> Esta recuperación es una base de trabajo para investigación y rehabilitación; las capas satelitales observan señales remotas indirectas y no confirman por sí solas la existencia física de estructuras enterradas.

## Estructura

- `backend/`: API FastAPI, conectores satelitales, pipeline TIMT recalibrado (`etp_generator.py`, `universal_classifier_v2.py`), mapas de anomalías y pruebas unitarias (`unittest`).
- `backend/README.md`: guía técnica detallada del backend Python, calibración, dependencias ML opcionales y alcance científico.
- `benchmarks/`: investigaciones y calibraciones reproducibles con trazabilidad SHA-256:
  - [TF-001](benchmarks/tf-001/README.md) — primer barrido multitemporal de Tenerife, mapa y candidatos.
  - `cave-volcano-screening/`: shortlist preliminar de seis ventanas regionales y buffers GeoJSON para cuevas y volcanes. No inicia adquisicion satelital; las geometrías deben verificarse antes de congelar AOI.
  - [DISCOVERY-001](benchmarks/discovery-001/README.md) — barrido territorial de 75 km² y comparación con el inventario irlandés.
  - [VALIDATION-003](benchmarks/validation-003/README.md) — morfología y presupuesto de inspección.
  - [Series retrospectivas](benchmarks/retrospective/README.md) — primer caso en Karahan Tepe.
  - `benchmarks/giza-001/` a `benchmarks/giza-004/`: piloto, relieve, barrido espacial y motor calibrado v2 sobre Giza.
  - `benchmarks/giza-005/`: informe científico formal de cierre provisional de la hipótesis de la segunda Esfinge (Biondi) con criterios explícitos de reapertura.
  - `benchmarks/validation-001/`: calibración arqueológica ciega multi-sitio *out-of-time* (18 sitios).
  - `benchmarks/validation-002/`: validación geográfica estricta **Leave-One-Region-Out (LORO)** sobre **60 sitios** en **6 regiones independientes** (incluyendo Taş Tepeler / Anatolia y Tiwanaku / Altiplano) que exporta `calibration_profile_v2.json`.
  - `benchmarks/pilot-anatolia-tiwanaku/`: [resultados y mapas de prospección exploratoria](benchmarks/pilot-anatolia-tiwanaku/README.md) en **Göbekli Tepe**, **Karahan Tepe** y **Tiwanaku / Puma Punku**.
- `prisma/`: esquema Prisma (`schema.prisma`) y script SQL idempotente (`init_archeoscopeorigins_bd.sql`) para la base de datos **`archeoscopeorigins_bd`**.
- `scripts/`: scripts en **Bun** y Python:
  - `scripts/setup_db.ts`: crea e inicializa `archeoscopeorigins_bd`.
  - `scripts/scan_coords.ts`: CLI para consultar `/api/scientific/analyze`.
  - `scripts/spatial_engine.py`, `scripts/giza_004.py`, `scripts/validation_001.py`: motor espacial calibrado v2 y benchmarks reproducibles.
- `.env.example`: plantilla de configuración y credenciales (sin secretos).

## Requisitos

- **Python 3.11+** (validado en Python 3.13)
- **Bun 1.x** (validado en Bun 1.4.4)
- **PostgreSQL 14–18** *(opcional para escanear coordenadas; requerido para persistir historial de escaneos y gestionar sitios/candidatos)*

## Instalación y arranque (Windows / PowerShell)

### 1. Entorno Python del backend

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 2. Tooling Bun + Prisma

```powershell
bun install
bun run db:validate
bun run db:generate
```

### 3. Variables de entorno (`.env`)

Copiar `.env.example` a `.env` en la raíz del repositorio y completar tus claves locales (`.env` está ignorado por Git y nunca se versiona):

- `DATABASE_URL="postgresql://postgres:TU_PASSWORD@localhost:5432/archeoscopeorigins_bd"`
- `OPENTOPOGRAPHY_API_KEY`, `EARTHDATA_USERNAME`, `EARTHDATA_PASSWORD`, `COPERNICUS_MARINE_USERNAME`, `COPERNICUS_MARINE_PASSWORD`, `CDS_API_KEY`.
- **Planetary Computer** (Sentinel-2, Sentinel-1 SAR, Landsat-9) funciona sin API key.

> Todos los conectores consultan primero PostgreSQL (`api_credentials`) y hacen fallback automático a `.env` si la base de datos no está disponible o no tiene la clave cargada.

### 4. Base de datos `archeoscopeorigins_bd` (opcional / persistencia)

Con PostgreSQL corriendo y `DATABASE_URL` configurado en `.env`:

```powershell
bun run db:setup
```

Esto crea la base `archeoscopeorigins_bd` si no existe, aplica el esquema Prisma y ejecuta `prisma/init_archeoscopeorigins_bd.sql` (tablas TIMT, mediciones, candidatos, caché SAR, `api_credentials` y sitios ancla de referencia).

### 5. Iniciar la API y escanear coordenadas

Levantar el servidor FastAPI en `http://127.0.0.1:8003` (Swagger en `/docs`):

```powershell
bun run api:dev
# o directamente:
.\backend\start_backend.ps1
```

Ejecutar un escaneo de coordenadas desde otra terminal con Bun:

```powershell
bun run scan -- --lat 29.9792 --lon 31.1342 --name "Giza Plateau" --delta 0.005
```

## Pruebas y benchmarks reproducibles

```powershell
bun run api:check                              # pip check en .venv
bun run api:test                               # 29 pruebas unitarias en backend/tests
bun run db:validate                            # validación del esquema Prisma
bun run benchmark:giza:v4 -- --acquire         # GIZA-004 (motor calibrado v2)
bun run benchmark:validation -- --mode all     # VALIDATION-001 (calibración ciega 18 sitios)
bun run benchmark:validation:v2 -- --mode all  # VALIDATION-002 (LORO geográfico 60 sitios / 6 regiones)
bun run benchmark:validation:v3 -- --extract  # Morfología y evaluación sobre la caché de V2
bun run benchmark:karahan -- --acquire  # Serie histórica B11 de 2017 a 2025
bun run discovery:acquire              # Descarga física con escenas fijadas
bun run discovery:freeze               # Selección y verificación de la huella
bun run discovery:evaluate             # Cruce posterior con el SMR irlandés
bun run discovery:null                 # Comparación aleatoria descriptiva
bun run discovery:review               # Imágenes para lectura independiente
bun run retrospective                  # Biblioteca de observaciones por campaña
bun run benchmark:pilot -- --site all --acquire # Piloto exploratorio Göbekli Tepe / Karahan Tepe / Tiwanaku
```

## Conectores satelitales verificados en vivo

| Proveedor / Sensor | Estado | Notas |
| --- | --- | --- |
| Microsoft Planetary Computer (`Sentinel-2 L2A`) | Operativo | NDVI y bandas multiespectrales 10 m en vivo (sin API key) |
| Microsoft Planetary Computer (`Sentinel-1 RTC SAR`) | Operativo | Backscatter VV/VH 10 m en vivo (sin API key) |
| Microsoft Planetary Computer (`Landsat-9 C2 L2`) | Operativo | Banda térmica `lwir11` 30 m en vivo (sin API key) |
| OpenTopography / SRTM (`SRTMGL1` 30 m) | Operativo | DEM GeoTIFF `HIGH_RES` vía `OPENTOPOGRAPHY_API_KEY` |
| NASA Earthdata (`ICESat-2` / `NSIDC` / `VIIRS AppEEARS`) | Operativo | Autenticación usuario/clave desde `.env` o BD |
| Copernicus CDS (`ERA5`) y Copernicus Marine | Configurados | Cargan `CDS_API_KEY` / credenciales desde `.env` o BD |

## Licencia

Ver [LICENSE](LICENSE) (CC BY-NC 4.0 — © 2026 Ignacio Fernandez).
