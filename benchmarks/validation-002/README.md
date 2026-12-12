# VALIDATION-002 | Calibración geográfica independiente (LORO · 60 sitios · 6 regiones)

Validación ciega estrictamente fuera de región (*Leave-One-Region-Out*, **LORO**) sobre **60 sitios reales** en **6 regiones independientes** (incluyendo **Taş Tepeler / Anatolia SE** y **Tiwanaku / Altiplano boliviano** como dos biomas nuevos), evaluando generalización geográfica con umbrales congelados, resultados agrupados por profundidad y tamaño, ablación por sensor y capa de exclusión de infraestructura moderna.

- **Script reproducible:** [scripts/validation_002.py](../../scripts/validation_002.py) (`bun run benchmark:validation:v2 -- --mode all`)
- **Manifiesto ciego (sin etiquetas):** [sites.json](sites.json)
- **Etiquetas y metadatos de profundidad/tamaño:** [ground_truth.json](ground_truth.json)
- **Resultados completos:** [results.json](results.json)
- **Perfil de calibración exportado al backend:** [calibration_profile_v2.json](calibration_profile_v2.json) (`validation-002-loro-v1`)
- **Huella SHA-256 del paquete ciego (`blind_features.json`):** `c11dd6d34de66ae49865017446e25f56f80d88281bbae8db704acff9e87064b9`

![Resumen VALIDATION-002](validation_002_summary.png)

## 1. Diseño experimental

| Parámetro | Configuración |
| --- | --- |
| Sitios totales | **60** (6 regiones × 10 sitios · 6 categorías balanceadas × 10 sitios) |
| Categorías | Monumentos visibles (10), parcialmente enterrados (10), enterrados documentados (10), formaciones naturales (10), canteras/escombros (10), infraestructura moderna (10) |
| Regiones independientes | `giza_plateau`, `saqqara_dahshur`, `caral_supe_peru`, `palmyra_syria`, `tas_tepeler_anatolia`, `tiwanaku_altiplano` |
| Validación cruzada | **LORO 6-fold**: al evaluar una región `r`, tanto el escalador robusto (medianas, MAD, covarianza) como los umbrales de clasificación (2025 y persistente 2024+2025) se congelan estrictamente en las **otras 5 regiones** |
| Órbitas SAR verificadas | Doble órbita (`ascending` + `descending`) en Perú, Siria, Anatolia, Altiplano y borde Abu Roash; `ascending` en Giza/Saqqara |
| Intervalos de confianza | Bootstrap estratificado de 1.000 iteraciones (IC 95 %) |
| Clase de abstención | `insufficient_evidence` (zona gris entre P75 natural del entrenamiento y el umbral congelado) |

## 2. Auditoría reproducible

Se completó ESA WorldCover 2021 en los 60 sitios y se excluyeron de la calibración las capas IO opcionales que sólo estaban en parte de la caché. La fusión VV conserva como ausente un par con una órbita inválida. Estas correcciones sustituyen los resultados iniciales. El perfil exportado incluye parámetros operativos del backend, cuyo rendimiento extremo a extremo queda pendiente de evaluación.

| Comparación | ROC-AUC | IC 95 % | AP | Sensibilidad | Especificidad | VP / FP / VN / FN |
|---|---:|---|---:|---:|---:|---|
| Crudo vs naturales | 0,6100 | 0,4067–0,7968 | 0,8533 | 60 % | 40 % | 18 / 6 / 4 / 12 |
| Crudo vs todos | 0,6256 | 0,4888–0,7645 | 0,6892 | 50 % | 56,7 % | 15 / 13 / 17 / 15 |
| Ajustado vs todos | 0,6211 | 0,4844–0,7611 | 0,6766 | 46,7 % | 63,3 % | 14 / 11 / 19 / 16 |
| Ajustado sólo 2025 | 0,6200 | 0,4800–0,7633 | 0,6639 | 53,3 % | 63,3 % | 16 / 11 / 19 / 14 |

AP es la precisión media. Los intervalos remuestrean sitios por clase, sin modelar dependencia regional. La muestra es balanceada por diseño. La precisión observada depende de esa prevalencia. El ajuste moderno reduce dos falsos positivos y pierde un verdadero positivo frente al crudo persistente.

## 3. Regiones retenidas

| Región | AUC crudo | AUC ajustado | Umbral ajustado | Sensibilidad | Especificidad |
|---|---:|---:|---:|---:|---:|
| Saqqara/Dahshur | 0,88 | 0,92 | 0,6387 | 80 % | 80 % |
| Palmyra | 0,68 | 0,72 | 1,1714 | 40 % | 80 % |
| Giza | 0,64 | 0,68 | 0,9593 | 60 % | 60 % |
| Caral-Supe | 0,64 | 0,64 | 0,8911 | 60 % | 40 % |
| Anatolia | 0,48 | 0,36 | 0,8795 | 40 % | 40 % |
| Altiplano | 0,48 | 0,40 | 1,3460 | 0 % | 80 % |

Hay diez sitios por región. La variación puede reflejar terreno, selección de sitios, cobertura o etiquetas. El [piloto local](../pilot-anatolia-tiwanaku/README.md) reutiliza sitios de esta muestra y no mide la generalización a regiones nuevas.

## 4. Presupuesto de revisión

[Resultados por región e identificadores](inspection.json). Ejecutar `.venv/Scripts/python.exe scripts/inspection_budget.py` tras la validación. Se ordena por puntuación fuera de región o por valor absoluto del relieve residual COP30. Se verifica la huella de las variables. Los empates en el corte detienen el análisis.

| Lugares revisados por región | Total | Azar esperado | Sólo relieve | Crudo | Ajustado |
|---|---:|---:|---:|---:|---:|
| 1 | 6 | 3 | 5 | 4 | 4 |
| 2 | 12 | 6 | 9 | 9 | 8 |
| 3 | 18 | 9 | 14 | 12 | 11 |

Sin los diez monumentos visibles, los tres métodos aciertan 6 de 12 frente a 4,78 esperados al azar. Con tres revisiones por región el ajustado recupera 9 de 18, el crudo 8 y el relieve 7. Con una, el relieve acierta 5 de 6 y ambos modelos 3. Es un análisis retrospectivo de candidatos conocidos. No hay ventaja consistente ni estimación de rendimiento en territorio sin catalogar.

## 5. Tamaño, profundidad y ablación

El ajuste recupera 5/10 visibles, 5/10 parcialmente enterrados y 4/10 etiquetados como enterrados. Se activan 6/10 controles naturales, 2/10 canteras y 3/10 infraestructuras. Por tamaño se detectan 0/2 menores de 60 m, 9/18 de 60–150 m y 5/10 mayores de 150 m. Por profundidad asignada se detectan 5/10 a 0 m, 5/10 a 0,2–1 m, 3/7 a 0,5–2 m y 1/3 a 1–3 m. Son etiquetas de trabajo con intervalos solapados. La muestra no establece un límite físico de resolución ni demuestra penetración.

Al omitir cada familia, el AUC ajustado cambia de 0,6211 a 0,5428 sin térmico, 0,5837 sin relieve, 0,6079 sin SAR y 0,6278 sin óptico. Tanto las bandas restantes como las celdas utilizables pueden variar. Los cambios son descriptivos.

## 6. Prueba siguiente

Congelar el presupuesto, comparar con relieve y fotointerpretación antes de consultar inventarios, separar polígonos completos sin reutilizar candidatos y verificar también zonas de baja puntuación. Medir hallazgos independientes por km² inspeccionado y tiempo invertido.
