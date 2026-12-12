# Prospección exploratoria de Anatolia y Tiwanaku

![Mapas de sensibilidad](pilot.png)

| Zona | Celdas completas en control | P98 local | Objetivo ≥ P98 | Máximos que resisten las cuatro omisiones |
|---|---:|---:|---:|---:|
| [Göbekli Tepe](result_gobekli_tepe.json) | 961 | 1,2210 | 60,87 % | 0/5 |
| [Karahan Tepe](result_karahan_tepe.json) | 845 | 1,3541 | 6,14 % | 1/5 |
| [Corredor de Tiwanaku](result_tiwanaku_puma_punku.json) | 961 | 1,3085 | 9,16 % | 0/5 |

**Karahan Tepe.** El máximo 2, a 180 m al este y 100 m al norte, supera el P98 local con 1,9551 y sigue superando el P98 recalculado al retirar por separado SAR, óptico, térmico o relieve. El cambio de contraste B11 de 464 DN activa una alerta de posible movimiento de suelo. El riesgo 0,40 es heurístico. Comparar con planos y fechas de las excavaciones. Ya hay [edificios enterrados documentados por Karul](https://dergipark.org.tr/tr/download/article-file/1683122). La correspondencia espacial y la novedad siguen sin comprobarse.

**Göbekli Tepe.** Los cinco máximos dejan de superar el umbral al retirar COP30. Un control de relieve distinto puede explicar parte de la extensión anómala. Verificar con los [levantamientos geofísicos del DAI](https://www.dainst.org/blogs/looking-beneath-the-surface-geophysical-surveys-at-goebekli-tepe/564).

**Tiwanaku.** Los cinco máximos dependen de las bandas ópticas y cuatro tienen riesgo moderno ≥ 0,85. La ventana está entre V2_051 y V2_052, con ambos centros fuera del cuadrado. Existe [cartografía fotogramétrica y magnética en Akapana Este](https://www.sciencedirect.com/science/article/pii/S2352409X18302943).

## Alcance

Las seis grillas de 600 × 600 m tienen 961 centros a paso de 20 m. Los discos de 60 m (90 m en térmico) y sus anillos se solapan. La proporción sobre P98 mide contraste respecto de un control único, sin estimar probabilidad de hallazgo. Falta verificar la equivalencia geológica. Se reutilizaron recortes de VALIDATION-002 en los controles y Karahan. Los JSON registran escenas y huellas. Estas regiones ya participaron en la validación.

El ajuste de mediana, MAD y covarianza utiliza el control de 2024. Los percentiles se calculan con su puntuación persistente 2024–2025. Se exigen ocho variables completas ambos años. Los tres objetivos tienen 961 celdas válidas. Se integran VV y VH/VV de doble órbita, B08, B11, B12, B11/B12, contraste Landsat de mayo a agosto y COP30 estático. Mayo–agosto corresponde a estaciones distintas según hemisferio. El relieve idéntico entre años no aporta evidencia temporal independiente.

Los cinco máximos crudos se separan al menos 80 m antes de consultar WorldCover 2021 y cambios satelitales. OSM está desactivado. Las omisiones prueban sensibilidad sobre los mismos datos. La profundidad queda sin medir. Los mapas muestran cocientes respecto del P98 local y las grillas CSV conservan los valores originales.

## Ventanas estudiadas

| Sitio | Coordenadas objetivo | UTM | Órbitas SAR | Hipótesis de profundidad | Control propuesto | Confusores modernos a vigilar |
| --- | --- | --- | :---: | :---: | --- | --- |
| **1. Göbekli Tepe** (Anatolia SE, Turquía) | `37.2233° N, 38.9225° E` | `EPSG:32637` | Asc + Desc | `0,0 – 2,0 m` | Cresta caliza Germuş Norte (`37.2550, 38.9400`) | Techo protector moderno, ruta de acceso sur, estacionamiento |
| **2. Karahan Tepe** (Anatolia SE, Turquía) | `37.0906° N, 39.3025° E` | `EPSG:32637` | Asc + Desc | `0,2 – 1,5 m` | Cresta caliza Tek Tek (`37.1150, 39.2400`) | Carpas de excavación y pista de tierra |
| **3. Tiwanaku / Puma Punku** (Altiplano, Bolivia) | `-16.5582° S, -68.6766° W` | `EPSG:32719` | Asc + Desc | `0,0 – 1,5 m` *(sobre nivel freático)* | Cresta natural Altiplano SE (`-16.6150, -68.6100`) | Pueblo moderno de Tiwanaku, Ruta 1, parcelas agrícolas modernas |

## Comandos para ejecutar el piloto

```powershell
# Ejecutar los 3 sitios completos:
bun run benchmark:pilot -- --site all --acquire

.venv/Scripts/python.exe scripts/pilot_plot.py
# O de a un sitio por vez:
bun run benchmark:pilot -- --site GOBEKLI_TEPE --acquire
bun run benchmark:pilot -- --site KARAHAN_TEPE --acquire
bun run benchmark:pilot -- --site TIWANAKU_PUMA_PUNKU --acquire
```

Configuración completa: [pilot_targets.json](pilot_targets.json) · Código: [pilot_exploratory.py](../../scripts/pilot_exploratory.py).
