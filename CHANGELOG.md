# Changelog

All notable changes to ArcheoScope Origins will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Cydonia — revisión interna de MARS-005 (2027-01-02)

- Incorporamos el contraste de la geometría de Torun, los montículos de la Ciudad y siete ventanas regionales MOLA. [Método y límites](benchmarks/mars005/review/README.md).
- Reprodujimos el ajuste de seis puntos y comprobamos su sensibilidad a la selección de centros. La [lámina de B](benchmarks/mars005/review/punto-b.png) distingue la referencia visual de la posición calculada retrospectivamente.
- El análisis permanece separado de Pages. Esta entrega no modifica la interfaz ni activa un despliegue.

### Monitor Paraná — Sincronización INA en tiempo real (> 6 m) y limpieza de UI móvil (2026-12-31)

- **Hidrometría en tiempo real desde el navegador (`pages/app.js`):** al abrir el visor (y cada 5 minutos) consulta directamente la API oficial de **INA Alerta5 / Prefectura** (`alerta.ina.gob.ar/a5/obs/puntual/series/29/observaciones`, CORS abierto `*`) para reflejar al instante la última lectura del día (por ej. `6,02 m` junto con Copernicus), actualizando la altura, el gráfico de 90 días, la tarjeta de proyección Fase 2 y el nivel de agua literal sobre el mapa 2D/3D sin esperar al cron de GitHub Actions. Además se duplicó la frecuencia del respaldo estático INA en `.github/workflows/parana-pages.yml` (cada 2 h).
- **Extensión controlada por encima de 6,00 m (`scripts/parana/hydro_atlas.py`, atlas `v3`):** extiende la superficie continua `onset_surface.png` y la proyección Fase 2 desde el techo empírico (`5,96 m`) hasta **`6,50 m`** mediante conectividad hidráulica sobre **Copernicus DEM GLO-30** (con guarda estricta de barrancas altas), permitiendo proyectar crecidas por encima de 6 m en vivo.
- **Limpieza total de la visión 3D y etiquetas en móvil (`pages/styles.css`, `pages/index.html`, `pages/app.js`, `pages/relief.mjs`):**
  - En móviles (`≤ 900 px`), en visión **Relieve 3D** se ocultan por completo ambas cajas inferiores (`#reliefCaption` y `#risingBar`, tanto por CSS como por JS) dejando la vista 3D limpia de punta a punta; en 2D, `#risingBar` solo aparece al cerrar el panel lateral en una fila delgada sin ticks ni saltos de línea.
  - Etiquetas geográficas (`.landmark-chip`, incluyendo *Hospital San Roque*, *Parque Urquiza*, *Costanera Baja*, *Isla Curupí*, *Bajada Grande*, *Llanura Santa Fe* y *Paraná*) reducidas agresivamente en móvil (`8,5 px`, padding mínimo `1,5px 5px`, escala `0,84×` en marcadores 3D y textos concisos).
  - Agregado *cache-busting* (`?v=20261231b`) en `styles.css`, `app.js`, `relief.mjs` y `rising_water.mjs` para que los navegadores móviles (Brave/Chrome) apliquen al instante los nuevos estilos y lógica sin retener versiones cacheadas.
- **Pruebas:** `10/10` Python (`test_hydro_atlas.py` cubre extensión DEM `> 6 m` con guarda de barrancas) y `19/19` Node (`test_satellite_view.cjs` valida sincronización en vivo `5,81 m → 6,02 m` y reglas CSS móviles).

### Monitor Paraná — Interfaz directa sin selectores, últimos datos automáticos y vegetación NDVI bajo sombreado 3D (2026-12-30)

- Simplificada la interfaz del visor (`pages/index.html`, `pages/app.js`, `pages/styles.css`): eliminados todos los selectores manuales de sensor (`Sentinel-1`/`Sentinel-2`), pasadas históricas, modos (`Máscara`/`Antes-Después`/`Radar`), checkboxes de capas, opacidad y fondos. El monitor presenta automáticamente los **últimos datos más actualizados** de INA y satélites junto a los cálculos Fase 2, dejando únicamente la vista **2D / Relieve 3D**, **Centrar** y la barra de avance **medición a medición** (`▶ Creciente`, slider de cota y botón `Hoy`).
- Vegetación satelital real basada en **NDVI** (`s2_vegetation.png` en `scripts/parana/update_parana_water.py`, cuantizada en paleta RGBA para reducir ~4× el tamaño) **siempre activa por defecto** en Relieve 3D (`pages/relief.mjs`), con respaldo automático a la última escena `Sentinel-2` incluso cuando la última pasada de agua sea `Sentinel-1`.
- Corregido el orden de capas en `pages/relief.mjs`: la vegetación NDVI se inserta **debajo de `terrain-hillshade`** (junto a `capture`, a opacidad `0,62`) para que el sombreado topográfico 3D se proyecte sobre el follaje y las barrancas sin aplanar el relieve.
- Actualizadas y verificadas las suites de pruebas (`10/10` Python y `17/17` Node en `scripts/parana/test_*.py`, `test_relief.mjs`, `test_satellite_view.cjs` y `test_rising_water.mjs`) y el workflow `.github/workflows/parana-pages.yml`.

### Monitor Paraná — Creciente interactiva en 2D y relieve 3D (2026-12-30)

- El atlas v2 muestra una sola superficie estimada al último nivel INA. Permite reproducir mediciones, explorar otras alturas y volver a la última lectura.
- El color representa turbidez relativa según el NDTI histórico de Sentinel-2. El tono oscuro indica humedad probable según NDMI. La humedad aislada no inicia una inundación en el modelo.
- Se corrigieron la actualización automática del nivel, el cursor del gráfico, la pausa al consultar escenas históricas y la superposición de movimiento de pasadas anteriores en 3D.
- La cobertura se interpola entre niveles del atlas con apoyo del DEM Copernicus. El relieve muestra la extensión estimada sobre el terreno. El mapa no confirma inundaciones bajo vegetación ni mide profundidad.

### Monitor Paraná — Fase 2: HYDRO-DYNAMIC, expansión estimada a altura diaria INA (2026-12-30)

- Agregado motor `scripts/parana/hydro_atlas.py` integrado en `update_parana_water.py`: construye y cachea en `pages/data/atlas/` un **atlas empírico multi-pasada** con escenas reales Sentinel-2 L2A (2016–2026, 2,70 m a 6,13 m vía Planetary Computer sin credenciales), combinado con **Copernicus DEM GLO-30** (exclusión de barrancas y ordenamiento fino dentro del escalón), **conectividad hidráulica** enraizada en el cauce observado y **autovalidación *leave-one-stage-out*** (IoU/F1).
- En cada corrida de 3 h del INA, genera la capa separada `pages/data/hydro_dynamic/estimated_<sensor>.png` (trama diagonal coral con borde fino para expansión; trama violeta para retracción) cuando `|Δ| ≥ 0,15 m` respecto de la última pasada satelital, manteniendo los km² estimados estrictamente separados de los observados y sin extrapolar por encima de la máxima pasada histórica del atlas.
- Integrada en 2D (`pages/app.js`), 3D (`pages/relief.mjs`, compatible con Híbrido HD y agua animada Natural) y tarjeta dedicada en el HUD (`pages/index.html`, `pages/styles.css`) **activa por defecto** con control independiente y nota transparente sobre pasadas históricas de 2016.
- Nuevas pruebas unitarias en `scripts/parana/test_hydro_atlas.py`, `scripts/parana/test_relief.mjs` y `scripts/parana/test_satellite_view.cjs`.

### Monitor Paraná — Fase 1: movimiento superficial sutil del agua en 3D (2026-12-30)

- Conservado el estado base del modo Híbrido HD mediante la etiqueta Git `parana-hybrid-hd-v1` (`c2066b3`).
- Agregado módulo procedural independiente `pages/water_motion.mjs` integrado en el visor 3D (`pages/relief.mjs`) mediante `CanvasSource` georreferenciado en una pila RTT separada (`Stack 1`), preservando en caché el modo Híbrido HD (`Stack 0`) sin alterar texturas, colores ni costas.
- Animación ilustrativa en modo **Natural** activa por defecto en Relieve 3D (sin selector Estático/Dinámico), estrictamente recortada a las máscaras reales de agua observada con erosión de 1 px hacia el interior: desplazamiento lento de sedimentos aguas abajo (NE → SO), microrrizos y reflejos solares suaves (~1–3 %), pausa automática con pestaña oculta, aclaración explícita en el pie del visor y pruebas unitarias en `scripts/parana/test_relief.mjs`.

### Monitor Paraná — Híbrido HD en 3D (2026-12-30)

- Híbrido activo por defecto con texturas disponibles. Esri como base, RGB Sentinel-2 al 18 % y máscaras al 82 %, con controles independientes. Se puede recuperar la paleta analítica desactivando Híbrido HD.
- Agua óptica con textura de la pasada y expansión resaltada en ocre. Radar con colores ilustrativos. Se conservan la geometría, las métricas y la comparación 2D.
- Fecha de pasada y referencia diferenciadas del mosaico Esri de fecha variable. Las capas derivadas se generan también para escenas en caché durante la actualización de Pages.

### Monitor Paraná — correcciones del visor 3D y etiquetas (2026-12-30)

- Corregido el colapso a altura 0 del lienzo 3D (`#reliefMap.relief-map`): la hoja de estilos de MapLibre GL (`maplibre-gl.css`, cargada dinámicamente al final de `<head>`) sobrescribía `.relief-map { position: fixed }` con `.maplibregl-map { position: relative }`, dejando visible el mapa 2D detrás. Ahora se antepone `maplibre-gl.css` y se fija especificidad `#reliefMap.relief-map` con `width: 100%; height: 100%` y reajuste en `resize`.
- Eliminada la propiedad inválida `attribution` en fuentes `type: "image"` de `pages/relief.mjs` (no admitida por la especificación `source_image` de MapLibre GL 6.x), que disparaba el aviso erróneo *"Carga parcial de cartografía o relieve; revisá la conexión."* e impedía registrar las capas satelitales en 3D; el crédito Sentinel/Copernicus pasó a `attributionControl.customAttribution`.
- Mejorada la lectura tridimensional de las barrancas de Paraná: sombreado topográfico real (`hillshade` sobre el mismo DEM Terrarium), cielo atmosférico, orientación inicial mirando hacia la barranca de Parque Urquiza (`bearing: 148°`, `pitch: 64°`) y opción de exageración visual hasta `×5` (por defecto `×3`).
- Corregidas las etiquetas geográficas `.landmark-chip` con `display: inline-block; width: max-content` para evitar que colapsen en círculos dentro de `L.divIcon({ iconSize: [0, 0] })`.

### Identidad visual y logos de ArcheoScope Origins (2026-12-30)

- Incorporado el emblema principal `pages/archeoscope_origins_emblem_final_1798638349800.jpg` para el logo del panel y favicon de GitHub Pages (`pages/app.js`).
- Agregadas las tres propuestas vectoriales SVG escalables en `pages/assets/logos/` (`archeoscope_origins_icon.svg`, `archeoscope_origins_mark_ao.svg` y `archeoscope_origins_mark_timt.svg`).

### Monitor Paraná — visor de relieve y panel plegable (2026-12-30)

- Vista 3D opcional con MapLibre GL JS (carga bajo demanda), imagen satelital y elevaciones Terrarium de Mapzen/AWS Open Data; navegación inclinada, rotación, centrado y exageración visual ×1/×2/×3. No modifica la máscara observada ni constituye simulación hidrológica.
- En 3D se proyecta la pasada seleccionada y sus capas de agua sobre el terreno, con fecha visible; el comparador RGB deslizante continúa disponible en 2D. Retorno al mapa original conservando el encuadre y la selección.
- Panel lateral desplazable hacia la izquierda en escritorio y móvil, con control permanente accesible y restauración sin cambiar las capas.
- Integración del emblema local `pages/archeoscope_origins_emblem_final_1798638349800.jpg` como logo y favicon al cargar correctamente (si falta el archivo, la interfaz sigue funcionando sin logo).
- Pruebas de geometría, selección de capas 3D, cámara y panel plegable.

### Monitor Paraná — fidelidad hidrológica y satelital (2026-12-30)

- Vista inicial óptica Antes / Después RGB de Sentinel-2 cuando existe un par válido, con radar o máscara como alternativa. Conserva la preferencia de vista por sensor y en la actualización sigue la pasada más reciente si no se seleccionó una histórica. En RGB solo se ofrece la superposición de agua nueva; las otras capas quedan disponibles en los modos compatibles. Aclaración explícita: la altura corresponde al INA del día, no al sensor satelital.

- Lectura más reciente de Prefectura vía recuadro oficial autorizado de Copernicus Argentina, con atribución y enlace; independiente del archivo diario INA. Sin scraping, API privada ni sustitución de mediciones.
- Hora argentina, antigüedad calculada al visualizar, alerta de dato retenido y consulta automática del reporte cada 10 min. Deltas diarios solo con fechas exactas; no se confunde fecha de generación con observación.
- Historial de hasta ocho comparaciones por sensor con archivos fechados, selector de pasada, recuperación de escenas completas desde caché y preservación ante fallos. Cron INA cada 3 h, búsqueda satelital cada 6 h; GitHub Actions puede demorar.
- Altura de escena asociada a la lectura diaria del mismo día local, no a días vecinos; áreas limitadas a cobertura común válida, máscara opcional de píxeles no comparables, comparación SAR con misma órbita y dirección, cambio neto separado de nueva superficie bajo agua.
- Gráfico INA sin unir días faltantes, controles y fechas corregidas; acceso a fuentes de contexto de cuenca. El monitor no simula inundación en tiempo real ni atribuye causalidad a lluvias u operación de represas.
- Pruebas de normalización, datos ausentes y persistencia del archivo satelital. La primera actualización debe generar las escenas; la caché es acotada y puede expirar.

- [TF-002](benchmarks/tf-002/README.md) cierra Tenerife con 10.395 celdas evaluables de 31.428. El filtro de persistencia térmica y radar dejó 0 de 61 para seguimiento. Incluye controles, contraste nocturno y revisión visual de TF-002-08.

- [TF-001](benchmarks/tf-001/README.md) y [seis regiones preliminares](benchmarks/cave-volcano-screening/README.md). Primer barrido de Tenerife con Landsat, Sentinel-2 y Sentinel-1. Una celda para revisión entre 1.735 evaluables de 2.828.

- [DISCOVERY-001](benchmarks/discovery-001/README.md) con tres regiones irlandesas, predicciones congeladas antes de leer el SMR y 10.000 simulaciones aleatorias. Ensayo incompleto por cobertura de Roscommon. Los tres métodos automáticos recuperaron una ficha cada uno.
- Paquete óptico local para fotointerpretación externa, cuatro pruebas adicionales y [biblioteca retrospectiva](benchmarks/retrospective/README.md) con Karahan como primer caso.
- Motor experimental de morfología B08 y [VALIDATION-003](benchmarks/validation-003/README.md) con presupuesto de revisión, comparación contra relieve y sensibilidad por región. M5 no alcanzó el criterio previo de inversión.
- [Auditoría de Karahan](benchmarks/karahan-audit/README.md) sobre 18 escenas de 2017–2025, con controles espaciales, trazabilidad y gráfico.
- Siete pruebas de morfología, cobertura, empates y remuestreo. Se mantiene el clasificador de producción.

## [1.3.0] - 2026-12-12

### Added

- Cierre científico formal `GIZA-005` (`benchmarks/giza-005/README.md` y `closure.json`): archiva provisionalmente la hipótesis de la segunda Esfinge de Giza con matriz de afirmaciones verificadas y criterios objetivos de reapertura.
- Capa independiente de exclusión de infraestructura moderna en `backend/anti_signals/modern_exclusion.py`: preserva las mediciones satelitales crudas y genera `modern_risk_score`, banderas de contexto y prioridad ajustada a partir de cobertura global 10 m (`ESA WorldCover 2021 v200` + soporte `IO-LULC`), anti-señales satelitales (NDVI de irrigación y saltos interanuales SWIR/SAR) y soporte opcional de vector OSM con exención de sitios históricos/arqueológicos.
- Benchmark geográfico estricto `VALIDATION-002` (`scripts/validation_002.py`, `benchmarks/validation-002/`): **60 sitios**, **6 categorías balanceadas** y **6 regiones independientes** (sumando **Taş Tepeler / Anatolia SE** y **Tiwanaku / Altiplano**) con validación cruzada *Leave-One-Region-Out* (LORO), umbrales congelados fuera de región, intervalos de confianza bootstrap (95 %), desglose por profundidad y escala, ablación por sensor, clase explícita `insufficient_evidence` y exportación de `calibration_profile_v2.json`.
- Piloto ejecutado con mapas y prueba de sensibilidad por familia de sensores `PILOT-ANATOLIA-TIWANAKU-001` (`benchmarks/pilot-anatolia-tiwanaku/`, `scripts/pilot_exploratory.py`) para **Göbekli Tepe**, **Karahan Tepe** y **Tiwanaku / Puma Punku** con controles locales propuestos y doble órbita SAR.
- Scripts Bun `benchmark:validation:v2` y `benchmark:pilot` en `package.json`, más `backend/tests/test_validation_002_and_exclusion.py` (8 nuevas pruebas).

### Changed

- Actualizado `benchmarks/validation-001/README.md` con las tres aclaraciones metodológicas (solapamiento real entre rangos arqueológico y natural, generalización espacial pendiente y carácter exploratorio de los umbrales persistentes de V1).
- Actualizado `backend/pipeline/universal_classifier_v2.py` para cargar prioritariamente `benchmarks/validation-002/calibration_profile_v2.json` (`validation-002-loro-v1`).
- Actualizado `scripts/spatial_engine.py` con `ndvi_core` y adquisición/extracción de cobertura terrestre `ESA WorldCover 2021` a 10 m (`acquire_lulc_layers`, `extract_lulc_features`).

### Validation

- `bun run api:test`: 31/31 pruebas unitarias en verde.
- VALIDATION-002 con WorldCover en 60/60 sitios, sin depender de IO opcional y conservando como ausente el par VV incompleto. AUC fuera de región frente a todos de 0,6256 crudo y 0,6211 ajustado (IC 95 % 0,4844–0,7611).
- Comparación retrospectiva de dos revisiones por región. El relieve y la fusión cruda recuperaron 9 de 12 y la ajustada 8. Sin monumentos visibles los tres métodos recuperaron 6 de 12.
- En el piloto, sólo el máximo 2 de Karahan supera P98 en las cuatro omisiones individuales. Presenta una alerta SWIR. La naturaleza arqueológica sigue abierta.

## [1.2.0] - 2026-12-12

### Added

- Motor espacial calibrado v2 compartido en `scripts/spatial_engine.py`: SAR en dB con soporte automático ascendente + descendente, ratio de despolarización `VH/VV`, corrección por pendiente orientada al haz radar (`COP30`), `Sentinel-2 B12` + ratio mineral `B11/B12`, contraste térmico estacional `Landsat lwir11` (verano vs invierno) y scoring multivariado robusto sin sesgo de signo (Mahalanobis regularizado sobre MAD + persistencia de signo interanual).
- Benchmark `GIZA-004` (`scripts/giza_004.py`, `benchmarks/giza-004/`): re-evaluación calibrada de las 4 zonas de Giza (3.844 posiciones × 2 años) y auditoría física de los Sectores A, B y C y las 5 predicciones geométricas.
- Benchmark ciego multi-sitio `VALIDATION-001` (`scripts/validation_001.py`, `benchmarks/validation-001/`): 18 sitios áridos (6 arqueológicos conocidos, 6 controles naturales, 6 confusores modernos) en Egipto, Perú y Siria con validación *out-of-time* (calibración en 2024 → evaluación ciega en 2025) y exportación de `calibration_profile.json`.
- Scripts Bun `benchmark:giza:v4` y `benchmark:validation` en `package.json`.
- Suite `backend/tests/test_calibration_v2.py` (8 nuevas pruebas cubriendo Mahalanobis sin sesgo de signo, métricas ROC/PR, normalización no saturante de `ETProfileGenerator`, exclusión de `DERIVED` y guardas de `UniversalClassifierV2`).

### Changed

- Recalibrado `backend/etp_generator.py`: excluye mediciones sintéticas/fallback (`DERIVED`) del cálculo de `ESS Superficial` y firmas de capa, y reemplaza `_normalize_instrument_value` para evitar saturar a `1.0` lecturas crudas de temperatura, altitud o SAR normal.
- Recalibrado `backend/pipeline/universal_classifier_v2.py` y `backend/api/scientific_endpoint.py`: carga automática de `benchmarks/validation-001/calibration_profile.json`, guarda contra falsos positivos en desierto plano sin anomalía real (`G1+G2` sin soporte de anomalía), requisito mínimo de sensores reales y ajuste moderado de `estimate_msf`.

### Validation

- `bun run api:check`: sin conflictos de dependencias.
- `bun run api:test`: 23/23 pruebas unitarias en verde.
- `GIZA-004`: candidato `GIZA_003` obtuvo el menor score central (`0.190`) y menor tasa ≥ P98 (`0.42 %`), 0/5 predicciones geométricas superaron P95, el Sector A coincidió con pendiente `9.98°` (`1.070 < P95`), y los Sectores B y C colapsaron a fondo ordinario (`0.558`, `0.407`).
- `VALIDATION-001` (ciego *out-of-time* 2025): `ROC-AUC = 0.8333` / `PR-AUC = 0.8965` (y `0.9722` / `0.9762` persistente 2024+2025) frente a controles naturales, contra `ROC-AUC = 0.1944` (`0/6` sensibilidad) de la regla fija de `GIZA-003`.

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

