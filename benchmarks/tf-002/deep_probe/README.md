# TF-002-01 · Pruebas físicas decisivas (Noche ECOSTRESS · SAR Descendente · Mineralogía SWIR)

Investigación de profundización sobre el candidato **`TF-002-01` (`28.289490, -16.689270`)** en Tenerife (entorno volcánico del Teide), evaluado contra exactamente los mismos **20 controles de terreno** de [followup/results.json](../followup/results.json) mediante tres pruebas físicas independientes para separar **actividad geotérmica / subsuperficial** de **baja inercia térmica de un depósito superficial de pumita/piroclastos**.

- **Script reproducible:** [scripts/tf_002_deep_probe.py](../../../scripts/tf_002_deep_probe.py)
- **Resultados completos y trazabilidad:** [results.json](results.json)

![Pruebas físicas decisivas TF-002-01](deep_probe.png)

## 1. Prueba decisiva #1 — Térmica NOCTURNA real (`NASA ECOSTRESS` v002 L2T_LSTE, 70 m)

Mientras que de **día** (`Landsat`, 11/11 observaciones) el punto estaba **+5,49 °C a +8,07 °C más caliente** en verano que su entorno, de **noche** (`ECOSTRESS 70 m`, madrugada 00:44–05:53 UTC) **la señal se invierte por completo**: en **5 de 5 noches válidas** el punto está **más frío** que su entorno inmediato (`0/5` más caliente).

| Fecha (UTC) | Estación | Contraste `TF-002-01` (°C) | Mediana 20 controles (°C) | Controles más fríos | Emisividad `EmisWB` (obj. / ctrl.) |
| --- | --- | :---: | :---: | :---: | :---: |
| `2023-08-19 05:53` | Noche verano | **−1,31 °C** | −0,19 °C | `1/20` | `0,942 / 0,953` |
| `2024-06-18 05:41` | Noche verano | **−1,58 °C** | −0,01 °C | `1/20` | `0,959 / 0,963` |
| `2023-01-02 00:44` | Noche invierno | **−0,01 °C** | −0,04 °C | `11/20` | — |
| `2024-01-22 01:08` | Noche invierno | **−0,76 °C** | −0,03 °C | `2/20` | — |
| `2025-01-13 03:31` | Noche invierno | **−0,31 °C** | −0,04 °C | `5/20` | — |

**Interpretación física:**
- **Descarta fuente geotérmica localizada o fumarola caliente** (que mantendría exceso térmico positivo de noche).
- Demuestra **baja inercia térmica extrema**: amplitud térmica diurna relativa de **~9,7 °C** en verano (`+8,07 °C` de día → `−1,58 °C` de noche), firma clásica de un **material poroso y aislante térmico** (pumita / piedra pómez / ceniza volcánica fina suelta).

## 2. Prueba decisiva #2 — SAR Doble Órbita (`Sentinel-1 RTC` Descendente track 96 vs. Ascendente track 162)

| Órbita y polarización | Contraste `TF-002-01` (dB) | Mediana 20 controles (dB) | Controles más bajos |
| --- | :---: | :---: | :---: |
| Ascendente `VV` (track 162, mediana 2019–2025) | **−6,85 dB** | −0,02 dB | `0/20` |
| Ascendente `VH` (track 162, mediana 2019–2025) | **−6,46 dB** | −0,15 dB | `0/20` |
| **Descendente `VV` (track 96, 2023)** | **−5,44 dB** | +0,16 dB | **`0/20`** |
| **Descendente `VH` (track 96, 2023)** | **−4,61 dB** | −0,34 dB | **`0/20`** |

**Interpretación física:**
- **Descarta sombra radar o efecto geométrico de ladera**: el mínimo absoluto de retorno persiste en **ambas geometrías de iluminación opuestas** (`ascendente` y `descendente`) y en ambas polarizaciones (`VV` y `VH`).
- Confirma una **superficie intrínsecamente lisa y/o altamente porosa-absorbente en banda C (5,6 cm)**, consistente con un manto fino y uniforme de piroclastos/pómez.

## 3. Prueba decisiva #3 — Albedo y Mineralogía `Sentinel-2 L2A` (`S2B_20240718`, 1,16 % nubes)

| Indicador espectral | `TF-002-01` | Mediana 19 controles | Controles por debajo | Interpretación |
| --- | :---: | :---: | :---: | --- |
| Albedo visible `(B02+B03+B04)/3` | **0,2586** | 0,2157 | `17/19` | Material superficial **más claro** (pumita/ceniza clara) |
| Ratio arcillas / alteración `B11/B12` | **1,0237** | 1,0773 | **`0/19`** *(mínimo)* | **Sin alteración hidrotermal/arcillas fumarólicas** |
| Óxidos de hierro `B04/B02` | **1,3841** | 1,2838 | `17/19` | Tono amarillento/ocráceo de pómez oxidada |
| Humedad `NDMI` | **−0,0244** | −0,0664 | `18/19` | Suelo seco (sin anomalía húmeda) |
| Vegetación `NDVI` | **0,0714** | 0,0695 | `11/19` | Prácticamente desprovisto de vegetación |

## 4. Veredicto físico actualizado

```yaml
candidate: TF-002-01
status: RESOLVED_NATURAL_PYROCLASTIC_LOW_THERMAL_INERTIA
daytime_summer_contrast: "+5.49 to +8.07 C (11/11 warmer)"
nighttime_ecostress_contrast: "-0.01 to -1.58 C (5/5 colder, 0/5 warmer)"
sar_both_orbits: "lowest of 20 controls in BOTH ascending (trk 162) & descending (trk 96)"
swir_hydrothermal_B11_B12: "lowest of 19 controls (1.024 vs 1.077 -> no hydrothermal alteration)"
most_likely_physical_origin: "Unconsolidated fine pumice / pyroclastic ash pocket (high albedo, ultra-low thermal inertia, radar-smooth porous surface)"
geothermal_or_artificial_hypothesis: "REFUTED_BY_NIGHTTIME_INVERSION"
research_priority: LOW_CLOSED_AS_NATURAL_BENCHMARK
```
