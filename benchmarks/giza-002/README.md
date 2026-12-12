# GIZA-002 | Segunda pasada

En el candidato de GIZA-001 los datos favorecen una diferencia de superficie a escala de sector. La altura local propuesta de 55 m carece de respaldo en las dos grillas. La identidad del sitio sigue abierta.

![Contraste por escala](comparacion.png)

## Reproducción

Desde la raíz, con los insumos de GIZA-001 ya descargados, ejecutar
`.venv/Scripts/python.exe scripts/giza_relief.py --acquire` para descargar 2024 y Skadi.
Omitir --acquire para repetir localmente. Se requiere matplotlib además del entorno del piloto.
[Resultados, desplazamientos y huellas](results.json) y [escenas](manifest.json).

## Lectura

En cada radio R se ajusta por mínimos cuadrados un plano a los píxeles del anillo R a 2R en UTM 36N. Se resta el plano a cada cota interior y se toma el máximo. Es sensible a laderas, bordes y ruido. No es una medición de prominencia geológica. A 75 y 150 m de radio los máximos de COP30 son 1,89 y 8,39 m. En Skadi son 2,69 y 9,80 m. Sin corregir pendiente, el máximo menos la mediana del anillo de 150 a 300 m da 18,75 y 19 m respectivamente.

Se exploraron además 241 centros de grilla por producto a hasta 250 m del candidato. Con R de 150 m los mayores residuos fueron 20,49 y 34,04 m en ubicaciones diferentes. Los píxeles evaluados pueden estar hasta 400 m del punto. Las ventanas se solapan. Skadi es un mosaico de Mapzen, sin garantía de independencia respecto de COP30. [Producto](https://github.com/tilezen/joerd/blob/master/docs/formats.md) y [tesela](https://s3.amazonaws.com/elevation-tiles-prod/skadi/N29/N29E031.hgt.gz).

A reproduce la reflexión escalada de GIZA-001. B1 y B2 estiman los centros de bases cuadradas cardinales desde las esquinas aportadas y trasladan el vector inverso de Kefrén a la Esfinge desde Keops con factores 1 y 230,3/215,25. Las tres variantes quedan a 4,6, 39,4 y 10,7 m del punto. Ninguna implica una reconstrucción exacta de la diapositiva. Faltan vértices georreferenciados para verificar las áreas de la sección 3.2 del documento.

La comparación de junio de 2024 y 2025 usa el procedimiento del piloto con ventanas cuadradas. En 300 m los contrastes centrales de B08 y B11 son negativos y VV y VH positivos en ambos años. En 150 m VV y VH cambian a negativos en ambos años. El contraste depende de la definición del entorno. Dos fechas no demuestran continuidad. No se infieren materiales ni profundidad. La hipótesis de arena cementada queda abierta. Se necesita georreferenciar el contorno original y precisar qué cota usó el entrevistado.
