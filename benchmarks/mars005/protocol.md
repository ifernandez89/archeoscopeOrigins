# MARS-005 · Protocolo Pre-Registrado (A: Torun, B: Montículos Ciudad, C: Control Geológico Marciano)

Congelado **antes** de ejecutar los cálculos de `mars005a.py`, `mars005b.py` y `mars005c.py`, incorporando todas las recomendaciones metodológicas de [MARS-004/REVISION.md](../mars004/REVISION.md).

## Principios metodológicos obligatorios
1. **Separación de resultados fijos y búsqueda múltiple (*look-elsewhere*):** Toda prueba publica simultáneamente (a) el resultado con identificación fija pre-registrada y (b) el control bajo selección múltiple con la misma regla de búsqueda.
2. **Sin distorsión afín artificial:** El registro de los diagramas históricos (Torun p. 211 y Crater/McDaniel pp. 210, 213) sobre HRSC `12,5 m` utiliza únicamente **transformación de similitud rígida (4 grados de libertad: traslación, rotación y escala uniforme)**, preservando íntegros los ángulos originales de los autores.
3. **Asignación uno a uno sin reutilización:** Ninguna arista o montículo puede asignarse a dos blancos a la vez.
4. **Control de rotación y densidad real:** Las pruebas de orientación de polígonos se contrastan mediante rotación rígida de `0°..359°` paso `1°` sobre el mismo DEM real, además de simulaciones Monte Carlo con semilla fija (`seed = 42`, `N = 50.000`).
5. **Regiones de control geológico fijadas antes de descargar los datos:** En MARS-005C las 6 regiones marcianas de comparación se seleccionan exclusivamente por pertenecer a la frontera de dicotomía marciana (*mensae* / terreno monticulado) con idéntica ventana angular (`2,24° lon × 1,69° lat`) y el mismo producto global MOLA `463 m`, aplicando una tubería 100 % automática sin intervención manual.

---

## MARS-005A — Reconstrucción del modelo original de Torun (p. 209 y p. 211) sobre HRSC
- **Insumos:** `h3253_0000_da4.img` (50 m, SHA-256 verificado), `nd4.bin` (12,5 m), diagrama `p. 211` de *The Mars Mystery* (doc 309).
- **Nodos a digitalizar:** `Apex` + 5 vértices (`V1` Norte/contrafuerte, `V2` Este/ángulo F, `V3` SE, `V4` SO/ángulos G–H, `V5` NO/19,5°).
- **Registro rígido (4 DOF):**
  - Ajuste primario sobre los 3 puntos físicos inequívocos compartidos (`Apex`, `V4` esquina SO, `V3` esquina SE) y prueba de sensibilidad añadiendo `V1` (nariz norte).
- **Métricas pre-registradas:**
  1. Error RMS del registro rígido (m) y ángulos internos proyectados (`A, B, C, D, E, F, G, H`) frente a los valores de Torun.
  2. Contraste directo de las **5 aristas radiales** y **5 bordes basales** de Torun sobre el gradiente topográfico (`slope`) y relieve normalizado del DEM HRSC 50 m frente a las 360 rotaciones rígidas (`0°..359°`, p-valor empírico exacto de la orientación de Torun).
  3. Rumbos geodésicos de las 3 aristas frontales digitalizadas (`Apex→V1`, `Apex→V5`, `Apex→V2`) con correspondencia fija uno a uno (`V1→Cara/teardrop`, `V5→City Square`, `V2→Tholus`).
  4. Localización explícita en HRSC `12,5 m` de la característica denominada *"teardrop"* en el flanco oriental de la Cara (doc 309 p. 83) y recalibración de la equidistancia `19,5'` (`CLM-12`).

## MARS-005B — Los montículos de la Ciudad (Crater & McDaniel, pp. 210 y 213) sobre HRSC 12,5 m
- **Insumos:** Ortoimagen HRSC `12,5 m` (`nd4.bin`), DEM HRSC `50 m`, diagramas `p. 210` (Crater) y `p. 213` (McDaniel).
- **Puntos a registrar:** Los montículos primarios de Crater (`E, A, D, B, G, O, P`) y el conjunto extendido de la grilla `√2` de McDaniel (`J, K, L, M, Q, S`, total 13 montículos etiquetados) más el catálogo automático de todos los montículos visibles en la ventana de `12 × 12 km` de la Ciudad.
- **Métricas pre-registradas:**
  1. Ángulos reales del triángulo **`E–A–D`** en proyección ortográfica HRSC `12,5 m` frente a Crater (`70,9° ± 2,9°`, `54,3° ± 2,2°`, `53,5° ± 2,2°`) y al triángulo tetraédrico ideal (`70,53°, 54,74°, 54,74°`).
  2. Ajuste rígido (4 DOF) de la grilla `√2` de McDaniel (p. 213) a las coordenadas HRSC `12,5 m`: residual RMS (m y % del paso de grilla).
  3. **Controles Monte Carlo (`N = 50.000`, `seed = 42`):**
     - Prueba fija (1 triángulo aleatorio) vs. selección múltiple (`M = 7`, `13`, `16` y catálogo automático completo de montículos HRSC en la Ciudad, $\binom{M}{3}$ triángulos) para tolerancias `Δ ∈ {1°, 2°, 3°, 5°}` y `Δ_obs`.
     - Prueba nula de ajuste a grilla `√2` sobre nubes sintéticas de `M` montículos aleatorios con la misma envolvente y separación mínima.

## MARS-005C — Experimento geológico comparativo (Cydonia vs. 6 regiones marcianas independientes)
- **Sensor único homogéneo:** Mosaico global USGS `Mars_MGS_MOLA_DEM_mosaic_global_463m.tif`.
- **Ventana idéntica para las 7 regiones:** `Δlon = 2,24°`, `Δlat = 1,69°`.
- **Regiones pre-registradas (fijadas por geomorfología de dicotomía antes de descargar):**
  1. `cydonia` — Cydonia Mensae (`40,75° N, −9,46° E`) — *objetivo*
  2. `deuteronilus_w` — Deuteronilus Mensae Oeste (`43,50° N, 21,50° E`)
  3. `deuteronilus_e` — Deuteronilus Mensae Este (`42,50° N, 28,00° E`)
  4. `protonilus_w` — Protonilus Mensae Oeste (`43,50° N, 43,00° E`)
  5. `protonilus_e` — Protonilus Mensae Este (`42,50° N, 50,50° E`)
  6. `nilosyrtis` — Nilosyrtis Mensae (`34,50° N, 67,50° E`)
  7. `phlegra_erebus` — Erebus / Phlegra Montes (`38,50° N, 163,50° E`)
- **Métricas idénticas y 100 % automáticas en las 7 regiones:**
  1. Densidad de picos con relieve `≥ 100 m` y `≥ 150 m` (anillo `2–3 km`, separación mínima `2,5 km`).
  2. Distribución de simetría bilateral a `2 km` (36 ejes cada `5°`): mejor pico (mínimo error), percentil 10 y mediana regional.
  3. Fracción de picos interiores (margen `20 km` del borde para evitar sesgo de recorte) que alcanzan tríadas `±60°` a `≤ 2,55°`, `≤ 3,0°` y `≤ 5,0°` (tanto con eje norte `±25°` como con eje libre).
  4. Prevalencia de pares equidistantes (`|d1 − d2| / d_medio ≤ 2 %` con `15 ≤ d ≤ 25 km`) y mejor error de triángulo tetraédrico `(70,53°, 54,74°, 54,74°)` entre montículos/picos locales.
