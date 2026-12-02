# Pipeline de construcción de datos de entrenamiento

Este documento describe el proceso reproducible de punta a punta para construir la base de entrenamiento, validación y prueba de **Estrado CL** a partir de eBooks judiciales civiles del PJUD, manteniendo los datos privados fuera de Git (`datos/`, `modelos/`, `corridas/`).

## Flujo general

```mermaid
flowchart LR
    A["eBooks PJUD (.txt extraídos)"] --> B["scripts/extraer_anonimizar.py"]
    B --> C["candidatos_anonimizados.jsonl + mapa privado"]
    C --> D["Clasificación, auditoría PII y Q&A (Astra)"]
    D --> E["scripts/ensamblar_corpus.py"]
    E --> F["casos.jsonl + test ciego + checksums SHA-256"]
    F --> G["scripts/preparar.py"]
    G --> H["datos/piloto/mlx/{train,valid}.jsonl"]
    H --> I["scripts/verificar_tokens.py (Qwen3.5-0.8B)"]
```

## 1. Extracción y anonimización (`scripts/extraer_anonimizar.py`)

- Deduplica por causa única `(ROL, Tribunal)` tomando la versión más reciente del eBook.
- Parsea la portada (`[SECCION DATOS_DEMANDA]`, tabla `Litigantes` e `infopjud_*.json`) y el índice (`[SECCION INDICE]`) uniendo líneas partidas y enlazando resoluciones con sus escritos hijos (`1.X` ← `1.X.1`).
- Aplica anonimización multipaso específica para litigación civil chilena:
  1. Reemplaza todos los litigantes de la causa (nombre completo, variantes de orden y apellidos) por seudónimos de rol (`[DEMANDANTE]`, `[DEMANDADO]`, `[ABOGADO]`, `[REPRESENTANTE]`, `[TERCERO]`).
  2. Reemplaza encabezados de juzgado, ROL, caratulado, número de operación y bloques de firma electrónica/juez/secretario (`[TRIBUNAL]`, `[ROL]`, `[CARATULADO]`, `[FIRMA_TRIBUNAL]`, `[CIUDAD]`).
  3. Limpia nombres de personas en prosa (`don/doña`, receptores, martilleros, notarios, comparecencias de abogados), razones sociales privadas, RUT/RUN, correos, teléfonos, domicilios, patentes, números de documento e inscripciones del CBR.
  4. Conserva intactos los organismos públicos chilenos (Servel, Registro Civil, Tesorería, SII, PDI, Carabineros, Conservador de Bienes Raíces) y citas normativas.
  5. Rechaza automáticamente cualquier pieza con alertas de PII residual o OCR dañado.
- Asigna **cada causa (`grupo`) a una sola partición temporal** (`train` ≤ corte 1 < `valid` ≤ corte 2 < `test`) para impedir fugas entre particiones.
- Construye una muestra estratificada en 7 estratos, incluyendo **pares contrafácticos** (escrito solo vs. mismo escrito + resolución posterior dentro de la misma causa y partición).
- Guarda la tabla de correspondencias solo en almacenamiento privado (`datos/privado/correspondencias.jsonl`, ignorado por Git).

## 2. Clasificación jurídica y doble auditoría PII (Astra)

Cada candidato anonimizado se revisa individualmente para:
- **Doble auditoría PII** (`pii_ok`, `pii_hallazgos`): descarte inmediato si sobrevive cualquier dato identificable.
- **Calidad textual** (`calidad_texto`, `apto_entrenamiento`).
- **Taxonomía jurídica chilena**: `tipo_actuacion`, `etapa_procesal`, `tarea_piloto`, `requiere_abstencion`, `resumen_procesal`.
- **Generación de pregunta, respuesta fundamentada y `cita_literal`** verificable, manteniendo pregunta idéntica entre las dos mitades de cada par contrafáctico.

## 3. Ensamblaje, verificación de fugas y congelación (`scripts/ensamblar_corpus.py`)

- Une candidatos con clasificaciones y filtra cualquier fila sin `pii_ok: true`, sin `apto_entrenamiento: true` o con regex PII residual.
- **Verificación literal de citas**: comprueba que `cita_literal` y cada pasaje entre comillas latinas `«...»` en `respuesta` exista textualmente en `fragmento`.
- **Integridad de pares contrafácticos**: exige que ambas mitades (`solo_escrito` y `escrito_y_resolucion`) permanezcan juntas en la misma partición.
- **Control de similitud entre particiones**: calcula similitud de Jaccard sobre 5-gramas de palabras entre `test`, `valid` y `train` y descarta casi-duplicados por sobre el umbral (`--max-jaccard 0.80`).
- **Balanceo y congelación**: produce `casos.jsonl`, `casos_enriquecidos.jsonl`, `evaluacion_ciega_test.jsonl`, `clave_test_privada.jsonl`, `resumen_corpus.json` y `checksums.sha256`, y valida el manifiesto con `scripts/preparar.py`.

## 4. Exportación MLX y verificación de tokens (`scripts/preparar.py` y `scripts/verificar_tokens.py`)

```sh
python3 scripts/preparar.py datos/piloto/casos.jsonl --salida datos/piloto/mlx
uv run --locked python scripts/verificar_tokens.py datos/piloto/casos.jsonl
```

Confirma que el 100 % de los ejemplos cabe dentro de `max_seq_length: 2048` en `Qwen3.5-0.8B` con el tokenizador fijado. El verificador de v2 compara tanto los tokens como la posición exacta del primer token supervisado con el prefijo de inferencia (`enable_thinking=False`). En v1 se comprobaba el texto de la respuesta tras el desplazamiento, lo que permitía incluir dos tokens adicionales del cierre de razonamiento en la pérdida.

## 5. Nota técnica sobre la arquitectura híbrida de Qwen3.5-0.8B

`Qwen3.5-0.8B` tiene 24 capas: 18 bloques de atención lineal recurrente (`linear_attn`), 6 bloques de atención completa (`self_attn`, 1 cada 4 capas) y 24 bloques `mlp`.

- `config/lora.yaml` (`piloto-01`, `num_layers: 8`, `self_attn.q_proj/v_proj`) adapta solo 2 capas completas (0,014 % de parámetros): es muy estable y útil como línea base rápida, pero subajusta distinciones semánticas finas.
- Adaptar proyecciones recurrentes `linear_attn.*` con tasas altas (`1e-4`, `scale: 32`) desestabiliza el estado recurrente y dispara la pérdida.
- `config/lora-p02.yaml` (`piloto-02`) mantiene `linear_attn` congelado y adapta las 12 capas superiores (`self_attn.{q,k,v,o}_proj` + `mlp.{gate,up,down}_proj`, `rank: 16`, `scale: 16.0`, `adamw`, `lr: 4e-5`), logrando 0,425 % de parámetros entrenables (3,195M, 30× la capacidad de `piloto-01`) con entrenamiento estable.



## 6. Revisión del corpus v2

La extracción admite varios manifiestos en `--excluir-grupos` y cuotas cero para reservar la muestra nueva a entrenamiento. El grupo se calcula con la misma clave opaca de v1. Para anotar se seleccionaron pasajes del cuerpo de cada actuación, se conservaron las condiciones decisivas y se excluyeron cabeceras o firmas identificables. En los pares se usó idéntica pregunta y se añadió la resolución solo a la segunda variante. Las propuestas se redactaron mediante lectura directa o inferencia lingüística local y se revisaron individualmente. Las expresiones regulares sirvieron para localizar identificadores y comprobar el formato.

Al volver a cotejar v1 con los originales aparecieron números de custodia que los filtros anteriores habían dejado pasar. Se autorizó sanear la copia y repetir las mediciones en validación. La versión anterior conserva sus hashes. El constructor de v2 comprueba que la revisión y los grupos sean admisibles, que cada cita sea una subcadena exacta, que las dos mitades de cada par coincidan en grupo, partición y pregunta y que el máximo Jaccard entre particiones sea menor que 0,80. Copia las líneas de prueba originales byte por byte.

```sh
python3 scripts/auditar_fuentes.py \
  --casos datos/piloto/casos_enriquecidos.jsonl datos/piloto-v2/admitidos.jsonl \
  --mapas datos/privado/correspondencias{,_ronda2,_v2}.jsonl \
  --salida datos/piloto-v2/exclusiones_procedencia.json
python3 scripts/congelar_v2.py --original datos/piloto \
  --revisados datos/piloto-v2/admitidos.jsonl \
  --excluir-grupos datos/piloto/candidatos_anonimizados.jsonl datos/piloto/candidatos_ronda2.jsonl \
  --auditoria-fuentes datos/piloto-v2/exclusiones_procedencia.json \
  --salida datos/piloto-v2
python3 scripts/preparar.py datos/piloto-v2/casos.jsonl --salida datos/piloto-v2/mlx
uv run --locked python scripts/verificar_tokens.py datos/piloto-v2/casos.jsonl
```

El cotejo de procedencia usa la portada y los encabezados del original completo. Dos grupos forman parte de una misma familia si comparten un identificador judicial del mismo tribunal, incluso a través de una cadena de anexos. El constructor excluye de entrenamiento las familias vinculadas a evaluación y las portadas discordantes. El informe privado conserva únicamente grupos opacos y motivos.

El directorio de entrenamiento contiene exclusivamente `train.jsonl` y `valid.jsonl`. Los fragmentos, correspondencias, revisiones individuales y pesos se guardan fuera del árbol publicado.


En el pase histórico se detectaron dos números internos de oficio en una fila de prueba después de la generación. Se conservó el manifiesto sellado y se saneó la copia del juez. El validador actual rechaza ese manifiesto histórico al intentar construirlo de nuevo con la regla reforzada. Los comandos de construcción anteriores se aplican a entradas que hayan superado la revisión de privacidad vigente. El resumen estadístico histórico puede recalcularse a partir de los dictámenes ya sellados. [Desviación y resultados](resultados-piloto.md)
