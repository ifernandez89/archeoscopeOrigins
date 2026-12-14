# TF-002-01 · Contraste estacional

El centro (28.289490, −16.689270) se mantuvo fijo. Se reprodujo el puntaje 4,640 antes de evaluar otras fechas. Se eligió una escena Landsat 8/9 L2SP por ventana según nubosidad de escena. La toma de enero de 2018 quedó sin contraste válido. Cada valor compara la celda de 100 m con su propio anillo según TF-001. Las diferencias en K equivalen a diferencias en °C.

| Fecha | Diferencia °C | Mediana controles °C | Controles con menor contraste / válidos |
|---|---:|---:|---:|
| 2020-02-05 | 3,35 | 0,73 | 17/18 |
| 2021-02-23 | 2,13 | 0,87 | 14/18 |
| 2023-01-20 | 0,77 | −0,08 | 8/9 |
| 2024-01-31 | 2,95 | 0,61 | 17/18 |
| 2025-01-09 | 1,33 | 0,53 | 13/13 |
| 2020-08-15 | 8,07 | 1,42 | 20/20 |
| 2023-08-16 | 5,49 | 1,04 | 18/18 |
| 2024-08-18 | 5,78 | 0,84 | 18/18 |

Los 20 controles se eligieron por distancia euclídea ponderada sobre altitud, relieve, gradientes este y sur y fracciones de suelo desnudo y árboles en celda y anillo. Escalas respectivas de 300 m, 40 m, 20 m por celda en cada eje y 0,25 por fracción. Separación mínima de 800 m al objetivo y 500 m entre controles. Se exigió elegibilidad TF-002 y diferencia de altitud de hasta 500 m. Se conservó el mismo grupo con pérdidas por fecha. El relieve local del objetivo (73 m) supera la mediana de controles (53 m). Las diferencias de orientación, materiales y cobertura no están completamente controladas.

![Comparación centrada en el objetivo](detail.png)

El recuadro es la celda analizada. Ortofoto PNOA © IGN España. Para visualizar, el panel central usa la mediana de los tres agostos tras restar a cada imagen su mediana en 600 × 600 m, una referencia distinta del anillo de la tabla. A la derecha, mediana VV de las tres tomas originales. El retorno VH fue también inferior a todos los controles en las tres tomas. Ambas polarizaciones provienen de las mismas adquisiciones.

La coincidencia con suelo expuesto y la mayor intensidad estival favorecen investigar primero la superficie. Sin mediciones nocturnas, humedad, litología ni verificación de campo, no se puede aislar un flujo de calor interno. La selección previa del máximo regional y las fechas escasas impiden interpretar los rangos como significación estadística.

Con la caché TF-002 preparada, ejecutar `python scripts/tf_002_followup.py --fetch` y luego `python scripts/tf_002_followup.py`. [Resultados, controles en índices de grilla y hashes](results.json). Una nueva descarga puede cambiar la selección si se actualiza el catálogo.
