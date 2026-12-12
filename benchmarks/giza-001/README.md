# GIZA-001 | Piloto de contraste espacial

Desde la raíz del proyecto con Bun y el entorno Python del backend en Windows:

~~~powershell
bun run benchmark:giza -- --mode acquire
bun run benchmark:giza -- --mode validate
bun run benchmark:giza -- --mode blind
bun run benchmark:giza -- --mode report
bun run api:test
~~~

Solo acquire requiere red. Reemplaza los recortes y el índice local en cache/giza-001.
Para repetir sobre la misma descarga, empezar con validate. Comparar index.json con
[pilot-inputs.json](pilot-inputs.json) para verificar la identidad de los recortes originales.
El [informe inicial](pilot.md) incluye la huella del JSON calculado sin etiquetas.
El modo evaluate es un alias de report. El anonimato es parcial porque las coordenadas
son visibles. El cálculo es determinista y no consulta etiquetas, catálogos arqueológicos
ni el clasificador de la API.

## Método

Escenas fijas de Microsoft Planetary Computer en manifest.json. COP30 es un modelo
de superficie compuesto. Su fecha de catálogo no representa la fecha de cada píxel.
Se conserva la grilla de cada banda. Para Sentinel-2 se aceptan clases SCL 4 y 5
por vecino más cercano. Para Landsat se excluyen los bits 0 a 5 de QA_PIXEL
y se aplica la escala de temperatura del producto. Los valores ópticos son DN
y los de radar están en unidades originales, sin conversión a dB.

Centros de píxel en UTM 36N. Cada diferencia compara un cuadrado de lado L con
el anillo entre ese cuadrado y otro concéntrico de lado 2L. L vale 150, 300 o
450 m para alcanzar un contexto máximo de 900 m. Se omite el núcleo térmico de
150 m. Cada parte requiere al menos 9 píxeles válidos y 80 % de cobertura.
Son umbrales operativos, sin garantía de independencia estadística.
Los nueve desplazamientos combinan -50, 0 y +50 m en este y norte.
Los anillos de sitios vecinos pueden solaparse y el relieve regional afecta el DEM.

## Alcance

El contraste del candidato cambia según la escala. A 150 m el signo de ambas
polarizaciones depende del desplazamiento. A 300 y 450 m la respuesta radar
es mayor dentro del cuadrado y la óptica menor. No se ha localizado una estructura.
Una sola pareja de fechas de junio de 2025 no mide persistencia temporal.
Antes de evaluar clasificación, verificar los cuatro sitios y delimitar con fuentes
independientes Micerinos, un afloramiento comparable, una escombrera y una cantera.
Reservar nuevas fechas para validación y fijar los criterios antes de examinarlas.
