"""Entrena con el mismo prefijo sin razonamiento que usa predecir.py."""
import argparse
from functools import partial
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import yaml
from mlx_lm import load
from mlx_lm.lora import CONFIG_DEFAULTS, train_model
from mlx_lm.tuner.datasets import load_dataset


def sin_razonamiento(tokenizer):
    # ChatDataset calcula el offset con la plantilla por defecto en MLX-LM 0.32.2.
    tokenizer.apply_chat_template = partial(tokenizer.apply_chat_template, enable_thinking=False)
    return tokenizer


class Registro:
    def __init__(self, archivo):
        self.archivo = archivo

    def on_train_loss_report(self, info):
        print(json.dumps(info), file=self.archivo, flush=True)

    def on_val_loss_report(self, info):
        print(json.dumps(info), file=self.archivo, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    args = SimpleNamespace(**(CONFIG_DEFAULTS | yaml.safe_load(parser.parse_args().config.read_text())))
    if not args.train or args.test or (Path(args.data) / "test.jsonl").exists():
        parser.error("El entrenamiento requiere solo train y valid")
    if Path(args.adapter_path).exists():
        parser.error("El directorio del adaptador ya existe")
    np.random.seed(args.seed)
    modelo, tokenizer = load(args.model)
    train, valid, _ = load_dataset(args, sin_razonamiento(tokenizer))
    if len(valid) % args.batch_size:
        parser.error("El lote debe dividir la validación para evaluar todas sus filas")
    registro = Path(args.adapter_path).parent / "metricas_entrenamiento.jsonl"
    registro.parent.mkdir(parents=True, exist_ok=True)
    with registro.open("x") as archivo:
        train_model(args, modelo, train, valid, Registro(archivo))


if __name__ == "__main__":
    main()
