# Changelog

All notable changes to ArcheoScope Origins will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- [GIZA-001](benchmarks/giza-001/README.md) compara cuatro zonas con recortes nativos, máscaras, huellas SHA-256 y cálculo previo a revelar etiquetas.
- [GIZA-002](benchmarks/giza-002/README.md) contrasta el relieve de COP30 y Skadi, revisa cinco hipótesis geométricas y compara junio de 2024 y 2025.
- [GIZA-003](benchmarks/giza-003/README.md) incorpora el barrido espacial, mapas, evaluación por traslaciones y pruebas de sensibilidad con `bun run benchmark:giza:scan`.
- Nueve pruebas de cobertura, procedencia, contraste, ajuste de pendiente y comparación espacial.

### Fixed

- El conector SAR devuelve una medición ausente si falla la lectura de la ventana solicitada. Se eliminó la sustitución por una vista reducida de la escena completa.

## [1.1.0] - 2026-12-12

### Added

- Tooling con **Bun** en `package.json` (`db:validate`, `db:generate`, `db:push`, `db:setup`, `api:dev`, `api:check`, `api:test`, `scan`).
- Esquema de base de datos para **`archeoscopeorigins_bd`**: `prisma/schema.prisma` (recuperado y validado con Prisma 6), script SQL idempotente `prisma/init_archeoscopeorigins_bd.sql` (tablas TIMT, `measurements`, `instrument_measurements`, `archaeological_candidates`, `known_archaeological_sites`, `api_credentials`, `sar_cache` y vistas) y bootstrap automatizado en `scripts/setup_db.ts`.
- CLI de escaneo de coordenadas en Bun (`scripts/scan_coords.ts`) para consultar `POST /api/scientific/analyze`.
- Plantilla segura `.env.example` orientada a `archeoscopeorigins_bd`.
- Dependencia `planetary-computer>=1,<2` en `backend/requirements.txt` (habilita Sentinel-2 L2A, Sentinel-1 RTC SAR y Landsat-9 en vivo).
- Método `CredentialsManager.get_credential_or_env()` con mapeo de fallback limpio a variables de entorno sin romper el comportamiento BD-only de `get_credential()`.
- Suite de pruebas `backend/tests/test_origins_readiness.py` (fallback `.env` en conectores, parser `HIGH_RES` de `SRTM`/`OpenTopography` y `/data-sources`).

### Fixed

- Corregido el fallback a `.env` en `opentopography_connector.py`, `icesat2_connector.py`, `nsidc_connector.py`, `viirs_connector.py`, `modis_lst_connector.py`, `copernicus_marine_connector.py`, `palsar_connector.py`, `srtm_connector.py` y `era5_connector.py` (incluyendo soporte de `CDS_API_KEY` sin exigir `~/.cdsapirc`).
- Corregidos los imports `from backend.credentials_manager` en `modis_lst_connector.py` y `real_data_integrator_v2.py` que fallaban al ejecutar con `--app-dir backend`.
- Corregida la carga explícita de `.env` desde la raíz del repositorio en `backend/api/main.py` y `backend/credentials_manager.py`.
- Corregido `srtm_connector.py`: ahora extrae las estadísticas de elevación desde `InstrumentMeasurement.quality_flags` de `OpenTopographyConnector`, obteniendo DEM 30 m `HIGH_RES` real en lugar de caer al fallback sintético de 250 m.
- Corregido `icesat2_connector.py`: cuando hay `EARTHDATA_USERNAME`/`EARTHDATA_PASSWORD`, limpia un `EARTHDATA_TOKEN` vencido antes de autenticar con `earthaccess`.
- Corregido `era5_connector.py`: agregado `import asyncio` faltante.
- Corregido `real_data_integrator_v2.py`: agregado mapeo faltante de `landsat_ndvi`.
- Corregido `GET /data-sources` (HTTP 500) agregando `DataSourceTransparency.get_all_sources()` en `backend/validation/data_source_transparency.py`.

### Validation

- `bun run api:check` (`pip check`): sin conflictos de dependencias.
- `bun run api:test`: 6/6 pruebas unitarias en verde.
- `bun run db:validate` y `bun run db:generate`: esquema Prisma válido y cliente generado con Bun 1.4.4.
- Endpoints `/`, `/status`, `/status/detailed`, `/data-sources`, `/docs` y `/test-analyze`: HTTP 200.
- Escaneo real en vivo (`POST /api/scientific/analyze`) sobre Giza (`29.9742..29.9842, 31.1292..31.1392`): HTTP 200 con datos satelitales reales de Sentinel-2 L2A (`NDVI=0.095`), Sentinel-1 RTC SAR (`VV=-11.43 dB`), Landsat-9 térmico (`lwir11`), OpenTopography SRTMGL1 30 m (`50,79 m` media, `12–125 m`, `HIGH_RES`), autenticación Earthdata/AppEEARS activa y generación del mapa multifuente (`sar`, `thermal`, `slope`).

## [1.0.0] - 2026-12-12

### Added

- Extraído y rehabilitado en un repositorio independiente (`archeoscopeOrigins`) el backend Python histórico de teledetección satelital y análisis subsuperficial (`backend/`), completamente separado del juego 3D `ArcheoScope` posterior.
- Documentación de instalación, configuración, dependencias ML opcionales y alcance científico en `README.md` y `backend/README.md`.
- Manifiestos de dependencias separados para ejecución moderna (`backend/requirements.txt`) y perfil ML opcional (`backend/requirements-ml.txt`).
- Script de arranque local `backend/start_backend.ps1` enlazado a `127.0.0.1:8003` usando exclusivamente `.venv`.

### Fixed

- Reparados cuatro archivos Python truncados o sintácticamente inválidos; `etp_system.py` ahora reexporta los modelos canónicos de `etp_core.py`.
- La capa arqueológica con SQL histórico truncado falla explícitamente al inicializar en lugar de ejecutar SQL incompleto.
- Las credenciales y los pools PostgreSQL usan timeout y backoff acotados para permitir el arranque de la API en modo limitado cuando la base de datos no está disponible.
- Limpiado `.gitignore` para excluir `.venv/`, `.env`, cachés, logs y salidas locales temporales.

### Validation

- Dependencias instaladas en `.venv` (Python 3.13); `pip check` sin conflictos.
- Pruebas unitarias en `backend/tests` (`unittest`) y endpoints `/`, `/status/detailed` y `/docs` validados con HTTP 200 sin credenciales ni base de datos activa.
