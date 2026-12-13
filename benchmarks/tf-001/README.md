# TF-001 · Tenerife

Barrido exploratorio de 3 km de radio alrededor de 28.333333, −16.683333. El centro es aproximado y el círculo no delimita galerías. De 2.828 celdas de 100 m, 1.735 tuvieron datos suficientes (61,4 %). En blanco quedan las zonas sin evaluación.

![Mapa de contrastes](survey.png)

Una [celda](review.geojson) en 28.343953, −16.663609 alcanzó 2,109. El centro de celda orienta la revisión. La temperatura superficial superó al entorno en 1,86, 4,36 y 3,48 K en 2019, 2022 y 2025. También aumentó el infrarrojo cercano. El radar VV no alcanzó el umbral. Las fechas difieren entre sensores, sin evidencia de simultaneidad ni continuidad entre tomas.

## Método

Se agregaron los píxeles a una grilla UTM 28N con 75 % de cobertura mínima. Se conservaron clases SCL 4 y 5 y píxeles Landsat con bits QA 0–5 apagados. Cada contraste resta la media de un anillo cuadrado de 7×7 sin el centro de 3×3, con al menos 30 de 40 vecinos. Se usaron 300 m de margen. La fila Landsat 41 sola cubrió 758 celdas y la 40 cubrió 1.164. Se priorizó la 40 y se completaron huecos con la 41 después de calcular cada contraste por separado.

Por año y banda se divide por 1,4826 veces la mediana del contraste absoluto dentro del círculo. Cada sensor aporta el mínimo absoluto de los tres años si coincide el signo, o cero si cambia. Se exige cobertura de los tres sensores y se toma el segundo puntaje más alto. Se revisan hasta diez centros separados por 400 m con puntaje ≥ 2. Es un filtro exploratorio sin calibración estadística ni corrección por comparaciones múltiples.

Los vectores del GeoJSON siguen el orden 2019, 2022, 2025. B08 se expresa en unidades digitales locales, VV en dB (órbita ascendente 162) y la altura en metros del modelo de superficie Copernicus. El modelo solo aporta contexto. Pendiente revisar ortofotos, caminos, usos del suelo, pendiente, orientación, cartografía de cuevas y fechas independientes. Vegetación, exposición solar y construcciones podrían explicar ambos contrastes. El resultado no demuestra cavidades ni actividad geotérmica.

## Reproducción

Desde la raíz, con las dependencias geoespaciales del proyecto y acceso a Microsoft Planetary Computer, ejecutar en orden

```sh
python scripts/tf_001.py --fetch
python scripts/tf_001.py
```

Las escenas quedan fijadas en [scenes.json](scenes.json) y [row41/scenes.json](row41/scenes.json). Los recortes se guardan localmente en cache/tf-001. [Metadatos y SHA-256](metadata.json) identifican cada recorte. Para una descarga limpia usar una caché vacía.
