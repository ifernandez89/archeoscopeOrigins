# TF-002 · Tenerife, radio de 10 km

Se archivaron el [seguimiento estacional](followup/README.md) y el [análisis nocturno](deep_probe/README.md) del primer punto. La composición del suelo sigue sin confirmar. En [TF-002-08](TF-002-08.png) el contraste radar se redujo a +0,65 dB en la órbita opuesta. No se distinguió un objeto transitorio en tres fechas B08.

**Decisión vigente** — [Filtro estricto](strict/README.md). Ninguna de las 61 celdas justifica ampliar adquisiciones. El ranking original queda como registro exploratorio.

Centro 28.333333, −16.683333. Se amplió [TF-001](../tf-001/README.md) con las mismas escenas y el mismo umbral de 2. Se recalculó la escala por sensor y año sobre el área ampliada. Los puntajes no son directamente comparables entre barridos.

De 31.428 celdas de 100 m, 10.395 tuvieron datos completos y 65 superaron el umbral. ESA WorldCover 2021 excluyó celdas con menos de 90 % de árboles, matorral, pastizal o suelo desnudo en conjunto, o con cultivos o construcción en el bloque de 3×3. Quedaron 10.170 celdas evaluables y 61 sobre el umbral. El [mapa](survey.png) deja en blanco faltantes y exclusiones. El [GeoJSON](review.geojson) conserva 20 centros separados al menos 400 m. Los tres puntajes siguen el orden térmico, B08 y VV. El relieve es el rango del modelo de superficie en 3×3 celdas.

## Revisión visual parcial

Ortofotos PNOA de máxima actualidad, © Instituto Geográfico Nacional de España, [servicio WMS](https://www.ign.es/wms-inspire/pnoa-ma?service=WMS&request=GetCapabilities). Cada imagen cubre 400 × 400 m con la celda de interés en el centro. Fecha de vuelo sin verificar. No se obtuvo la red vial de Overpass. Las imágenes permiten revisar pistas visibles, sin descartar senderos o actividad humana.

1. [28.289490, −16.689270](ortho1.jpg). Suelo claro y vegetación dispersa entre arbolado y terreno rocoso. Sin vehículos ni edificios evidentes en el centro. Temperatura relativa +7,30, +6,15 y +5,34 K y radar VV −7,50, −4,76 y −6,85 dB en 2019, 2022 y 2025. Priorizar comparación con claros similares por cobertura, orientación y relieve antes de atribuir el contraste a otra causa.
2. [28.312298, −16.593770](ortho2.jpg). Pista visible al norte del centro, superficie abierta. Prioridad baja.
3. [Tercer punto](ortho3.jpg). Arbolado discontinuo y afloramiento rocoso. Desnivel local de 135 m.
4. [Cuarto punto](ortho4.jpg). Relieve volcánico pronunciado con una depresión clara al suroeste del centro.

Los restantes 16 centros quedan sin revisar visualmente. La selección no estima probabilidades ni confirma cavidades. Las diferencias entre fechas de adquisición y los efectos del relieve limitan la interpretación.

## Reproducción

Desde la raíz con las dependencias del proyecto, ejecutar en orden

```sh
python scripts/tf_002.py --fetch
python scripts/tf_002.py
python scripts/tf_002_ortho.py
```

Los [metadatos](metadata.json) incluyen escenas y hashes de los recortes. Las ortofotos se descargan en cache/tf-002/TF-002 y pueden cambiar al actualizarse el servicio.
