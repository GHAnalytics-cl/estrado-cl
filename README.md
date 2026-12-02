# Estrado CL

¿Puede un modelo de 0,8B leer una actuación judicial chilena y explicar, con evidencia, qué resolvió el tribunal? Estrado CL compara el modelo base con adaptadores entrenados en fragmentos de actuaciones civiles. Por ejemplo, ante un escrito que pide un oficio, el modelo debería reconocer la solicitud y pedir la resolución antes de afirmar que el tribunal lo ordenó.

La base es **Qwen3.5-0.8B**, en su versión conversacional oficial. El experimento usa texto y adapta una parte de sus pesos mediante LoRA en Apple Silicon. La comparación usa el mismo fragmento, pregunta y configuración de generación antes y después del ajuste. [Ficha del modelo](https://huggingface.co/Qwen/Qwen3.5-0.8B) · [MLX-LM 0.32.2](https://github.com/ml-explore/mlx-lm/blob/v0.32.2/mlx_lm/LORA.md)

En el único pase histórico de prueba, el adaptador congelado acertó 34/100 frente a 3/100 de la base y registró errores críticos en 21/90 causas. El resultado impide avanzar según el plan. El informe documenta también la corrección de privacidad en la copia del juez. [Resultados del piloto](docs/resultados-piloto.md) · [Estado y guía para seguir](docs/estado-y-siguientes-pasos.md)

## Probar los datos de ejemplo

Desde la raíz del repo, con Python 3.11, se puede validar y exportar el ejemplo sin instalar dependencias. La salida contiene los chats de entrenamiento y validación. El conjunto de prueba queda fuera del directorio que recibe el entrenador. Las cuatro actuaciones son ficticias.

```sh
python3 scripts/preparar.py ejemplos/sinteticos.jsonl
python3 scripts/preparar.py ejemplos/sinteticos.jsonl --salida datos/demo/mlx
```

## Reproducir las corridas con acceso al corpus privado

1. Construir el manifiesto privado en `datos/piloto/casos.jsonl` según el [plan y protocolo de evaluación](docs/plan.md) y la guía del [pipeline de datos](docs/pipeline_datos.md) (`scripts/extraer_anonimizar.py` → clasificación y auditoría PII → `scripts/ensamblar_corpus.py`). El archivo de ejemplo muestra el formato. Usar directorios nuevos para cada versión del corpus y corrida.
2. Preparar el entorno aislado de entrenamiento, descargar la revisión fijada del modelo, exportar los chats MLX y verificar el presupuesto de tokens.

```sh
uv sync --locked
uv run --locked hf download Qwen/Qwen3.5-0.8B --revision 2fc06364715b967f1860aea9cf38778875588b17 --local-dir modelos/qwen3.5-0.8b
python3 scripts/preparar.py datos/piloto/casos.jsonl --salida datos/piloto/mlx
uv run --locked python scripts/verificar_tokens.py datos/piloto/casos.jsonl
```

3. Medir el modelo original sobre validación. Revisar el presupuesto de 2048 tokens por ejemplo completo antes de ajustar el modelo. Recortar el contexto por actuación cuando sea necesario y conservar el pasaje que justifica la respuesta.

```sh
uv run --locked python scripts/predecir.py datos/piloto/casos.jsonl corridas/piloto-01/base-valid.jsonl
```

4. Ejecutar el piloto en una ventana disponible de GPU. El entrenador corre como proceso local y escribe el adaptador en la carpeta de la corrida. En zsh, estos comandos conservan el código de salida del entrenador y su registro.

```sh
set -o pipefail
mkdir -p corridas/piloto-01
uv run --locked mlx_lm.lora --config config/lora.yaml 2>&1 | tee corridas/piloto-01/entrenamiento.log
uv run --locked python scripts/predecir.py datos/piloto/casos.jsonl corridas/piloto-01/lora-valid.jsonl --adaptador corridas/piloto-01/adaptador
```

5. Al elegir y congelar el adaptador, ejecutar ambas variantes con `--particion test` y archivos de salida nuevos. Seguir la revisión ciega del plan. Las salidas se emparejan por `id`. Si una generación se interrumpe, conservar la salida parcial. Con el mismo corpus, prompt y pesos, continuar en archivos nuevos con `--despues-de` y el último ID completo. Verificar que los tramos ordenados coincidan exactamente con los IDs de la partición antes de agregarlos.

### Entrenar sobre v2

La configuración de [piloto-02](config/lora-p02.yaml) corresponde al corpus v1. [Piloto-03](config/lora-p03.yaml) usa las 12 capas superiores y conserva la atención lineal congelada. El entrenamiento de v2 fija la plantilla sin razonamiento para que la pérdida comience exactamente en el primer token de respuesta. La selección vuelve a medir los archivos de pesos guardados sobre los 55 ejemplos de validación.

```sh
uv run --locked python scripts/verificar_tokens.py datos/piloto-v2/casos.jsonl
uv run --locked python scripts/entrenar.py --config config/lora-p03.yaml
uv run --locked python scripts/seleccionar_checkpoint.py corridas/piloto-03/adaptador corridas/piloto-03/adaptador-mejor
```

### Recalcular los intervalos desde los juicios

Con los artefactos privados del piloto, se pueden recalcular los denominadores y el intervalo pareado de prueba sin generar respuestas otra vez. El agregador comprueba que la clave y los juicios contengan una evaluación por cada ID de la partición.

```sh
python3 scripts/evaluar_valid.py resumir-juicio \
  --enriquecidos datos/piloto-v2/casos_enriquecidos.jsonl \
  --clave corridas/test-oficial-08b/eval-test/clave_ciega.json \
  --juicio corridas/test-oficial-08b/eval-test/juicio_ciego_astra.jsonl
```

## Licencia y materiales

El código y los cuatro ejemplos originales se distribuyen bajo [Apache-2.0](LICENSE). Los pesos de Qwen tienen su [propia licencia Apache-2.0](https://huggingface.co/Qwen/Qwen3.5-0.8B/blob/2fc06364715b967f1860aea9cf38778875588b17/LICENSE). Los documentos judiciales y normativos que se incorporen al piloto requieren un registro de procedencia y condiciones de uso por fuente. Git excluye los directorios de datos reales, modelos y corridas.
