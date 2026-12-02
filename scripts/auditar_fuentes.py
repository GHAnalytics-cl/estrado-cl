"""Detecta expedientes relacionados por portada o encabezados de actuaciones.

Lee los originales privados. El informe de exclusión contiene grupos opacos,
nunca los identificadores judiciales ni el texto de los documentos.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from ensamblar_corpus import load_jsonl
from extraer_anonimizar import norm_key

ROL = r"([CEV]-\d{1,7}-\d{4})"
PORTADA = re.compile(r"^\s*ROL\s*:\s*" + ROL + r"\b", re.I | re.M)
CABECERA = re.compile(r"^\s*JUZGADO\s*:\s*([^\n]+)\n\s*(?:CAUSA\s+)?ROL\s*:\s*" + ROL + r"\b", re.I | re.M)


def tribunal(texto):
    sin_ordinal = re.sub(r"(\d+)\s*[°ºo]", r"\1", texto, flags=re.I)
    return re.sub("[^a-z0-9]", "", norm_key(sin_ordinal))


def huellas(mapa):
    texto = Path(mapa["archivo_origen"]).read_text()
    primera = texto.split("[PÁGINA 2/", 1)[0]
    numero = PORTADA.search(primera) or re.search(r"\b" + ROL + r"\b", primera[:500], re.I)
    juzgado = next((l for l in primera.splitlines()[:10] if re.search(r"Juzgado|Letras|Tribunal", l, re.I)), "")
    if not numero or not juzgado or numero[1][2:] != mapa["rol"]:
        return None
    claves = {(tribunal(c), n.upper()) for c, n in CABECERA.findall(texto)}
    claves.add((tribunal(juzgado), numero[1].upper()))
    return claves


def componentes(huellas_por_grupo):
    indice = defaultdict(set)
    for grupo, claves in huellas_por_grupo.items():
        for clave in claves:
            indice[clave].add(grupo)
    pendientes = set(huellas_por_grupo)
    while pendientes:
        grupo = pendientes.pop()
        familia = {grupo}
        cola = [grupo]
        while cola:
            actual = cola.pop()
            for clave in huellas_por_grupo[actual]:
                nuevos = pendientes & indice[clave]
                familia.update(nuevos)
                pendientes.difference_update(nuevos)
                cola.extend(nuevos)
        yield familia


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--casos", nargs="+", required=True, type=Path)
    p.add_argument("--mapas", nargs="+", required=True, type=Path)
    p.add_argument("--salida", required=True, type=Path)
    args = p.parse_args()
    filas = [r for archivo in args.casos for r in load_jsonl(archivo)]
    if len({r["id"] for r in filas}) != len(filas):
        raise ValueError("ID repetido en entradas de procedencia")
    particion = {r["grupo"]: r["particion"] for r in filas}
    if any(particion[r["grupo"]] != r["particion"] for r in filas):
        raise ValueError("Un grupo pertenece a más de una partición")
    mapas = {r["grupo"]: r for m in args.mapas for r in load_jsonl(m)}
    claves = {}
    motivos = {}
    for grupo in particion:
        sellos = huellas(mapas[grupo])
        if sellos:
            claves[grupo] = sellos
        else:
            motivos[grupo] = "portada_discordante"
    familias = Counter()
    for familia in componentes(claves):
        partes = {particion[g] for g in familia}
        if {"valid", "test"} <= partes:
            raise ValueError("Una familia conecta las dos cohortes de evaluación")
        if len(partes) > 1:
            for g in familia:
                if particion[g] == "train":
                    motivos[g] = "vinculo_documental_con_evaluacion"
        for part in partes:
            if any(particion[g] == part and g not in motivos for g in familia):
                familias[part] += 1
    if any(particion[g] != "train" for g in motivos):
        raise ValueError("Se requiere revisar la procedencia de una cohorte reservada")
    informe = {
        "grupos_examinados": len(particion),
        "grupos_excluir": motivos,
        "casos_excluidos": dict(Counter(motivos[r["grupo"]] for r in filas if r["grupo"] in motivos)),
        "familias_observadas_tras_excluir": dict(sorted(familias.items())),
    }
    with args.salida.open("x") as f:
        json.dump(informe, f, indent=2, sort_keys=True)
        f.write("\n")
    print(informe["casos_excluidos"], informe["familias_observadas_tras_excluir"])


if __name__ == "__main__":
    main()
