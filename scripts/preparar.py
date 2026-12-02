"""Valida un manifiesto JSONL y exporta entrenamiento y validación para MLX."""
import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory

SISTEMA = (
    "Eres asistente de litigación civil chilena. Responde en español. "
    "Distingue lo solicitado de lo resuelto. Fundamenta cada conclusión en el "
    "fragmento recibido. Si falta evidencia, precisa qué antecedente falta."
)
PARTICIONES = ("train", "valid", "test")
CAMPOS = ("id", "grupo", "fecha", "particion", "fuente", "localizador",
          "fragmento", "pregunta", "respuesta")


def mensajes(fila):
    consulta = (f"Documento [{fila['localizador']}]\n{fila['fragmento']}\n\n"
                f"Pregunta\n{fila['pregunta']}")
    return [{"role": "system", "content": SISTEMA},
            {"role": "user", "content": consulta}]


def validar(ruta):
    filas = []
    ids = set()
    vistos = {"grupo": {}, "fragmento": {}}
    fechas = {p: [] for p in PARTICIONES}
    for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1):
        fila = json.loads(linea)
        if not isinstance(fila, dict) or any(
            not isinstance(fila.get(k), str) or not fila[k].strip() for k in CAMPOS
        ):
            raise ValueError(f"Línea {n}: campo ausente o vacío")
        p = fila["particion"]
        if p not in fechas or fila["id"].strip() in ids:
            raise ValueError(f"Línea {n}: partición desconocida o id duplicado")
        ids.add(fila["id"].strip())
        fechas[p].append(date.fromisoformat(fila["fecha"]))
        for campo, indice in vistos.items():
            valor = " ".join(fila[campo].casefold().split())
            if indice.setdefault(valor, p) != p:
                raise ValueError(f"Línea {n}: {campo} compartido entre particiones")
        filas.append(fila)
    if not all(fechas.values()):
        raise ValueError("Se requieren train, valid y test")
    for anterior, siguiente in zip(PARTICIONES, PARTICIONES[1:]):
        if max(fechas[anterior]) >= min(fechas[siguiente]):
            raise ValueError(f"Solapamiento temporal entre {anterior} y {siguiente}")
    return filas


def exportar(filas, destino):
    if destino.exists():
        raise ValueError(f"El destino ya existe: {destino}. Usa una ruta nueva.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destino.parent) as temporal:
        salida = Path(temporal) / "mlx"
        salida.mkdir()
        for p in ("train", "valid"):
            with (salida / f"{p}.jsonl").open("w", encoding="utf-8") as archivo:
                for fila in filas:
                    if fila["particion"] == p:
                        chat = mensajes(fila) + [{"role": "assistant", "content": fila["respuesta"]}]
                        print(json.dumps({"messages": chat}, ensure_ascii=False), file=archivo)
        salida.rename(destino)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifiesto", type=Path)
    parser.add_argument("--salida", type=Path)
    args = parser.parse_args()
    try:
        filas = validar(args.manifiesto)
        if args.salida:
            exportar(filas, args.salida)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print(dict(Counter(f["particion"] for f in filas)))


if __name__ == "__main__":
    main()
