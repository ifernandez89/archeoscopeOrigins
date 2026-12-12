# GIZA-003 | Contraste local y predicciones geométricas

La señal de sector observada en [GIZA-001](../giza-001/README.md) se debilita al exigir coincidencia local. Ninguna de las cinco posiciones reúne los ocho signos a 60 o 90 m de radio. Al ampliar el radio a 120 m sólo la variante de longitudes iguales los reúne. Allí la mediana de altura residual es −0,26 m. Los datos no justifican identificar un monumento ni permiten establecer el origen de la señal.

![Mapas locales](mapa.png)

Los cuatro paneles de bandas representan el promedio de los contrastes anuales en unidades nativas. Los círculos marcan las cinco predicciones. Las cruces verdes del último panel indican coincidencia estricta en ambos años. Ejes relativos a 29,9800 N y 31,1272 E en UTM 36N.

## Hipótesis y alcance

La [nota documental](../../docs/FILIPPO_BIONDI_SEGUNDA_ESFINGE_FUNDAMENTOS_TECNICOS.md) recoge afirmaciones de la entrevista. Sus porcentajes y profundidades carecen de validación en este experimento. [GIZA-002](../giza-002/README.md) no encontró respaldo para una elevación local de 55 m. La [auditoría geométrica](../giza-002/geometry.json) usa puntos leídos manualmente de la diapositiva, bases cuadradas cardinales y esquinas aproximadas. El triángulo inferior reconstruido excede en 7,19 % la superficie calculada de Kefrén. Paralelismos y semejanza implican varias igualdades angulares. Contarlas por separado duplicaría evidencia.

Se evaluaron longitudes iguales, razón de lados, igualdad de área superior, recta por el punto intermedio y proyección afín. Esta última extrapola desde tres referencias sin puntos de verificación. Las variantes comparten supuestos. El barrido se calcula antes de cargar sus coordenadas, aunque el centro y los signos se eligieron con información del piloto. Es una comparación exploratoria con las mismas escenas.

## Método

Grilla de 31 × 31 centros cada 20 m sobre 600 × 600 m por zona. Cada banda usa sus píxeles nativos y máscaras del piloto. Se resta la mediana del anillo de 60–120 m a la del disco de 60 m. Ambas regiones requieren 9 píxeles válidos y 80 % de cobertura. Para COP30 se resta un plano ajustado al anillo y se informa la mediana interior residual. Las ventanas usan contexto fuera del mapa.

Se piden VV y VH positivos y B08 y B11 negativos en junio de 2024 y 2025. Se orienta cada diferencia con el signo esperado y se divide por la mediana de su valor absoluto en las cuatro grillas. El mínimo de las ocho razones ordena las celdas. Un mínimo positivo cumple los ocho signos, sin umbral de significación física. El relieve se analiza aparte.

| Zona provisional | Celdas positivas / 961 | Traslaciones con coincidencia / 361 |
|---|---:|---:|
| Cementerio Occidental | 102 | 203 |
| Meseta occidental | 105 | 254 |
| Candidato | 81 | 264 |
| Gran Esfinge | 111 | 184 |

Se traslada el conjunto de cinco puntos sin rotarlo entre −180 y +180 m por eje cada 20 m, incluida la posición central. Se cuenta si alguna celda positiva queda a 40 m o menos de cualquier punto. En las tres referencias ocurre en 641 de 1083 posiciones (59,2 %). Son ventanas solapadas y zonas sin equivalencia geológica demostrada. Esta frecuencia descriptiva no es un valor p ni una probabilidad arqueológica.

La posición original del conjunto en la zona candidata obtuvo cero coincidencias a 40 m. La celda positiva más próxima queda a 61,4 m de la proyección afín. El máximo conjunto está 180 m al este y 100 m al sur del origen, a 173,7 m de la predicción más cercana. Los máximos de radar se sitúan al suroeste, mientras el mínimo B11 cae 200 m al norte ambos años. No convergen en el mismo punto.

| Variante | Signos de 8 a 60 m | 90 m | 120 m |
|---|---:|---:|---:|
| Longitudes iguales | 2 | 3 | 8 |
| Razón de lados | 1 | 0 | 4 |
| Área superior | 2 | 2 | 6 |
| Paso por punto central | 2 | 2 | 5 |
| Proyección afín | 3 | 3 | 2 |

Esta sensibilidad adicional se midió en cada coordenada exacta con anillo entre R y 2R después del barrido. Para validar el patrón harían falta fechas reservadas y un contorno georreferenciado independiente.

## Reproducción en Windows

Desde la raíz con el entorno del backend. Los comandos de adquisición requieren red. Se pueden omitir si se conservan las descargas correspondientes.

~~~powershell
bun run benchmark:giza -- --mode acquire
bun run benchmark:giza -- --mode blind
bun run benchmark:giza -- --mode report
.venv/Scripts/python.exe scripts/giza_relief.py --acquire
.venv/Scripts/python.exe scripts/giza_geometry.py
bun run benchmark:giza:scan
bun run api:test
~~~

[Grilla del candidato](grid.csv) · [Extremos, controles y mediciones exactas](summary.json) · [Código](../../scripts/giza_scan.py)
