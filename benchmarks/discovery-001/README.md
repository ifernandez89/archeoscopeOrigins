# DISCOVERY-001 | Prospección territorial sin fichas en la selección

**Decisión de inversión.** Pausar el detector generalista. En 75 km² la fusión recuperó una ficha, igual que el relieve y el sorteo. No ganó en ninguna región ni obtuvo el 25 % de mejora. El ensayo formal quedó incompleto por cobertura. Los datos tampoco permiten declarar inútil el método para cualquier paisaje.

## Qué se congeló

[Protocolo](protocol.md), [diseño](design.json), [escenas](scenes.json) y [huella](freeze.json) se guardaron en el commit 7139bad antes de consultar las fichas. La selección usó exclusivamente variables físicas. No se sustituyeron regiones ni se cambiaron radios. El inventario utilizado es el [Sites and Monuments Record del National Monuments Service de Irlanda](https://data.gov.ie/en_GB/dataset/national-monuments-service-archaeological-survey-of-ireland), consultado por [servicio espacial](https://services-eu1.arcgis.com/HyjXgkV6KGMSF3jt/arcgis/rest/services/SMROpenData/FeatureServer/0). Se eligieron tres polígonos nuevos de la misma jurisdicción para usar una fuente uniforme. La exhaustividad del catálogo no ha sido verificada.

El motor usa la distancia robusta persistente del perfil crudo de VALIDATION-002, sin entrenamiento nuevo, morfología ni información moderna para ordenar. Las ocho variables son VV, VH/VV, B08, B11, B12, B11/B12, contraste térmico y relieve. En esta ejecución térmico usa mayo–septiembre. Se exigieron los cuatro contrastes ópticos, relieve y seis variables comunes. Cada cuadrado tuvo 10.000 centros cada 50 m. Se eligieron 20 puntos por método y región sobre la misma máscara, con separación mínima de 250 m. Los bordes usan contexto exterior. El crédito es uno a uno a distancia ≤ 100 m.

## Resultado congelado

| Región | Cobertura | Fichas | Alcanzables | Fusión | Relieve | Azar fijo |
|---|---:|---:|---:|---:|---:|---:|
| Clare | 98,16 % | 8 | 8 | 0 | 0 | 0 |
| Roscommon | 57,11 % | 66 | 20 | 1 | 1 | 1 |
| Tipperary | 100 % | 37 | 37 | 0 | 0 | 0 |
| Total | 85,09 % | 111 | 65 | 1 | 1 | 1 |

La recuperación agrupada es 1/111 (0,90 %), la precisión documental 1/60 (1,67 %) y el rendimiento 0,0133 coincidencias/km² nominal para cada método. Los tres aciertos pertenecen a la región bajo el mínimo de 70 %. En las dos que sí cumplen, todos quedaron en cero. No se excluyeron del denominador fichas pequeñas o sin expresión superficial. La evaluación no resuelve la sensibilidad para caminos o paleocauces por separado.

El control de cobertura posterior encontró 5.714 centros B11 utilizables en Roscommon en 2024 y 9.829 en 2025. La máscara conjunta dejó 46 fichas fuera del alcance de cualquier centro admisible. Alcanzable significa que existe al menos una celda a ≤ 100 m, sin considerar el presupuesto ni otros candidatos. El análisis adicional de [10.000 sorteos](null.json) conserva máscara, presupuesto y separación. Esperanza de 1,5871 coincidencias, mediana 1, percentiles 2,5–97,5 de 0 a 4 y 80,24 % de sorteos con al menos una. Es una comparación descriptiva posterior.

WorldCover marcó una alerta de entorno construido entre los puntos sin ficha de la fusión y cero en los otros métodos. Ni la ausencia documental ni esa alerta prueban un falso positivo moderno. La fotointerpretación independiente y la comprobación de campo siguen pendientes. No se afirma ningún descubrimiento.

## Reproducción y revisión externa

Desde la raíz con Python del proyecto y Bun. El primer comando y la primera consulta del SMR requieren red. La huella incluye entradas, reglas, perfil y puntos. Los recortes y registros individuales permanecen en cache/discovery-001. Una actualización del SMR podría modificar el cruce. Las huellas del inventario figuran por región en [results.json](results.json).

~~~powershell
bun run discovery:acquire
bun run discovery:freeze
bun run discovery:evaluate
bun run discovery:null
bun run discovery:review
~~~

Entregar únicamente la carpeta local cache/discovery-001/review y las instrucciones siguientes a un intérprete que no haya consultado inventarios ni resultados. Hay seis GeoTIFF RGB de Sentinel-2, dos por región, y matrices de identificadores y elegibilidad. Las filas de ambas matrices van de sur a norte, cada celda de 50 m corresponde a 5 × 5 píxeles de 10 m. En un visor con norte arriba la primera fila de imagen corresponde a la última fila de la matriz. Usar el mismo presupuesto de veinte celdas elegibles por zona y 250 m de separación. Registrar un JSON con claves clare, roscommon y tipperary, cada una con una lista de 20 enteros, fecharlo y fijar su huella antes del cruce. Ejecutar bun run discovery:evaluate -- --photo ruta.json para producir reviewed.json sin cambiar la primera evaluación. El programa comprueba las restricciones espaciales. La independencia del intérprete requiere verificación humana.

## Recomendación

No optimizar sobre esos cuadrados. Para una decisión futura sobre descubrimiento, exigir cobertura suficiente antes de abrir inventarios, referencias aptas para la resolución e interpretación independiente. La siguiente inversión propuesta es una [biblioteca de campañas](../retrospective/README.md), con polígonos y controles documentados.
