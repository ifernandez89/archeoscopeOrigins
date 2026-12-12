# GIZA-004 | Motor espacial calibrado v2 y auditoría física de sectores

Re-evaluación de la meseta de Giza eliminando los dos sesgos metodológicos identificados en [GIZA-003](../giza-003/README.md): la fijación post-hoc de signos (`VV+, VH+, B08-, B11-`) y la ausencia de umbral de magnitud (`score > 0`).

![Mapas calibrados GIZA-004](mapa_giza004.png)

## Mejoras incorporadas (motor v2)

1. **Sin sesgo de signo (Mahalanobis robusto + persistencia interanual):** cada banda se estandariza con mediana y MAD (`1.4826 × MAD`) ajustados estrictamente sobre las tres zonas de referencia de 2024 (`GIZA_001`, `GIZA_002`, `GIZA_004`, excluyendo el candidato `GIZA_003`). La distancia multivariada ajustada por covarianza (`ridge = 0.25`) detecta tanto estructuras en foso/excavadas como estructuras enterradas o en montículo, exigiendo coherencia de signo entre 2024 y 2025.
2. **SAR en dB + despolarización `VH/VV` + corrección de pendiente topográfica:** la búsqueda STAC de `sentinel-1-rtc` (2022–2026) confirmó que sobre Giza solo existe órbita **ascendente (track 58)**; por ello se incorporó la relación `VH_dB − VV_dB` y la regresión del `VV` contra la componente de pendiente orientada al haz radar (`look_facing` desde `COP30`).
3. **Mineralogía SWIR (`B12` y `B11/B12`) + inercia térmica estacional (`Landsat-9 lwir11`):** se incorporaron `Sentinel-2 B12`, el ratio mineral `B11/B12` y el contraste térmico verano menos invierno (`febrero` vs `junio–julio` en 2024 y 2025).
4. **Umbrales de magnitud no circulares:** `P95 = 1.261` y `P98 = 1.577` derivados únicamente de las tres zonas de referencia.

## Resultados principales (3.844 posiciones × 2 años)

| Zona | Score centro (0,0) | Máx ≤ 60 m | Máximo grilla | Celdas ≥ P95 (%) | Celdas ≥ P98 (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `GIZA_001` Cementerio Occidental | 0.250 | 0.527 | **2.570** `(300, −20)` | 5.20 % | 2.60 % |
| `GIZA_002` Meseta occidental | 0.746 | 1.008 | 1.977 `(−140, 220)` | 5.52 % | 2.29 % |
| `GIZA_003` Candidato ONO | **0.190** | **0.523** | **1.705** `(−200, −200)` | **3.54 %** | **0.42 %** |
| `GIZA_004` Gran Esfinge | 0.387 | 0.728 | 2.313 `(40, −240)` | 4.37 % | 1.14 % |

- El candidato `GIZA_003` presenta el **menor score central** (`0.190`), el **menor máximo** (`1.705`) y la **menor proporción de celdas extremas** (`0.42 %` ≥ P98, apenas 4 de 961 celdas, todas sobre el borde de escarpe/cantera del SO).
- Las cinco variantes geométricas (`GEO-01` a `GEO-05`) obtienen scores entre **`0.150` y `0.322`** (`0/5` superan P95 o P98).

## Auditoría física de los Sectores A, B y C de GIZA-003

| Sector | Posición (m) | Score calibrado | ≥ P95 / P98 | Relieve residual | Pendiente | VV dB (corr.) | `B11/B12` | ΔT estacional |
| --- | --- | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| **Sector A (SO)** | `(−260, −140)` | 1.070 | No / No | **+5.50 m** | **9.98°** | +4.26 dB | +0.0164 | +0.32 K |
| **Sector B (N)** | `(0, +200)` | 0.558 | No / No | +3.54 m | 4.76° | −0.37 dB | +0.0081 | +0.18 K |
| **Sector C (SE)** | `(180, −100)` | **0.407** | No / No | +0.79 m | 3.15° | +1.20 dB | +0.0009 | +0.18 K |
| **Centro candidato** | `(0, 0)` | 0.190 | No / No | −2.09 m | 5.00° | −0.57 dB | +0.0010 | +0.36 K |

- **Sector A:** coincide con el escarpe más empinado de la grilla (`+5.50 m`, pendiente `9.98°`) y un fuerte contraste mineral `B11/B12` (+0.0164) compatible con afloramiento de caliza/cantera expuesta; aun así queda por debajo de `P95` (`1.261`).
- **Sector B y Sector C:** al aplicar distancia multivariada sin sesgo de signo, `B12` y contraste térmico estacional, **ambos colapsan al rango ordinario de fondo** (`0.558` y `0.407`). Ninguno justifica inferir una estructura monumental oculta.

## Reproducción

```powershell
bun run benchmark:giza:v4 -- --acquire
```

Artefactos: [manifest.json](manifest.json) · [summary.json](summary.json) · [sectors.json](sectors.json) · [código](../../scripts/giza_004.py) · [motor espacial](../../scripts/spatial_engine.py).
