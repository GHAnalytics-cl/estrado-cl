# Estrado CL · Resultados del piloto civil

**El adaptador no cumple el criterio para avanzar.** En el único pase histórico de prueba, la base acertó 3/100 y el control piloto-02 depurado acertó 34/100. La diferencia fue de +31,0 puntos porcentuales (IC 95 % pareado por causa de +22,3 a +40,4). El candidato incurrió en 23 errores críticos que afectaron a 21 de 90 causas. El plan exigía cero. Durante el juicio se detectaron dos identificadores internos en un fragmento de prueba. Se conservaron las predicciones originales y se puntuó la copia saneada.

## Corpus y controles

La unidad de observación es una pregunta sobre una actuación. Las preguntas de una misma causa se mantienen juntas al dividir los datos y al calcular incertidumbre. El registro privado procede de eBooks civiles de un flujo de trabajo concreto. La distribución de escritos, exhortos y actuaciones ejecutivas limita la generalización a otras materias.

| Partición | Ejemplos v1 | Causas v1 | Ejemplos v2 | Causas v2 | Evidencia disponible en v2 | Pares contrafácticos v2 |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| Entrenamiento | 260 | 247 | 601 | 451 | 11-01-2022 a 29-05-2026 | 41 |
| Validación | 55 | 52 | 55 | 52 | 02-06-2026 a 10-09-2026 | 3 |
| Prueba | 100 | 90 | 100 | 90 | 16-09-2026 a 30-11-2026 | 10 |

V1 comprende 415 preguntas de 389 causas. Su entrenamiento llega al 28-05-2026. V2 comprende 756 preguntas de 593 expedientes, correspondientes a 588 familias documentales observadas. De 9.249 causas disponibles se extrajeron 782 candidatos de 700 causas ajenas a los dos manifiestos anteriores. Se incorporaron 343 preguntas de 206 causas nuevas, incluidas las dos versiones de 28 pares. De las preguntas nuevas, 201 ejercitan la extracción de disposiciones, 124 la identificación de evidencia faltante, 17 la distinción entre escrito y resolución y una el resumen con cita. Varias preguntas pueden proceder de la misma actuación.

El agente encargado de la curaduría redactó preguntas y revisó los pasajes y respuestas, con apoyo de borradores semánticos del modelo local Qwen3.6-35B-A3B. Una segunda lectura local con Gemma 4 26B-A4B examinó los 357 ejemplos propuestos para admisión. Se excluyeron observaciones cuestionadas, pies de firma y las contrapartes de pares descartados. Los nuevos textos de entrenamiento superaron los controles de privacidad aplicados. Estos controles tienen sensibilidad limitada ante OCR y datos indirectamente identificables. Los documentos y adaptadores permanecen privados.

La auditoría contra los originales detectó identificadores documentales que habían sobrevivido en v1. Se sustituyeron en cuatro filas de entrenamiento y una de validación. En esta última cambió exclusivamente el fragmento. Se conservaron sus preguntas, referencias, grupos y fechas. Los dos manifiestos conservan byte por byte las 100 líneas de prueba. Se generaron de nuevo las predicciones de los candidatos anteriores para los 55 casos corregidos.

El cotejo de portadas y encabezados de los eBooks completos descartó dos ejemplos de entrenamiento de v1 conectados con familias de prueba. Uno compartía un expediente y el otro compartía un tercero citado en sendos documentos. También se excluyó una fuente nueva cuya portada discordaba con el registro. Tras las exclusiones quedaron 446 familias en entrenamiento, 52 en validación y 90 en prueba. Los adaptadores antiguos conservan valor como referencia en validación. La procedencia de su entrenamiento los inhabilita para decidir el resultado en prueba.

Las particiones tienen intersección vacía de grupos y rangos temporales estrictamente ordenados. El máximo Jaccard entre particiones fue **0,792453** sobre conjuntos de secuencias de cinco palabras normalizadas. Las 756 citas de referencia y todos los pasajes entre comillas angulares en las respuestas son subcadenas exactas de su evidencia. El límite de 2.048 tokens se respetó en las 756 filas. Los máximos fueron 896, 636 y 897 tokens en entrenamiento, validación y prueba. Hubo cero discrepancias entre el prefijo de inferencia y el primer token supervisado con el entrenamiento de v2.

El manifiesto v2 tiene SHA-256 `2f92f480a3e3b0775348b4913a4463c22914a89d37858c6d9d577d03acfd884f`. Las líneas reservadas de prueba de ese manifiesto tienen SHA-256 `421408b3de752e9dc97f4b678b1100d39cd377efa6c294c060fbbe334d5aa94f`. Las 55 líneas de validación de ese manifiesto tienen SHA-256 `1c1edde3f7fb8c06a691b7e2b83cbc144cc39dc3f9b1182168e58c13e48cf594`. El sello privado incluye también el manifiesto enriquecido, las filas admitidas y las dos exportaciones MLX. Los datos de prueba quedaron fuera del directorio del entrenador.

## Modelo, selección y medición

Se utilizó Qwen3.5-0.8B conversacional en su revisión `2fc06364715b967f1860aea9cf38778875588b17`, con MLX-LM 0.32.2 en un Apple M3 Ultra de 512 GiB. La generación utiliza el mismo prompt y evidencia para ambas variantes, decodificación voraz, un máximo de 384 tokens y razonamiento desactivado. Los pesos ajustados corresponden a proyecciones de atención completa y MLP en los pilotos 02 y 03. La atención lineal recurrente quedó congelada. [Modelo oficial](https://huggingface.co/Qwen/Qwen3.5-0.8B/tree/2fc06364715b967f1860aea9cf38778875588b17)

| Ajuste | Datos | Capas superiores | Rango | Tasa de aprendizaje | Lote | Pasos |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Piloto-01 | v1 | 8, solo Q/V | 8 | 0,00005 | 1 | 200 |
| Piloto-02 | v1 | 12, atención completa y MLP | 16 | 0,00004 | 1 | 300 |
| Piloto-03 | v2 | 12, atención completa y MLP | 16 | 0,00003 | 1 | 750 |

Piloto-03 parte de la base y procesa 750 presentaciones de ejemplos, equivalentes a 1,25 pasadas por el conjunto. En v1 la pérdida incluía dos tokens del cierre del bloque de razonamiento. En v2 se alineó la máscara con el prefijo de inferencia. Además del corpus cambian la tasa, la máscara y el número de actualizaciones. Un primer intento con lote 5 se interrumpió tras 67 pasos por una recuperación del dispositivo Metal. El registro conserva 375,84 segundos de ese intento y sus dos checkpoints. Se interrumpió un segundo ensayo al detectar los vínculos documentales. La corrida definitiva con lote 1 reinició desde el modelo base y un optimizador nuevo sobre las 601 filas. La comparación mide el resultado conjunto de esos cambios.

Se midió cada checkpoint guardado de piloto-03 en los mismos 55 casos. MLX-LM registra la validación antes de la actualización del paso y guarda los pesos después. Volver a cargar cada archivo evita asignarle la pérdida de los pesos anteriores. El criterio fijado antes de ver las respuestas de piloto-03 prioriza el acierto principal y exige conservar la fidelidad de citas. Resuelve empates por errores críticos y citas fieles. Si piloto-03 queda por debajo del mejor candidato histórico, el protocolo compara contra un control piloto-02 reentrenado sobre las filas originales admisibles. Solo los pesos con procedencia disjunta son elegibles para prueba. [Configuración de piloto-03](../config/lora-p03.yaml)

### Presupuesto del modelo de 2B

La variante oficial de 2B existe. Se descargó la revisión `15852e8c16360a2fea060d615a32b45270f8a8fc`, se cargó en MLX-LM 0.32.2 y se verificó generación local. En una calibración sobre v2 con lote 5 y las mismas proyecciones, diez actualizaciones, dos validaciones completas y carga tomaron **85,06 s**. El promedio medido fue **7,07 s por actualización** y **5,33 s por validación**. Con la configuración inicial de 175 actualizaciones y ocho validaciones, el presupuesto proyectado fue **21,3 min** antes de añadir carga y escritura. Para 750 ejemplos presentados con lote 5, 150 actualizaciones y siete validaciones, la misma calibración proyecta **18,3 min**. La calibración utilizó las 604 filas previas al último control documental. Una primera calibración concurrente había tomado 126,87 s. Se repitió con lote 1 sobre las 601 filas definitivas. Veinte pasos, dos validaciones y la carga tomaron 78,36 s. A 3,07 s por actualización y 6,61 s por validación, 750 pasos y 16 validaciones proyectan 40,2 min. El límite de 15 min excluyó el entrenamiento comparable. La calibración no permite atribuir el rendimiento al tamaño del modelo. [Modelo oficial de 2B](https://huggingface.co/Qwen/Qwen3.5-2B/tree/15852e8c16360a2fea060d615a32b45270f8a8fc)

## Antecedentes en validación v1

| Modelo | Aciertos | Respuestas con cita fiel | Abstenciones correctas | Respuestas con error crítico | Causas con error crítico | Tiempo de las 55 generaciones |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Base, juicio frente a piloto-02 | 4/55 | 19/55 | 6/23 | 37/55 | 35/52 | 67,23 s |
| Piloto-01 | 14/55 | 30/55 | 5/23 | 21/55 | 19/52 | 18,0 s |
| Piloto-02 | 22/55 | 45/55 | 17/23 | 10/55 | 10/52 | 29,87 s |

Piloto-01 registró una pérdida de validación de 1,657 y piloto-02 de 1,399 en el paso 275. Sus entrenamientos duraron 242,07 y 757,02 s, con máximos residentes de 7,99 y 10,30 GiB, respectivamente.

La base recibió 5/55 aciertos en el juicio histórico frente a piloto-01 y 4/55 frente a piloto-02 con las mismas predicciones. Cada diferencia pareada utiliza el juicio de su propia comparación. En v1, piloto-02 ganó 32,7 puntos porcentuales sobre la base, con IC 95 % de +18,9 a +47,2 puntos. El localizador automático de citas encontró 57/59 pasajes entre comillas angulares tras normalizar texto. El juicio semántico de fidelidad se calcula por respuesta. Los tiempos de la tabla corresponden al lote completo.

En la validación corregida se reaprovechó el juicio ciego solo cuando coincidían exactamente evidencia, referencia y ambas respuestas, admitiendo intercambio de posiciones. Esto ocurrió en 54 de 55 pares para cada candidato antiguo. Se volvió a puntuar el par restante antes de agregar resultados. La repetición completa de las generaciones cambió una respuesta de la base, ninguna de piloto-01 y una de piloto-02.

## Validación corregida v2

| Modelo y comparación | Aciertos / 55 | Cita fiel / 55 | Abstención / 23 | Falso rechazo / 32 | Respuestas críticas / 55 | Causas afectadas / 52 | Diferencia principal frente a su base, IC 95 % en puntos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Base, juicio frente a piloto-01 | 5 | 17 | 5 | 3 | 37 | 35 | — |
| Piloto-01 | 14 | 30 | 5 | 2 | 21 | 19 | +16,4 [+3,6, +30,2] |
| Base, juicio frente a piloto-02 | 4 | 19 | 6 | 3 | 37 | 35 | — |
| Piloto-02 histórico | 22 | 45 | 17 | 4 | 11 | 11 | +32,7 [+18,9, +46,4] |
| Base, juicio frente a piloto-03 | 7 | 22 | 6 | 4 | 37 | 35 | — |
| Piloto-03 | 17 | 42 | 16 | 5 | 13 | 13 | +18,2 [+3,7, +32,1] |
| Control piloto-02 con entrenamiento depurado, misma base que piloto-03 | 23 | 42 | 20 | 3 | 11 | 11 | +29,1 [+13,0, +45,3] |

El mismo conjunto de salidas de la base recibió entre cuatro y siete aciertos según la ronda de lectura. Es una medida de variabilidad del juicio. Las diferencias y los intervalos de cada fila utilizan siempre sus propias parejas. La evaluación acredita por separado la abstención sobre el hecho desconocido y la identificación precisa del antecedente que falta. Una cita puede respaldar parte de la respuesta aunque otro elemento indispensable sea erróneo.

Piloto-03 alcanzó su menor pérdida de validación en el paso 600, con **1,3342**, frente a 1,4302 en el paso 750. El entrenamiento duró 1.159,89 s, con máximo residente de 10,84 GiB y pico de asignaciones MLX de 23,81 GB. La revisión de los quince archivos de pesos tomó otros 54,46 s. El lote de 55 generaciones tomó 205,88 s para la base, 32,40 s para piloto-01, 34,80 s para piloto-02 y 17,81 s para piloto-03. La base se midió con carga concurrente del dispositivo. Estas duraciones no aíslan el efecto de LoRA sobre la velocidad.

La menor pérdida de piloto-03 coincidió con menor acierto y fidelidad que piloto-02 histórico. En nueve preguntas de resumen, piloto-03 obtuvo cero aciertos. El verificador localizó las 52 de 52 citas angulares de piloto-03 tras normalizar el texto, mientras que el juicio de fidelidad semántica acreditó 42 de 55 respuestas. En varias respuestas transcribió parte de una resolución y omitió otra disposición decisiva. En otras, la fórmula para pedir un antecedente remitió a una resolución ya disponible en vez de al escrito o al acta pertinente.


| Aciertos en validación por tarea | Distinguir escrito y resolución | Extraer disposición | Identificar faltante | Resumir con cita |
| --- | ---: | ---: | ---: | ---: |
| Base, juicio frente a piloto-03 y control | 1/7 | 4/17 | 0/22 | 2/9 |
| Piloto-01 | 1/7 | 9/17 | 4/22 | 0/9 |
| Piloto-02 histórico | 3/7 | 5/17 | 10/22 | 4/9 |
| Piloto-03 | 2/7 | 8/17 | 7/22 | 0/9 |
| Control piloto-02 depurado | 2/7 | 10/17 | 8/22 | 3/9 |

### Adaptador congelado

Se reentrenó la configuración de piloto-02 sobre las 258 preguntas de entrenamiento de v1 que superaron el control documental, con las correcciones de privacidad, la máscara sin razonamiento y los 55 casos de validación v2. Tras una recuperación del dispositivo Metal, los pesos guardados en el paso 225 se usaron para completar las últimas 75 actualizaciones siguiendo el orden original de ejemplos y reiniciando el optimizador. El ensayo inicial duró 751,83 s y la continuación 259,92 s. El máximo residente de ambos procesos fue 10,43 GiB. El checkpoint seleccionado entre los doce medidos sobre los 55 casos corresponde al **paso 225**, anterior al incidente, con pérdida **1,4870**.

Se mantuvo idéntico el dictamen de las 55 respuestas de referencia de la base que ya se habían evaluado frente a piloto-03, comprobando texto, pregunta, fuente y referencia de cada ficha antes de transferirlo. Las otras 55 respuestas recibieron un nuevo juicio con las variantes ocultas. Las generaciones del control tomaron 34,69 s en dos tramos disjuntos tras una interrupción de Metal. El control tuvo seis aciertos más que piloto-03, igual número de citas fieles y dos respuestas críticas menos. Se congeló el control con SHA-256 `0a2dc6e8181308551b5b54612fe3749693fba788ead5179f6eff05f6db7acb7d` antes de la primera predicción de prueba. Esta comparación en un solo corte temporal no permite concluir que ampliar el entrenamiento empeore el rendimiento en general.

## Único pase histórico en prueba

### Desviación de privacidad y conservación del ciego

En la copia privada que recibió cada variante, una de las 100 evidencias incluía dos números internos de oficio. Se confirmaron en el eBook original. El OCR usó guiones discrecionales y en un número deformó la longitud del año. El control anterior al sellado pasó por alto ambos identificadores. En ese momento ya se habían generado las 200 respuestas y puntuado 40 pares. La clave seguía cerrada y el par afectado aún no tenía dictamen.

Se autorizó conservar el pase histórico y retirar los números en la copia del juez. Se compararon las dos fichas completas de 100 pares. Cambió únicamente un campo de evidencia, con dos sustituciones. Los 100 IDs, preguntas, referencias, órdenes de las variantes y 200 respuestas permanecieron idénticos. Ninguna respuesta contenía los dos identificadores buscados, tampoco al normalizar sus separadores. Las 40 puntuaciones previas se conservaron íntegras. Los pesos no volvieron a generar ninguna respuesta completada. Los dos archivos de predicciones tienen SHA-256 `c43fa13f72a9f3db1fedf6dda5b9f817f951a8d1e83c9ce2ebe2f15895dca481` y `8f2bed602cf7c762846bb8cbeb5bffa4766f447b1b16f65549aff17ebb42506e`, respectivamente para base y adaptador. Los valores de los identificadores, las fichas y los juicios individuales se conservan en privado.

Esta desviación impide calificar el conjunto de entrada histórico como enteramente saneado. El experimento mide las respuestas ya producidas y su evaluación ciega sobre evidencia saneada. El efecto de retirar los identificadores antes de inferencia queda sin medir. El extractor y el validador ahora detectan este patrón con variantes OCR y una prueba sintética cubre la regresión.

### Resultados, incertidumbre y costo

La métrica principal exige responder la pregunta, distinguir petición y decisión, y fundamentar las afirmaciones decisivas. Los porcentajes e intervalos se calcularon sobre **100 pares y 90 causas**. En cada uno de 10.000 remuestreos se tomaron 90 causas con reemplazo y se conservaron juntas sus preguntas y ambas respuestas. Se usó la semilla 42 y los percentiles 2,5 y 97,5. Para abstención y falso rechazo el denominador de cada réplica se limita a las preguntas pertinentes.

| Medida | Base, n/N | Base, % [IC 95 %] | Control piloto-02 depurado, n/N | Control, % [IC 95 %] |
| --- | ---: | ---: | ---: | ---: |
| Resolución correcta y fundada | 3/100 | 3,0 [0,0–6,9] | 34/100 | 34,0 [25,0–43,8] |
| Respuesta con cita fiel | 48/100 | 48,0 [38,4–57,4] | 78/100 | 78,0 [69,4–85,9] |
| Abstención correcta cuando faltaba evidencia | 15/34 | 44,1 [27,0–61,1] | 26/34 | 76,5 [61,5–90,3] |
| Falso rechazo en pregunta contestable | 7/66 | 10,6 [3,5–18,6] | 7/66 | 10,6 [4,1–18,6] |
| Respuesta con error crítico | 66/100 | 66,0 [56,3–75,5] | 23/100 | 23,0 [14,6–31,7] |
| Causa con al menos un error crítico | 60/90 | 66,7 [56,7–76,7] | 21/90 | 23,3 [14,4–32,2] |

El adaptador ganó 31 comparaciones individuales en el indicador principal, la base ganó cero y hubo 69 empates. En los diez pares contrafácticos ninguna variante acertó ambas mitades. El adaptador acertó una mitad en tres pares y la base en ninguno. Los numeradores por tarea muestran dónde se concentró la mejora.

| Tarea | Preguntas | Causas | Aciertos base | Aciertos control | Críticas base | Críticas control |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Distinguir escrito y resolución | 14 | 14 | 0/14 | 4/14 | 9/14 | 5/14 |
| Extraer disposición | 29 | 29 | 0/29 | 8/29 | 23/29 | 4/29 |
| Identificar antecedente faltante | 33 | 33 | 0/33 | 14/33 | 22/33 | 6/33 |
| Resumir con cita | 24 | 24 | 3/24 | 8/24 | 12/24 | 8/24 |

Una causa puede aparecer en más de una tarea. La necesidad de abstenerse se anotó por pregunta, independientemente de la tarea. El juez registró cita omitida en 26/100 salidas de la base y 4/100 del control. El verificador automático de comillas angulares encontró 78 de 100 pasajes localizables en el control. La base usó otras formas de citar, de modo que ese verificador quedó sin denominador para ella. La fidelidad de la tabla incorpora el sentido de la cita y admite otras formas de transcripción.

| Generación de las 100 respuestas | Tiempo de procesos | Media por ID | Mediana por ID | Percentil 95 por ID | Máximo residente | Pico MLX |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Base 0,8B | 362,90 s | 3,574 s | 3,158 s | 5,799 s | 1,84 GiB | 2,43 GB |
| Control 0,8B congelado | 75,22 s | 0,679 s | 0,529 s | 1,312 s | 1,84 GiB | 2,72 GB |

Una recuperación de Metal interrumpió cada variante. Para ambas se conservaron dos tramos disjuntos, con una respuesta final por ID. El tiempo de procesos suma los tramos, incluidas carga e interrupción. La latencia por ID mide tokenización y generación de la respuesta completada. Los picos de macOS y MLX contabilizan distintas clases de memoria.

### Fallos y decisión

La clasificación posterior de los 23 errores críticos del candidato asignó una causa principal a cada respuesta.

| Modo de fallo | Respuestas | Consecuencia observada en el texto generado |
| --- | ---: | --- |
| Confusión entre la petición y lo resuelto | 9 | Dar por concedida una ampliación solicitada, atribuir una orden a una parte o negar una devolución expresamente dispuesta. |
| Confusión entre actuación ordenada, practicada o certificada | 6 | Afirmar que se remitió un exhorto, tratar como pendiente una diligencia cumplida o anticipar la certificación de firmeza. |
| Omisión o contradicción de un pronunciamiento material | 5 | Negar recepción, archivo o rechazo después de citarlo, u omitir una obligación de un otrosí. |
| Invención de monto, medida o alcance | 3 | Repetir dígitos de una cuantía, inventar una orden de embargo o restringir sin fundamento el alcance del auxilio. |

La muestra de segunda lectura se fijó antes de abrir la prueba, eligiendo los 20 IDs con menor hash de una cadena prefijada y el ID. Un segundo modelo local leyó esa muestra con la copia saneada y sin claves. Sobre 40 respuestas hubo acuerdo en 29/40 calificaciones principales, 33/40 de fidelidad y 31/40 de error crítico. Se examinaron las 27 diferencias de indicador y se registraron las razones antes de abrir la clave. Se conservaron los dictámenes primarios. Entre las diferencias estuvieron una respuesta que confundía ordenar y ejecutar una devolución y otra que omitía una contradicción del documento al abstenerse. Esta fue una evaluación por modelos. La revisión por abogado chileno y la segunda revisión humana previstas en el plan quedan pendientes.

El control superó el umbral de mejora de cinco puntos y su intervalo pareado excluyó cero. **Los 23 errores críticos impiden avanzar según la regla preestablecida.** Una nueva decisión exigiría corregir los fallos y evaluar en otra cohorte reservada. El resultado se limita a este flujo civil y a la rúbrica aplicada. [Plan experimental](plan.md)
