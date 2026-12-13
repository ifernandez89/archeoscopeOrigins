# Karahan Tepe | Auditoría temporal del segundo máximo

**Resultado.** La diferencia local en B11 existía antes del inicio de la campaña de septiembre de 2019, documentada en [Heritage Turkey 2019](https://biaa.ac.uk/wp-content/uploads/2025/08/Heritage_Turkey_9_2019.pdf#page=34). Pasó de negativa a positiva antes de la excavación y se debilitó en 2025. La hipótesis de que toda la señal surgió con esa campaña pierde respaldo. La serie tampoco identifica una estructura ni explica el origen del contraste.

El centro procede del [piloto](../pilot-anatolia-tiwanaku/result_karahan_tepe.json), a 180 m al este y 100 m al norte del origen. Se usaron dos escenas por año de Sentinel-2 L2A, órbita 78, tesela 37SEB, julio y agosto, seleccionadas por baja nubosidad y fecha distinta. Se mantuvieron clases SCL 4 y 5. B11 mide contraste de superficie, sin resolución en profundidad. Cada valor es la mediana del disco de radio 60 m menos la del anillo hasta 120 m en unidades digitales de la misma escena. El percentil compara su magnitud absoluta con 40 centros vecinos de la misma imagen en una cuadrícula de paso 120 m, entre −360 y 360 m por eje y a distancia mínima de 240 m. No son controles geológicos independientes.

| Año | Contrastes B11, en orden de fecha | Percentiles absolutos |
|---|---|---|
| 2017 | −332, −367 | 95 y 97,5 |
| 2018 | −158, −179 | 65 y 77,5 |
| 2019 | +465, +384 | 100 y 97,5 |
| 2020 | +18, −37 | 12,5 y 30 |
| 2021 | −92, −55 | 55 y 22,5 |
| 2022 | +27, +6 | 12,5 y 5 |
| 2023 | −548, −554 | 100 y 97,5 |
| 2024 | −409, −508 | 97,5 y 100 |
| 2025 | −51, −39 | 30 y 22,5 |

2024 y 2025 intervinieron en la selección del punto. La ventana estacional aquí excluye la toma de septiembre de 2025 del piloto. Las escenas presentan variación de suelo, humedad, vegetación y procesamiento. No se atribuye causa a los cambios. El antecedente de [edificios ya excavados en Karahan](https://dergipark.org.tr/tr/download/article-file/1683122) hace imprescindible cotejar planos georreferenciados antes de plantear novedad. Dejar el candidato en espera.

[Escenas fijadas](scenes.json) · [Contrastes y huellas](contrasts.json) · [Código](../../scripts/karahan_audit.py)
