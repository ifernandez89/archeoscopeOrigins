# Changelog

All notable changes to ArcheoScope Origins will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
