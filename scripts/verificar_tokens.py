"""Verifica presupuesto de tokens, máscara de prompt y compatibilidad MLX con Qwen3.5-0.8B."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import statistics

from mlx_lm.tokenizer_utils import load as load_tokenizer
from mlx_lm.tuner.datasets import ChatDataset

from entrenar import sin_razonamiento
from preparar import mensajes, validar


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifiesto", type=Path)
    parser.add_argument("--modelo", type=Path, default=Path("modelos/qwen3.5-0.8b"))
    parser.add_argument("--max-seq-length", type=int, default=2048)
    args = parser.parse_args()

    filas = validar(args.manifiesto)
    tokenizer = sin_razonamiento(load_tokenizer(args.modelo))

    por_particion: dict[str, list[int]] = {"train": [], "valid": [], "test": []}
    prefijos: list[int] = []
    excedidos: list[tuple[str, int]] = []
    errores_mascara: list[str] = []

    for fila in filas:
        prompt = mensajes(fila)
        chat = {"messages": prompt + [{"role": "assistant", "content": fila["respuesta"]}]}
        tokens, offset = ChatDataset([chat], tokenizer, mask_prompt=True).process(chat)
        infer = tokenizer.apply_chat_template(
            prompt,
            add_generation_prompt=True,
            enable_thinking=False,
            return_dict=False,
        )
        n_tok = len(tokens)
        por_particion[fila["particion"]].append(n_tok)
        prefijos.append(offset)
        if n_tok > args.max_seq_length:
            excedidos.append((fila["id"], n_tok))
        if offset != len(infer) or tokens[:offset] != infer:
            errores_mascara.append(f"{fila['id']}: prefijo no coincide con apply_chat_template")
        decoded_target = tokenizer.decode(tokens[offset:])
        if not decoded_target.startswith(fila["respuesta"]):
            errores_mascara.append(f"{fila['id']}: respuesta no visible tras offset de máscara")

    resumen = {
        "total_ejemplos": len(filas),
        "max_seq_length": args.max_seq_length,
        "excedidos": len(excedidos),
        "errores_mascara": len(errores_mascara),
        "prefijo_mediana_tokens": int(statistics.median(prefijos)),
        "particiones": {
            p: {
                "n": len(vals),
                "min": min(vals),
                "mediana": int(statistics.median(vals)),
                "p95": sorted(vals)[int(0.95 * (len(vals) - 1))],
                "max": max(vals),
            }
            for p, vals in por_particion.items()
            if vals
        },
    }
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    if excedidos:
        print("Ejemplos que exceden max_seq_length:", excedidos[:10])
    if errores_mascara:
        print("Errores de máscara:", errores_mascara[:10])
    if excedidos or errores_mascara:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
