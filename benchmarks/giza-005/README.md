# GIZA-005 | Informe científico de cierre provisional — Presunta segunda Esfinge

Este documento formaliza el **cierre provisional** de la investigación satelital sobre la presunta ubicación de una segunda Esfinge en la meseta de Giza (sector ONO de Keops, `~29.9800° N, 31.1272° E`), basada en la hipótesis geométrica y la presentación SAR Doppler de Filippo Biondi.

## Estado formal del expediente

| Campo | Clasificación |
| --- | --- |
| **Hipótesis evaluada** | Presunta segunda Esfinge de Giza (sector ONO) |
| **Localización** | Provisional (`29.9800° N, 31.1272° E` y 5 variantes geométricas `GEO-01`–`GEO-05`) |
| **Evidencia geométrica** | Débil (igualdades aproximadas y relaciones dependientes; error de +7,19 % en área inferior) |
| **Evidencia topográfica** | Desfavorable (sin respaldo para un montículo local de 55 m en `COP30` ni `Skadi SRTM`) |
| **Evidencia multisensor superficial** | Desfavorable (respuesta ordinaria `0.190`; `0/5` predicciones ≥ P95; menor tasa extrema de las 4 zonas) |
| **Evidencia geofísica profunda** | No evaluada (pozos de 20–30 m y corredores profundos fuera del alcance físico de sensores públicos) |
| **Prioridad de investigación** | **Baja** |
| **Estado** | **Archivada provisionalmente** |
| **Reapertura** | Condicionada a nueva evidencia verificable |

## Resumen acumulado de las investigaciones

| Fase | Documento | Resultado principal | Implicación científica |
| --- | --- | --- | --- |
| **GIZA-001** | [Piloto descriptivo](../giza-001/README.md) | Contraste multisensor superficial preliminar en ventanas de 300–450 m | Justificó investigar con controles |
| **GIZA-002** | [Relieve y geometría](../giza-002/README.md) | Ausencia de elevación local de 55 m (`COP30` y `Skadi`); auditoría geométrica | Debilita la descripción topográfica y la predicción exacta |
| **GIZA-003** | [Barrido espacial 20 m](../giza-003/README.md) | `0/5` predicciones coinciden a 60–90 m; 59,2 % de traslaciones en referencias hallan coincidencias | Debilita la convergencia espacial local |
| **GIZA-004** | [Motor calibrado v2](../giza-004/README.md) | Score central `0.190` (`P95 = 1.261`, `P98 = 1.577`); `0/5` ≥ P95; Sector A = escarpe `9.98°`; Sectores B y C = fondo ordinario | Descarta excepcionalidad superficial con sensores públicos |
| **VALIDATION-001** | [Calibración ciega](../validation-001/README.md) | `ROC-AUC = 0.833` *out-of-time* (2025) vs naturales; identifica falsos positivos por infraestructura moderna | Contextualiza alcance y límites del instrumento |

## Veredicto separado por afirmación

| Afirmación | Veredicto actual |
| --- | --- |
| La geometría demuestra una segunda Esfinge | Sin sustento suficiente |
| Correlación geométrica independiente del 100 % | Contradicha por auditoría geométrica (`+7,19 %` y redundancia angular) |
| Montículo local de 55 m en el objetivo | Fuertemente contradicho (`COP30` y `Skadi`) |
| Firma superficial satelital excepcional | Sin respaldo experimental (`0.190` vs `P95 = 1.261`) |
| Montículo compuesto de arena cementada | Indeterminado con sensores públicos |
| Tres pozos verticales / corredores subterráneos profundos | Fuera del alcance físico del instrumental actual |
| Método Doppler X-band para tomografía profunda | Sin validación independiente (requiere rama experimental SLC aparte) |
| Existencia de una segunda Esfinge en esa ubicación | **Hipótesis seriamente debilitada** *(no se afirma imposibilidad absoluta, pero no justifica prioridad)* |

## Criterios científicos de reapertura

Seguir ajustando ventanas o signos sobre las mismas coordenadas incrementa el riesgo de *data dredging* y coincidencias accidentales. Este expediente solo se reabrirá si se dispone de al menos uno de los siguientes elementos independientes:

1. Coordenadas geográficas oficiales con incertidumbre declarada publicadas por Biondi / Piras.
2. Productos SAR complejos (SLC) originales con metadatos completos de adquisición y geometría de órbita.
3. Tomogramas georreferenciados con protocolo reproducible e incertidumbre cuantificada.
4. Modelos digitales de elevación independientes de alta resolución (LiDAR / fotogrametría submétrica).
5. Mediciones geofísicas terrestres (GPR de baja frecuencia, ERT, sísmica o microgravimetría).
6. Evidencia arqueológica de campo o publicación revisada por pares reproducible.

Ver registro estructurado en [closure.json](closure.json).
