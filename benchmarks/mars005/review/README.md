# MARS-005 · Revisión de los resultados

Ejecutar desde la raíz `python scripts/mars005_review.py`. Se usan los centros redondeados del JSON de B y la ortoimagen ND4. El gráfico regional resume el JSON de C. No se repitieron los sorteos originales ni la digitalización de A.

## ¿Cuánto depende el ajuste de la selección de puntos?

El ajuste por mínimos cuadrados en coordenadas complejas permite escala uniforme, giro y traslación. La reproducción da 129,08 m con seis etiquetas y 197,96 m con siete. Se ocultó una etiqueta por vez y se ajustó la plantilla a las restantes. El test de siete puntos da errores de 19–128 m para E, D, A, B y G, y de 579 y 599 m para O y P. El modelo y las identidades ya eran conocidos. Es validación interna exploratoria.

Se repitió el detector de diferencias de gaussianas de B a 25 m. Hay 35 máximos. Cinco centros visuales tienen una detección a menos de 100 m (criterio exploratorio). B y O quedan a 1392 y 1360 m. O se definió por un borde oscuro. La falta de coincidencia no determina si hay un montículo. Usando las cinco detecciones asociadas a etiquetas conocidas, la plantilla sitúa B a 81 m y O a 578 m del centro visual.

Al aplicar a los 35 candidatos reales la búsqueda de B (pares E–A entre 2 y 8 km, asignación sucesiva al vecino más próximo disponible y reajuste), se obtiene otra configuración. Los errores relativos de seis y siete nodos son 15,99 % y 21,00 %, frente a medianas simuladas de 14,81 % y 23,20 %. Esta búsqueda es aproximada. No reproduce el ajuste de los puntos históricos y tampoco demuestra que sea imposible. En checks.json la entrada auto_best_rel_rms_m_offsets guarda fracción de error, RMS en metros y distancias a las etiquetas originales en orden D B E A G P [O].

## Inferencia

Las simulaciones fijan el número de puntos y los distribuyen uniformemente en la envolvente de las siete etiquetas, sin separación mínima. El catálogo automático usa una zona de 14,5 × 9,5 km. El protocolo indicaba 12 × 12 km, separación mínima y 13 etiquetas. Faltan J, K, L, M, Q y S. No se verificó la fecha del protocolo. En 300 sorteos, un acierto da un intervalo binomial exacto bilateral del 95 % de 0,0084 % a 1,843 %. Cero aciertos dan un límite superior unilateral del 95 % de 0,994 %. Estos intervalos describen solo el muestreo bajo ese modelo.

A compara una orientación ya ajustada al terreno con rotaciones que no repiten la selección de anclas. Su puesto 16 de 360 es descriptivo. C compara siete ventanas con densidades distintas, usa métricas diferentes de B y no permite extrapolar a todo Marte.

La prueba siguiente debería fijar las coordenadas previstas para los seis nodos adicionales antes de identificarlos, conservar las ausencias, usar criterios iguales en controles y objetivo y repetir toda la búsqueda en terrenos comparables. Si esos nodos ya se inspeccionaron, reservar otra imagen o un conjunto independiente para la evaluación.

## Reproducción de la lámina

Desde la raíz, con Python, requests, NumPy, SciPy y Matplotlib, ejecutar `python scripts/mars002_fetch.py` y luego `python scripts/mars005_plate.py`. El primer script obtiene el modelo y el recorte de la [órbita 3253](https://pds-geosciences.wustl.edu/mex/mex-m-hrsc-5-refdr-dtm-v1/mexhrs_2001/data/3253/) y valida SHA-256. El segundo recalcula los controles y genera [PNG](punto-b.png) y [PDF](punto-b.pdf). B y O quedan fuera del ajuste de cinco puntos. Se emplean los centros históricos para asociar los otros cinco a los máximos de brillo. El cálculo conserva la convención de píxeles de MARS-005B. La distancia de 81 m es un residuo geométrico, sin estimación de precisión absoluta. La ampliación muestra los píxeles nativos y el brillo con contraste lineal.

Los controles publicados aquí son exploratorios. Para recalcular C desde cero se requiere también el recorte MOLA de Cydonia y acceso a USGS. Los scripts A y B usan insumos de MARS-002 y resultados previos de MARS-004.
