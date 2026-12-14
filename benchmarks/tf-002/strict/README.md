# TF-002 · Decisión de seguimiento

Con la caché de TF-002 y deep_probe, ejecutar `python scripts/tf_002_strict.py` antes de cualquier seguimiento. [Auditoría](audit.json) de las 61 celdas, incluidas las que no entraron en el ranking de 20. Cero pasaron. En la prueba nocturna 47 no alcanzaron el criterio y 14 tuvieron cobertura o controles insuficientes. Las razones entre pruebas se superponen.

El script solo usa archivos locales. Si no hay casos en manual_review, detener la campaña. Si los hay, revisar infraestructura, relieve, materiales y artefactos de sensor antes de autorizar más adquisiciones. Los scripts de descarga siguen siendo independientes.

Se aplicó el método de controles del seguimiento con distancia ponderada máxima 2, hasta 40 vecinos y al menos 15 válidos por fecha. Cada vector contiene contraste local, diferencia frente a la mediana de controles, dispersión robusta (1,4826 × desviación absoluta mediana) y cantidad de controles. null indica insuficiencia.

Se exige una diferencia mínima de tres dispersiones robustas en cada prueba y además

- ECOSTRESS con al menos cuatro noches válidas de dos estaciones. En al menos 80 % de las válidas y en ambas estaciones, contraste y diferencia frente a controles de al menos +1 K.
- Landsat con contraste positivo y exceso frente a controles de al menos 1 K en las tres fechas originales.
- VV con signo coherente local y frente a controles, separado al menos 2 dB de los controles en las tres tomas ascendentes y la descendente de órbita 96.

Son umbrales de priorización elegidos después del primer análisis. Favorecen calor persistente con contraste radar y pueden perder señales frías, transitorias o de otra clase. No identifican materiales ni prueban un origen. TF-002-01 queda archivado por falta de exceso nocturno. Los extremos de años distintos no miden una oscilación diaria.
