# ArcheoScope API (backend recuperado)

Backend histórico de investigación recuperado desde la rama `hrmBackendWorld`.
Incluye una API FastAPI, integraciones de teledetección y un prototipo de
análisis subsuperficial. Esta restauración es una base para rehabilitación; no
certifica la precisión científica de las inferencias ni confirma tesoros o
estructuras enterradas.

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
```

La API escucha en `http://127.0.0.1:8003`; Swagger está en `/docs`. El script
usa el entorno virtual del repositorio y no instala paquetes globales.

Las dependencias de entrenamiento HRM/ML son opcionales:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-ml.txt
```

TensorFlow 2.15, fijado por el proyecto histórico, no tiene wheel nativo para
Windows. Las funciones que lo necesiten requieren WSL/Linux y una instalación
específica para esa plataforma.

## Configuración e integraciones

La aplicación puede arrancar sin base de datos, pero las operaciones que
persisten o consultan sitios requieren una instancia PostgreSQL compatible y
`DATABASE_URL` en el `.env` local. El archivo `.env` no se versiona. Algunas
fuentes satelitales requieren cuentas o credenciales propias (por ejemplo,
Earth Engine, NASA Earthdata o Copernicus); la cobertura depende de cada
proveedor y de sus cuotas. No se incluyen credenciales en el repositorio.
El cliente legado `landsatxplore` se excluyó del entorno por incompatibilidad
de dependencias (requiere Shapely 1.x y bloquea el stack GIS actual con
Shapely 2.x); el integrador presente obtiene Landsat desde Planetary Computer.

El endpoint de estado y el endpoint de prueba permiten verificar el servidor
sin credenciales. Que la API arranque no implica que cada proveedor externo,
la base de datos ni los módulos experimentales estén configurados.
Las conexiones a PostgreSQL fallidas usan un timeout corto y un backoff
temporal para que la API pueda iniciar en modo limitado sin repetir esperas
bloqueantes. El arranque local fue validado con HTTP 200 en `/`,
`/status/detailed` y `/docs`; la base PostgreSQL de esta máquina no estaba
disponible durante la prueba.

Pruebas locales del manejo de base de datos desconectada:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests
```

## Alcance conocido de la recuperación

- Los 180 archivos Python importados se validaron sintácticamente.
- `candidate_naming.py`, los exports de `etp_system.py` y el detector de
  anti-señales tienen comprobaciones de humo.
- El SQL de `data/archaeological_reference_layer.py` estaba truncado en el
  repositorio histórico. Su inicialización falla explícitamente hasta que se
  restaure y revise el esquema; no ejecuta SQL incompleto.
- Las capas satelitales observan señales remotas indirectas. No son un
  instrumento de prospección física y no prueban la existencia de objetos
  enterrados.
