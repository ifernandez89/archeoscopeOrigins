# Shortlist preliminar: cuevas y volcanes

Esta carpeta contiene seis ventanas regionales preliminares. Los buffers no representan límites reales de cuevas. El piloto [TF-001](../tf-001/README.md) estudia por separado un círculo de 3 km en Tenerife.

## Archivos

- `candidate_zones.json`: catalogo editable, con centros aproximados, radios, fase, razon de seleccion y limitaciones.
- `candidate_zones.geojson`: buffers regionales aproximados para QGIS u otro SIG.
- `candidate_zones_map.html`: mapa interactivo; necesita conexion para cargar Leaflet y el mapa base de OpenStreetMap.
- `../../scripts/build_cave_volcano_screening.py`: genera GeoJSON y HTML desde el catalogo, sin consultar servicios ni adquirir imagenes.

Reconstruir los archivos derivados desde la raiz del repositorio:

```powershell
.\.venv\Scripts\python.exe scripts\build_cave_volcano_screening.py
```

## Seleccion inicial

| Fase | Zona | Rol |
| --- | --- | --- |
| A1 | Kilauea - Kazumura, Hawai'i | Caso conjunto de tubo volcanico y volcanismo activo |
| A2 | Cueva del Viento - Teide/Pico Viejo, Tenerife | Segundo caso de tubo volcanico, relieve contrastante |
| A3 | Geomunoreum - Manjanggul, Jeju | Caso volcanico relativamente estable |
| C1 | Carlsbad - Guadalupe / Lechuguilla, Nuevo Mexico | Control karstico arido |
| C2 | Sac Actun - Ox Bel Ha, Quintana Roo | Control karstico tropical inundado |
| C3 | Mammoth Cave, Kentucky | Control karstico templado y forestado |

El orden A1-A3 y C1-C3 es una **prioridad de evaluacion propuesta**, no una puntuacion estadistica. Las zonas controlan contrastes de volcanismo, aridez, vegetacion y observabilidad; no implican que deba existir un objeto anomalo.

## Datos que faltan antes de congelar los AOI

1. Verificar los limites de sistemas de cuevas y zonas volcanicas con inventarios oficiales o instituciones espeleologicas pertinentes.
2. Incorporar karst y litologia, limites de areas protegidas, relieve y cobertura de suelo. Revisar restricciones de acceso y sensibilidad de ubicaciones.
3. Medir cobertura y calidad de escenas disponibles por zona; luego escoger controles locales geologicamente comparables.
4. Congelar geometria, periodo, controles y criterios antes de adquirir escenas para reducir sesgo de seleccion.

Fuentes candidatas para la fase de verificacion: Smithsonian Global Volcanism Program y observatorios volcanologicos nacionales; National Park Service para Carlsbad y Mammoth Cave; UNESCO y autoridades locales para Jeju; instituciones espeleologicas y autoridades geologicas de Canarias, Hawai'i y Quintana Roo. Los datos no se consideran verificados ni descargados por este entregable.

## Desapariciones y busqueda de personas

No hay un registro mundial comparable en el repositorio; por eso esta capa no usa desapariciones para ordenar zonas. Si se incorporan datos publicos despues, deben ser agregados por region y periodo, con metadatos de cobertura y un denominador de exposicion (por ejemplo, visitas o actividad de espeleologia). Un solapamiento no demuestra relacion causal. No almacenar ni publicar coordenadas de personas o entradas sensibles.

## Interpretacion remota

Los buffers representan ventanas para una prospeccion superficial y deben sustituirse por AOI verificados. Sentinel, Landsat, SAR y modelos de elevacion pueden describir cambios superficiales y contexto; no fotografian el interior de una cueva ni identifican por si solos un objeto como artificial, arqueologico o de origen desconocido. Una anomalia requeriria controles, repeticion temporal y revision humana independiente.
