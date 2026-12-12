# VALIDATION-001 | Calibración arqueológica ciega multi-sitio (*out-of-time*)

Evaluación ciega y reproducible de la capacidad real de **ArcheoScope Origins** (motor espacial calibrado v2) para distinguir sitios arqueológicos documentados de controles naturales y confusores humanos modernos en ambientes áridos (Egipto, Perú y Siria).

- **SHA-256 de features ciegas congeladas:** `9e0b96a5f10f86d042f0458e758504abf563ad3b14abcee8560743c9085c4c66`
- **Perfil de calibración exportado al backend:** [calibration_profile.json](calibration_profile.json)

![Curvas ROC y distribuciones por clase](roc_and_distributions.png)

## Protocolo ciego y *split* temporal (*out-of-time*)

1. **Separación de etiquetas:** [sites.json](sites.json) contiene únicamente `VAL_001`–`VAL_018` y coordenadas `(lat, lon)`. [ground_truth.json](ground_truth.json) se lee únicamente en `--mode evaluate`, tras congelar y verificar el `SHA-256` de `blind_features.json`.
2. **Muestra balanceada (18 sitios en 4 regiones áridas, 3 clases de 6 sitios):**
   - **6 positivos arqueológicos** de morfologías distintas: foso tallado en roca (*Gran Esfinge*), mastabas enterradas (*Cementerio Occidental*), piedra monumental (*Saqqara*, *Palmyra*), monumento parcialmente enterrado en arena (*Abusir*) y arquitectura tierra/piedra (*Caral-Supe*).
   - **6 controles negativos naturales** en las mismas formaciones geológicas (crestas de caliza Mokattam, afloramientos de Abu Roash, llanura de arena, wadis, piedemonte árido en Supe y estepa siria).
   - **6 confusores humanos modernos** (canteras modernas, rutas/compuestos, bordes agrícolas/canales, márgenes urbanos).
3. **Sensores y doble órbita:** `COP30` (relieve sin tendencia planar), `Sentinel-1 RTC` en dB + `VH/VV` (con **fusión ascendente + descendente** automática en Perú, Siria y Abu Roash, y corrección por pendiente en órbita simple), `Sentinel-2 L2A` (`B08`, `B11`, `B12`, `B11/B12`) y `Landsat-8/9` (`lwir11` verano).
4. **Calibración *out-of-time*:** la mediana, el MAD, la matriz de covarianza regularizada (`ridge = 0.30`) y el umbral óptimo (`1.0397`) se ajustaron **exclusivamente sobre 2024** y se evaluaron a ciegas sobre **2025 reservado**.

## Resultados cuantitativos

| Evaluación | ROC-AUC | PR-AUC | Sensibilidad (TPR) | Especificidad (TNR) | FPR | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Calibración 2024** · Positivos vs Naturales | 0.9444 | 0.9583 | 0.8333 (5/6) | 1.0000 (6/6) | 0.0000 | 0.9091 |
| ***Held-out* 2025 (ciego)** · Positivos vs Naturales | **0.8333** | **0.8965** | **0.8333** (5/6) | **0.6667** (4/6) | 0.3333 | 0.7692 |
| ***Held-out* 2025 (ciego)** · Positivos vs Todos (Nat + Mod) | **0.7778** | **0.6236** | 0.8333 (5/6) | 0.5000 (6/12) | 0.5000 | 0.5882 |
| **Persistente 2024+2025** · Positivos vs Naturales | **0.9722** | **0.9762** | **1.0000** (6/6) | **0.8333** (5/6) | **0.1667** | **0.9231** |
| **Persistente 2024+2025** · Positivos vs Todos | **0.8472** | **0.6496** | **0.8333** (5/6) | **0.8333** (10/12) | **0.1667** | **0.7692** |
| *Baseline* regla fija `GIZA-003` (`VV+, VH+, B08-, B11-`) vs Nat | 0.1944 | 0.3994 | **0.0000** (0/6) | 0.8333 (5/6) | 0.1667 | 0.0000 |

### Distribución por clase (score persistente 2024–2025)

| Clase | n | Mediana 2025 | Mediana persistente | Rango persistente |
| --- | ---: | ---: | ---: | :---: |
| `archaeological_positive` | 6 | **1.7475** | **1.2283** | `[0.7255 .. 3.1454]` |
| `modern_confounder` | 6 | 1.1783 | 0.6620 | `[0.3766 .. 4.9326]` |
| `natural_control` | 6 | 0.9904 | **0.5834** | `[0.4075 .. 0.7880]` |

## Resultados por sitio

| ID | Sitio | Clase | Doble órbita 2025 | Score 2024 | Score 2025 | Coinc. signos | Persistente | Regla fija GIZA-003 |
| --- | --- | --- | :---: | ---: | ---: | ---: | ---: | ---: |
| `VAL_001` | Great Sphinx of Giza | Positivo | No | 2.753 | 1.790 | 0.625 | **1.119** | −2.034 |
| `VAL_002` | Giza Western Cemetery Mastabas | Positivo | No | 0.951 | 0.829 | 0.875 | **0.726** | −3.000 |
| `VAL_003` | Saqqara Step Pyramid Complex | Positivo | No | 3.145 | 3.918 | 1.000 | **3.145** | −1.399 |
| `VAL_004` | Abusir Pyramid Complex | Positivo | No | 2.786 | 1.338 | 1.000 | **1.338** | −3.070 |
| `VAL_005` | Caral-Supe Monumental Zone | Positivo | **Sí** | 1.040 | 1.705 | 1.000 | **1.040** | −3.286 |
| `VAL_006` | Palmyra Monumental Ruins | Positivo | **Sí** | 2.116 | 2.046 | 0.875 | **1.790** | −0.502 |
| `VAL_007` | Giza Far-West Limestone Ridge | Natural | No | 0.901 | 1.313 | 0.875 | 0.788 | +0.451 |
| `VAL_008` | Abu Roash West Desert Outcrop | Natural | **Sí** | 0.999 | 1.001 | 0.625 | 0.625 | −0.085 |
| `VAL_009` | Saqqara West Sand Plain | Natural | No | 0.824 | 0.543 | 0.750 | 0.408 | −0.958 |
| `VAL_010` | Dahshur West Wadi/Escarpment | Natural | No | 0.607 | 0.980 | 0.875 | 0.531 | −2.137 |
| `VAL_011` | Supe South Arid Foothills | Natural | **Sí** | 0.868 | 0.927 | 0.625 | 0.542 | −1.149 |
| `VAL_012` | Syrian Desert Steppe | Natural | **Sí** | 1.028 | 1.543 | 0.625 | 0.643 | −1.444 |
| `VAL_013` | Giza SW Disturbed Margin | Confusor | No | 0.674 | 1.375 | 0.625 | 0.421 | −1.846 |
| `VAL_014` | 6th of October Highway/Compound | Confusor | No | 0.979 | 1.136 | 0.875 | 0.857 | −1.612 |
| `VAL_015` | Cairo-Fayoum Modern Quarry | Confusor | No | 1.032 | 0.502 | 0.750 | 0.377 | −1.120 |
| `VAL_016` | Saqqara East Canal/Settlement Edge | Confusor | No | 2.498 | 1.221 | 1.000 | **1.221** | −4.898 |
| `VAL_017` | Supe Valley Modern Road/Agri Margin | Confusor | **Sí** | 5.637 | 5.717 | 0.875 | **4.933** | +0.856 |
| `VAL_018` | Tadmor Modern Town/Quarry Edge | Confusor | **Sí** | 0.791 | 0.534 | 0.875 | 0.468 | −0.784 |

## Conclusiones de calibración y limitaciones metodológicas

1. **Eliminar el sesgo de signo mejora drásticamente el rendimiento, con solapamiento parcial:** la regla fija de `GIZA-003` obtuvo sensibilidad `0 %` (`0/6`, AUC `0.19`) porque monumentos reales tienen firmas de signo distinto según su morfología. El motor calibrado sin sesgo de signo alcanza **AUC `0.833` *out-of-time* (2025 con umbral congelado en 2024)** frente a controles naturales. Existe un **pequeño solapamiento** en los scores persistentes entre positivos arqueológicos (`0.7255–3.1454`) y controles naturales (`0.4075–0.7880`).
2. **Métricas persistentes como resultado exploratorio:** en `validation_001.py`, las métricas de la fila *Persistente 2024+2025* (`AUC 0.972`) ajustan el umbral sobre la propia muestra evaluada; la referencia conservadora válida de este benchmark es la fila ***Held-out* 2025** (`AUC 0.833` vs naturales, `0.778` vs todos).
3. **Generalización geográfica pendiente (abordada en `VALIDATION-002`):** el *split* temporal evalúa los mismos 18 sitios en un año reservado, pero no mide generalización a regiones geográficas nunca vistas. Tampoco deben compararse directamente scores absolutos entre `GIZA-004` y `VALIDATION-001` sin idéntica calibración y conjunto de variables.
4. **Los confusores modernos son el principal origen de falsos positivos:** bordes agrícolas/canales (`VAL_016 = 1.221`) y carreteras/márgenes rurales modernos (`VAL_017 = 4.933`) producen anomalías persistentes intensas. Por eso el detector satelital debe combinarse siempre con la capa de exclusión de infraestructura moderna (`backend/anti_signals/modern_exclusion.py`), evaluada formalmente en [VALIDATION-002](../validation-002/README.md).

## Reproducción

```powershell
bun run benchmark:validation -- --mode acquire
bun run benchmark:validation -- --mode blind
bun run benchmark:validation -- --mode evaluate
```

Artefactos: [sites.json](sites.json) · [ground_truth.json](ground_truth.json) · [results.json](results.json) · [calibration_profile.json](calibration_profile.json) · [código](../../scripts/validation_001.py).
