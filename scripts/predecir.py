"""Genera respuestas pareadas por id para revisar base y adaptador a ciegas."""
import argparse
import json
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter

from preparar import mensajes, validar


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifiesto", type=Path)
    p.add_argument("salida", type=Path)
    p.add_argument("--particion", choices=("valid", "test"), default="valid")
    p.add_argument("--modelo", default="modelos/qwen3.5-0.8b")
    p.add_argument("--adaptador")
    p.add_argument("--despues-de", help="En una salida nueva, empezar tras el último ID ya completado de la partición")
    p.add_argument("--mediciones", type=Path, help="JSONL opcional con tiempo de generación por ID")
    args = p.parse_args()
    filas = [f for f in validar(args.manifiesto) if f["particion"] == args.particion]
    if args.despues_de:
        ids = [f["id"] for f in filas]
        if args.despues_de not in ids:
            p.error("El ID de continuación no pertenece a la partición")
        filas = filas[ids.index(args.despues_de) + 1:]
    if args.mediciones and args.mediciones.resolve() == args.salida.resolve():
        p.error("Predicciones y mediciones necesitan archivos distintos")
    if args.salida.exists() or (args.mediciones and args.mediciones.exists()):
        p.error("Se requiere un archivo de salida nuevo")
    import mlx.core as mx
    from mlx_lm import generate, load
    from mlx_lm.sample_utils import make_sampler

    modelo, tokenizer = load(args.modelo, adapter_path=args.adaptador)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as archivos:
        tiempos = None
        if args.mediciones:
            args.mediciones.parent.mkdir(parents=True, exist_ok=True)
            tiempos = archivos.enter_context(args.mediciones.open("x", encoding="utf-8"))
        salida = archivos.enter_context(args.salida.open("x", encoding="utf-8"))
        for fila in filas:
            inicio = perf_counter()
            prompt = tokenizer.apply_chat_template(
                mensajes(fila), tokenize=True, add_generation_prompt=True,
                enable_thinking=False, return_dict=False,
            )
            respuesta = generate(modelo, tokenizer, prompt=prompt, max_tokens=384,
                                 sampler=make_sampler(temp=0.0))
            if tiempos is not None:
                medida = {"id": fila["id"], "segundos": perf_counter() - inicio,
                          "pico_mlx_acumulado_bytes": mx.get_peak_memory()}
                print(json.dumps(medida), file=tiempos, flush=True)
            print(json.dumps({"id": fila["id"], "respuesta": respuesta}, ensure_ascii=False),
                  file=salida, flush=True)


if __name__ == "__main__":
    main()
