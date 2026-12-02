# Estado del proyecto y guía para retomar

**Última actualización:** 2026-12-01  
**Estado general:** Primer ciclo experimental en `Qwen3.5-0.8B` **cerrado y documentado** ([resultados-piloto.md](resultados-piloto.md)). El adaptador mejora con holgura al modelo base (+31,0 pp en prueba, 31–0 en duelos pareados), pero **no cumple el criterio de avance** de [plan.md](plan.md) por registrar 23 errores críticos en 21/90 causas (el umbral exige 0).

---

## 1. Qué quedó listo en el repositorio

### Código y configuración (versionado en Git)
- **Pipeline de datos:**
  - [extraer_anonimizar.py](../scripts/extraer_anonimizar.py): extracción de piezas desde eBooks PJUD + anonimización multipaso (incluye parches de regresión para identificadores de custodia y números internos de oficio con variantes OCR).
  - [auditar_fuentes.py](../scripts/auditar_fuentes.py) y [congelar_v2.py](../scripts/congelar_v2.py): control documental de vínculos entre expedientes/familias y congelación de corpus v2.
  - [ensamblar_corpus.py](../scripts/ensamblar_corpus.py), [preparar.py](../scripts/preparar.py) y [verificar_tokens.py](../scripts/verificar_tokens.py): verificación literal de citas, control de similitud Jaccard entre particiones, exportación MLX sin `test` y verificación de máscara/presupuesto (`≤ 2048` tokens).
- **Entrenamiento y evaluación:**
  - [entrenar.py](../scripts/entrenar.py), [seleccionar_checkpoint.py](../scripts/seleccionar_checkpoint.py), [predecir.py](../scripts/predecir.py) (soporta reanudación limpia con `--despues-de` ante interrupciones de Metal) y [evaluar_valid.py](../scripts/evaluar_valid.py) (pares ciegos aleatorizados + bootstrap pareado por causa de 10.000 réplicas).
  - Configuraciones LoRA: [lora.yaml](../config/lora.yaml) (`piloto-01`), [lora-p02.yaml](../config/lora-p02.yaml) (`piloto-02` / control ganador `0.8B`) y [lora-p03.yaml](../config/lora-p03.yaml) (`piloto-03` sobre v2).
- **Documentación y pruebas:**
  - [plan.md](plan.md), [pipeline_datos.md](pipeline_datos.md), [resultados-piloto.md](resultados-piloto.md) y [test_pipeline.py](../tests/test_pipeline.py) (`9/9` pruebas pasando).

### Artefactos locales (fuera de Git por `.gitignore`)
- `datos/piloto/` (v1: 260/55/100) y `datos/piloto-v2/` (v2 depurado: 601/55/100, con `checksums.sha256` y `mlx/`).
- `datos/privado/`: tablas de correspondencia de origen (nunca publicar ni commitear).
- `modelos/qwen3.5-0.8b` (rev `2fc06364715b967f1860aea9cf38778875588b17`) y `modelos/qwen3.5-2b` (rev `15852e8c16360a2fea060d615a32b45270f8a8fc`, ya descargado y calibrado en `mlx-lm 0.32.2`).
- `corridas/`: `piloto-01`, `piloto-02`, `piloto-03`, `control-p02-v2` (ganador congelado), `piloto-2b` (calibración) y `test-oficial-08b` (cierre de los 100 casos de prueba).

---

## 2. Resumen técnico de aprendizajes

1. **Arquitectura híbrida de Qwen3.5:** tiene 18 capas `linear_attn` + 6 `self_attn` + 24 `mlp`. Adaptar `linear_attn.*` desestabiliza la pérdida y ralentiza el entrenamiento; mantener `linear_attn` congelado y adaptar las 12 capas superiores (`self_attn.{q,k,v,o}_proj` + `mlp.{gate,up,down}_proj`, `rank 16`, `scale 16`, `adamw`) resultó estable y multiplicó el desempeño frente a entrenar solo `q/v`.
2. **Techo de capacidad de 0,8B:** en validación v2, ampliar `train` de 258 a 601 casos (`piloto-03`) bajó `val_loss` a `1,3342` pero **no mejoró la rúbrica** (17/55 vs. 23/55 del control `control-p02-v2`). En los 10 pares contrafácticos de `test`, ningún modelo `0,8B` acertó ambas mitades simultáneamente.
3. **Los 4 modos de fallo residuales en `test` (23 errores críticos):**
   - Confusión petición vs. decisión judicial (9/23).
   - Confusión entre actuación ordenada, practicada o certificada (6/23).
   - Omisión o contradicción de pronunciamientos materiales / otrosíes (5/23).
   - Invención de monto, medida o alcance (3/23).

---

## 3. Recomendaciones priorizadas para seguir mañana

### Prioridad 1 — Probar `Qwen3.5-2B` en una ventana sin límite de 15 min (alto impacto)
`Qwen3.5-2B` ya está descargado y validado en `mlx-lm 0.32.2`, pero se excluyó ayer solo por el tope de 15 min (su corrida comparable sobre v2 proyecta ~18–21 min con lote 5 o ~40 min con lote 1). Es la prueba más informativa para separar **límite de capacidad del 0,8B** vs. **límite del corpus**.
- **Acción:** crear `config/lora-2b.yaml` (mismas proyecciones `self_attn + mlp`, `linear_attn` congelado, `rank 16`, `scale 16`, `adamw`, `lr 3e-5`), medir `base-valid.jsonl` de `2B` sobre los 55 casos de `datos/piloto-v2/casos.jsonl`, entrenar en `corridas/piloto-2b-v2/` y comparar en `valid` contra `control-p02-v2` (23/55, 11 críticos).
- **Si `2B` todavía deja errores críticos en pares contrafácticos:** probar `Qwen3.5-4B` (o `Qwen3-4B`) antes de invertir en más datos.

### Prioridad 2 — Revisión humana por abogado chileno sobre una muestra ciega
Toda la evaluación hasta ahora fue realizada por modelos (primaria + segunda lectura local de 20 casos, con acuerdo de 29/40 en la métrica principal).
- **Acción:** exportar un paquete ciego legible (20–30 casos de `valid` o `test`, sin revelar qué variante es cuál) para que un abogado chileno puntúe con la rúbrica de [plan.md](plan.md) y calibre dónde el juez automático es demasiado estricto o demasiado indulgente.

### Prioridad 3 — Atacar los 2 modos de fallo dominantes (15/23 críticos) con entrenamiento focalizado
Más allá del tamaño del modelo, 15 de los 23 errores críticos en `test` vienen de dos fronteras procesales muy concretas:
1. **Petición vs. resolución** (especialmente en pares contrafácticos y escritos con múltiples otrosíes).
2. **Orden judicial vs. diligencia efectivamente practicada/certificada** (p. ej. no confundir *"exhórtese"* con exhorto diligenciado, ni sentencia dictada con sentencia certificada ejecutoriada).
- **Acción:** en una nueva cohorte de prueba (`datos/piloto-v3/`, ya que el `test` de v2 ya fue abierto y no debe reusarse para decisiones oficiales), equilibrar `train` con más pares mínimos que contrasten explícitamente:
  - `escrito solo` vs. `escrito + resolución`
  - `resolución que ordena` vs. `certificación / actuación que acredita cumplimiento`
  - `resolución de un otrosí` vs. `resolución mixta (accede a uno, rechaza otro)`

### Prioridad 4 — Mitigar interrupciones de Metal en corridas largas
Durante el cierre hubo recuperaciones de GPU Metal tanto en `entrenamiento` con lote 5 como en inferencia larga.
- **Acción:** preferir `batch_size: 1` (o `2`) con `grad_checkpoint` si se escala a `2B`/`4B`, ejecutar entrenamientos largos cuando `oMLX` local no esté bajo carga pesada de GPU, y aprovechar `--despues-de` en `scripts/predecir.py` si un lote de inferencia se corta.

---

## 4. Checklist rápida para arrancar mañana

```sh
# Desde la raíz del repo
# 1. Confirmar estado limpio y tests
git status
python3 -m unittest discover -s tests -v

# 2. Verificar integridad del corpus v2 sellado
(cd datos/piloto-v2 && shasum -a 256 -c checksums.sha256)

# 3. Revisar resumen actual de valid y test antes de lanzar 2B
cat corridas/test-oficial-08b/eval-test/resumen_juicio.json
```

> **Regla de higiene antes de cualquier nueva decisión oficial:** el `test` de v2 (100 casos) ya fue evaluado una vez; usarlo solo como referencia diagnóstica histórica. Cualquier nuevo candidato (`2B`, `4B` o `v3`) que aspire a validación oficial debe evaluarse sobre una **cohorte de prueba nueva y disjunta** (ver [plan.md](plan.md)).
