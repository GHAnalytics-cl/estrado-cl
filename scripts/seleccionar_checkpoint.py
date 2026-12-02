"""Mide cada archivo de pesos ya guardado sobre toda la validación."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
from types import SimpleNamespace

import numpy as np
from mlx_lm import load
from mlx_lm.tuner.datasets import CacheDataset, load_dataset
from mlx_lm.tuner.trainer import evaluate

from entrenar import sin_razonamiento


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adaptador", type=Path)
    parser.add_argument("salida", type=Path)
    args = parser.parse_args()
    config = args.adaptador / "adapter_config.json"
    opciones = SimpleNamespace(**json.loads(config.read_text()))
    pesos = sorted(args.adaptador.glob("[0-9]*_adapters.safetensors"))
    if not pesos or args.salida.exists():
        parser.error("Se requieren checkpoints y un destino nuevo")
    modelo, tokenizer = load(opciones.model, adapter_path=str(args.adaptador))
    _, valid, _ = load_dataset(opciones, sin_razonamiento(tokenizer))
    if not len(valid) or len(valid) % opciones.batch_size:
        parser.error("El lote debe cubrir la validación completa")
    valid = CacheDataset(valid)
    mediciones = []
    for archivo in pesos:
        modelo.load_weights(str(archivo), strict=False)
        np.random.seed(opciones.seed)
        perdida = evaluate(modelo, valid, opciones.batch_size, -1, opciones.max_seq_length)
        if not math.isfinite(perdida):
            raise ValueError("Pérdida no finita")
        mediciones.append({"archivo": archivo.name, "paso": int(archivo.name.split("_")[0]), "val_loss": perdida})
    mejor = min(mediciones, key=lambda m: (m["val_loss"], m["paso"]))
    args.salida.mkdir(parents=True)
    shutil.copyfile(config, args.salida / config.name)
    destino = args.salida / "adapters.safetensors"
    shutil.copyfile(args.adaptador / mejor["archivo"], destino)
    resumen = {"elegido": mejor, "sha256": hashlib.sha256(destino.read_bytes()).hexdigest(), "mediciones": mediciones}
    (args.salida / "seleccion.json").write_text(json.dumps(resumen, indent=2) + "\n")
    print(json.dumps(resumen))


if __name__ == "__main__":
    main()
