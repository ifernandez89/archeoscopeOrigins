# VALIDATION-003 | ¿Mejora la prioridad de inspección?

**Decisión: detener la ampliación de M5 sobre este panel.** No alcanza el [criterio previo](protocol.md). Al retirar los monumentos visibles, obtiene 6,67 aciertos esperados de 12. El relieve y la fusión previa obtienen 6 cada uno. Incluso con el desempate más favorable en Giza, M5 lograría 7 y necesitaba 8. En ninguna región superó simultáneamente a ambos.

![Resultados y cronología](comparison.png)

## Comparación retrospectiva

Se conservaron las predicciones de VALIDATION-002 fuera de región. Se comparan 60 sitios conocidos y un subconjunto de 50 al retirar los diez monumentos visibles. En este último quedan veinte positivos etiquetados parcial o totalmente enterrados. Se ordenan los candidatos dentro de cada región y se reserva igual presupuesto por región. No se retiran los sitios visibles hasta después de congelar los puntajes. Los fraccionarios representan crédito esperado al repartir las plazas restantes entre los empatados. La AUC promedia las seis AUC regionales sin ponderar. No es la AUC global de VALIDATION-002.

| Método | 6 revisiones sin visibles | 12 sin visibles | 18 sin visibles | AUC sin visibles | 12 en panel completo | AUC completa |
|---|---:|---:|---:|---:|---:|---:|
| M0 azar estratificado | 2,39 | 4,78 | 7,17 | 0,500 | 6 | 0,500 |
| M1 relieve absoluto | 5 | 6 | 7 | 0,619 | 9 | 0,693 |
| M2 óptico | 1,5 | 4 | 9 | 0,503 | 5,5 | 0,557 |
| M3 radar | 2,5 | 6,5 | 9 | 0,472 | 8,17 | 0,523 |
| M4 fusión cruda | 3 | 6 | 8 | 0,572 | 9 | 0,633 |
| Forma aislada | 4 | 5 | 7 | 0,490 | 8 | 0,517 |
| M5 fusión y forma | 5,33 | 6,67 | 9 | 0,608 | 10,17 | 0,650 |

La mejora de M5 frente al relieve en el criterio principal proviene de Caral-Supe (+1), reducida por Giza (−0,33). Si se retira Caral-Supe, la diferencia cambia a −0,33. En una comprobación exploratoria posterior, al remuestrear pares de resultados por región en las 46.656 combinaciones con reemplazo, los percentiles 2,5 y 97,5 de la diferencia fueron −1 y +3 frente a M1, y −2,67 y +4 frente a M4. Sólo hay seis regiones y los modelos comparten entrenamiento. Estos intervalos describen sensibilidad a la composición de la muestra.

## Implementación

- [Motor](../../scripts/morphology_engine.py) sobre 30 × 30 píxeles B08 nativos por año. Ajusta un plano, suaviza con máscara y mide alineación y ortogonalidad de gradientes, continuidad del esqueleto, autocorrelación con desplazamientos, simetría de 180 grados y forma de componentes interiores. Registra orientación y uniones. La rectangularidad usa la caja alineada a los ejes. El motor no infiere funciones ni reconstruye redes hídricas.
- Los cinco grupos pesan igual. Se conserva el mínimo anual. M5 promedia los rangos percentiles de M4 y forma dentro de la región sin usar etiquetas. No se entrenó con ejemplos nuevos. M2 y M3 usan la mediana de rangos de contraste absoluto por banda disponible y el mínimo anual. Los métodos solos sitúan valores ausentes al final. En cuatro sitios faltó cobertura para forma y M5 conservó el rango M4.
- La referencia M1 emplea el valor absoluto de la mediana residual COP30. El panel preseleccionado, la proximidad de algunos sitios y las etiquetas de trabajo impiden extrapolar a descubrimientos por km². La calibración anterior ya conocía las demás regiones. Los resultados no justifican activar M5 en el clasificador de producción.

## Reproducción

Con la caché verificada de VALIDATION-002, ejecutar desde la raíz en Windows. La extracción comprueba las huellas de B08 y SCL. La evaluación comprueba el archivo de variables de V2.

~~~powershell
bun run benchmark:validation:v3 -- --extract
bun run benchmark:karahan -- --acquire
.venv/Scripts/python.exe scripts/validation_003_plot.py
bun run api:test
~~~

[Variables morfológicas](shapes.json) · [Puntuaciones](scores.json) · [Resultados por región](results.json) · [Auditoría de Karahan](../karahan-audit/README.md)
