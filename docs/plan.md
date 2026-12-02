# Plan experimental

## Pregunta y alcance

¿Mejora un adaptador LoRA la capacidad de Qwen3.5-0.8B para identificar y fundamentar qué ocurrió en una actuación civil chilena? La unidad de evaluación es una pregunta sobre una actuación. La unidad de independencia es la causa con sus incidentes y recursos relacionados.

El piloto cubre cuatro tareas: distinguir escritos de resoluciones, extraer qué dispuso el tribunal y a quién, resumir una actuación con una cita verificable e indicar qué antecedente falta para contestar. Incluir pares que cambian una sola pieza de evidencia, por ejemplo una petición de oficio sola y esa misma petición con la resolución posterior. Mantener el par en la misma partición. Reservar la redacción de escritos y la investigación jurisprudencial abierta para fases posteriores, cada una con su propia prueba.

## 1. Construir el corpus piloto

- Primera entrega: anotar 30 actuaciones y resolver con un abogado chileno las discrepancias antes de escalar. Meta orientativa: 300 preguntas de entrenamiento, 60 de validación y 100 de prueba. Registrar también cuántas causas distintas hay por tarea. Incluir decisiones adversas, solicitudes pendientes, negaciones, fragmentos incompletos y abstenciones en cada partición.
- Fuentes candidatas: resoluciones civiles del Buscador Unificado del PJUD y textos normativos versionados de Ley Chile cuando la respuesta requiera una norma. Registrar URL o referencia estable, fecha de consulta, versión, uso autorizado y si se permite redistribución. Mantener fuera del lote los documentos cuya procedencia o autorización esté pendiente. [PJUD](https://juris.pjud.cl/busqueda/lista_buscadores) · [Ley Chile](https://www.bcn.cl/leychile/)
- Trabajar con fragmentos mínimos. Retirar nombres de particulares, RUT, domicilios, firmas, identificadores rastreables y combinaciones que reidentifiquen. Usar seudónimos coherentes entre documentos del mismo grupo. Guardar originales y correspondencias en almacenamiento privado. Una segunda persona revisa las redacciones antes de proponer cualquier publicación.
- Para cada fila registrar los campos de `ejemplos/sinteticos.jsonl`. `grupo` identifica la familia de causas mediante una clave opaca. `fecha` es la fecha en que estuvo disponible la última evidencia usada para responder. `localizador` identifica documento, folio, cuaderno o página dentro del contexto entregado. `fuente` remite al registro privado de procedencia. La respuesta de referencia incluye conclusión, cita breve y antecedente faltante cuando corresponda.
- Verificar cada conclusión contra el documento que la sustenta. Cuando el índice liste una actuación cuyo PDF falte, anotar la ausencia. Para preguntas normativas, registrar por separado fecha del hecho, artículo y versión aplicable. Conservar la cita oficial y el pasaje disponible al modelo. Registrar por id la tarea, respuesta esperada o abstención, revisor y fecha de revisión en una planilla privada.

## 2. Congelar particiones y medir la referencia

- Elegir dos cortes temporales tras inventariar cobertura y antes de mirar resultados. Entrenar con el período más antiguo, validar con el siguiente y reservar el más reciente para prueba. Apartar familias que atraviesen un corte si incluirlas rompe cualquiera de las dos condiciones. Agrupar también paráfrasis, recursos de una misma resolución y copias de fuentes antes de dividir.
- Ejecutar el validador. Comprueba campos, identificadores, grupos, fragmentos idénticos normalizados y orden temporal. Revisar además similitud textual y plantillas casi idénticas entre particiones. Para evidencia de cada caso, excluir actuaciones posteriores a la fecha de la pregunta e identificar normas que todavía no regían.
- Congelar hashes SHA-256 del manifiesto, rúbrica y archivos exportados. Reservar las etiquetas de prueba al evaluador. Medir Qwen sin adaptador sobre validación con el mismo prompt y evidencia del candidato. Establecer una referencia simple adicional para la tarea de clasificación, por ejemplo un diccionario de encabezados «escrito» y «resolución».

## 3. Ajustar y seleccionar el adaptador

- Primer candidato en `config/lora.yaml`: semilla 42, rango 8, tasa 0,00005 y lote 1. Ajustar las proyecciones Q/V de los bloques de atención completa entre las ocho últimas capas. Presupuesto inicial de 200 pasos. El archivo de configuración deja los pesos de origen en su precisión original.
- Antes del piloto completo, verificar tokenización y máscara, generación con la base, y una corrida de dos pasos con datos sintéticos en un directorio aparte. Confirmar pérdida finita, parámetros entrenables y que el adaptador guardado se pueda recargar. Medir segundos por paso, tokens por segundo y memoria máxima en el Mac. Usar esas mediciones para presupuestar el piloto.
- Revisar validación cada 25 pasos. Elegir el candidato por la rúbrica judicial en validación, usando pérdida como diagnóstico. Si se selecciona un punto intermedio, preparar un directorio con su archivo de pesos como `adapters.safetensors` y el `adapter_config.json` de la misma corrida. Registrar ruta, hash, modelo, revisión, versión de dependencias, configuración, duración y criterio de selección. Si la pérdida baja pero la fidelidad empeora, descartar esa corrida.

## 4. Evaluación ciega y decisión

Congelar el candidato, generar una respuesta por variante para cada id reservado y ocultar la procedencia. Aleatorizar el orden dentro de cada par. El abogado recibe pregunta, evidencia, referencia y rúbrica. Un segundo revisor puntúa una muestra y ambos documentan desacuerdos antes de revelar las variantes.

| Medida | Cómo puntuar |
| --- | --- |
| Resolución correcta y fundada (principal) | Acierto solo si distingue petición y decisión, identifica lo resuelto o la ausencia de decisión y todas las afirmaciones decisivas tienen respaldo. Dividir aciertos por preguntas. |
| Fidelidad de citas | Porcentaje de citas con texto localizable que además justifica la afirmación. Contar aparte las respuestas que debían citar y omitieron la cita. |
| Abstención | Medir por separado cuántas preguntas sin evidencia rechazó correctamente y cuántas preguntas contestables dejó sin respuesta. |
| Error crítico | Contar por causa y por respuesta toda orden, notificación, plazo, artículo o fallo inventado que pudiera cambiar la actuación de quien lee. Registrar el pasaje y el daño potencial. |
| Cobertura y costo | Publicar numeradores y denominadores por tarea, número de causas independientes, latencia y memoria con el mismo hardware. |

Criterio propuesto antes del piloto: avanzar si LoRA gana al menos 5 puntos porcentuales en la medida principal, el intervalo pareado del 95 % para la diferencia excluye cero y el candidato registra cero errores críticos observados en prueba. Para el intervalo, remuestrear causas completas con reemplazo 10.000 veces manteniendo juntas las respuestas de ambas variantes. Una mejora incierta se informa como inconclusa. Un fallo crítico requiere analizar su causa y una nueva cohorte de prueba antes de volver a decidir. Cero fallos observados con esta muestra no certifica seguridad profesional.

## 5. Siguiente experimento

Si el adaptador mejora lectura y abstención, sumar consultas de derecho vigente con recuperación de pasajes oficiales fechados. Comparar base y adaptador con los mismos pasajes y medir por separado si la búsqueda encontró la fuente correcta y si el modelo la interpretó bien. Después, probar borradores de escritos con hechos aportados, petición concreta y revisión profesional. Para compartir resultados, preparar ficha de modelo con alcance por materia, versiones, métricas, fallos y condiciones de reutilización del adaptador y del corpus.
