"""Extiende train con filas revisadas y conserva test byte a byte."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from ensamblar_corpus import has_residual_pii, jaccard, load_jsonl, word_shingles
from extraer_anonimizar import CUSTODIA_RE
from preparar import CAMPOS, validar


def reparar_identificadores(fila):
    if fila["particion"] == "test":
        return fila
    cambios = {m["numero"]: "[NUM_CUSTODIA]" for m in CUSTODIA_RE.finditer(fila["fragmento"])}
    for m in re.finditer(r"\(Of\.(\d{3,6}-20\d{2})\)", fila["fragmento"]):
        cambios[m[1]] = "[NUM_OFICIO]"
    copia = dict(fila)
    for campo in ("fragmento", "respuesta", "cita_literal", "resumen_procesal", "pregunta"):
        for valor, etiqueta in cambios.items():
            copia[campo] = re.sub(r"(?<!\d)" + re.escape(valor) + r"(?!\d)", etiqueta, copia[campo])
    return copia


def verificar(filas):
    ids = set()
    grupos_par = {}
    por_particion = {}
    for r in filas:
        if r["id"] in ids:
            raise ValueError("ID repetido")
        ids.add(r["id"])
        fragmento = r["fragmento"]
        citas = [r["cita_literal"], *re.findall("«([^»]*)»", r["respuesta"])]
        if any(not c or c not in fragmento for c in citas):
            raise ValueError("Cita no literal")
        if has_residual_pii(json.dumps(r, ensure_ascii=False)) or CUSTODIA_RE.search(fragmento):
            raise ValueError("Identificador residual")
        if r.get("par_id"):
            grupos_par.setdefault(r["par_id"], []).append(r)
        por_particion.setdefault(r["particion"], []).append(word_shingles(fragmento))
    for par in grupos_par.values():
        roles = {r["rol_par"] for r in par}
        preguntas = {(r["grupo"], r["particion"], r["pregunta"]) for r in par}
        if len(par) != 2 or roles != {"solo_escrito", "escrito_y_resolucion"} or len(preguntas) != 1:
            raise ValueError("Par incompleto o inconsistente")
    maximo = max(jaccard(a, b) for p, aa in por_particion.items()
                 for q, bb in por_particion.items() if p < q for a in aa for b in bb)
    if maximo >= 0.8:
        raise ValueError("Plantilla compartida entre particiones")
    return maximo


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original", type=Path, required=True)
    p.add_argument("--revisados", type=Path, nargs="+", required=True)
    p.add_argument("--excluir-grupos", type=Path, nargs="+", required=True)
    p.add_argument("--auditoria-fuentes", required=True, type=Path)
    p.add_argument("--salida", type=Path, required=True)
    args = p.parse_args()
    v1 = load_jsonl(args.original / "casos_enriquecidos.jsonl")
    original_simple = validar(args.original / "casos.jsonl")
    if [{k: r[k] for k in CAMPOS} for r in v1] != original_simple:
        raise ValueError("Las dos versiones de v1 discrepan")
    excluidos = {r["grupo"] for a in args.excluir_grupos for r in load_jsonl(a)}
    excluidos.update(r["grupo"] for r in v1)
    nuevos = [r for a in args.revisados for r in load_jsonl(a)]
    for r in nuevos:
        if (r["particion"] != "train" or r["fecha"] > "2026-05-29"
                or r["grupo"] in excluidos or r.get("pii_ok") is not True):
            raise ValueError("Una fila nueva incumple los requisitos de admisión")
    auditoria = json.loads(args.auditoria_fuentes.read_text())
    grupos = {r["grupo"] for r in v1 + nuevos}
    excluir_fuente = set(auditoria["grupos_excluir"])
    if auditoria["grupos_examinados"] != len(grupos) or not excluir_fuente <= grupos:
        raise ValueError("El alcance de la auditoría de fuentes discrepa del corpus")
    descartes = Counter(auditoria["grupos_excluir"][r["grupo"]] for r in v1 + nuevos
                        if r["grupo"] in excluir_fuente)
    if dict(descartes) != auditoria["casos_excluidos"]:
        raise ValueError("Las filas excluidas discrepan de la auditoría de fuentes")
    if any(r["particion"] != "train" and r["grupo"] in excluir_fuente for r in v1):
        raise ValueError("Las exclusiones de procedencia solo pueden afectar a train")
    v1 = [r for r in v1 if r["grupo"] not in excluir_fuente]
    nuevos = [r for r in nuevos if r["grupo"] not in excluir_fuente]
    reparados = [reparar_identificadores(r) for r in v1]
    filas = sorted((r for r in reparados + nuevos if r["particion"] == "train"), key=lambda r: (r["fecha"], r["id"]))
    filas += [r for r in reparados if r["particion"] != "train"]
    maximo = verificar(filas)
    if sum(r["particion"] == "train" for r in filas) < 600:
        raise ValueError("Se requieren al menos 600 ejemplos en train")
    args.salida.mkdir(exist_ok=True, parents=True)
    archivos = ["casos.jsonl", "casos_enriquecidos.jsonl", "resumen_corpus.json"]
    if any((args.salida / n).exists() for n in archivos):
        raise FileExistsError("El destino ya contiene un manifiesto")
    resumen = {
        "max_jaccard": maximo,
        "particiones": {},
        "cambios_v1": dict(Counter(r["particion"] for r, o in zip(reparados, v1) if r != o)),
    }
    for part in ("train", "valid", "test"):
        bloque = [r for r in filas if r["particion"] == part]
        fechas = [r["fecha"] for r in bloque]
        resumen["particiones"][part] = {
            "n": len(bloque), "causas": len({r["grupo"] for r in bloque}),
            "fechas": [min(fechas), max(fechas)],
            "pares": len({r["par_id"] for r in bloque if r.get("par_id")}),
        }

    with TemporaryDirectory(dir=args.salida) as temporal:
        tmp = Path(temporal)
        for nombre in archivos[:2]:
            with (tmp / nombre).open("xb") as f:
                for r in filas:
                    if r["particion"] != "test":
                        obj = {k: r[k] for k in CAMPOS} if nombre == "casos.jsonl" else r
                        f.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
                with (args.original / nombre).open("rb") as original:
                    f.writelines(linea for linea in original if json.loads(linea)["particion"] == "test")
        validar(tmp / archivos[0])
        (tmp / archivos[2]).write_text(json.dumps(resumen, indent=2) + "\n")
        publicados = []
        try:
            for nombre in archivos:
                destino = args.salida / nombre
                destino.hardlink_to(tmp / nombre)
                publicados.append(destino)
        except OSError:
            for destino in publicados:
                destino.unlink()
            raise
    print(json.dumps(resumen, ensure_ascii=False))


if __name__ == "__main__":
    main()
