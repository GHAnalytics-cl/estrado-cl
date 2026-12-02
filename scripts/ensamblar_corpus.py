"""Ensambla, audita, balancea y congela el corpus clasificado para entrenamiento MLX.

Combina candidatos anonimizados con las clasificaciones y Q&A generados por el
modelo clasificador (p. ej. Astra), verifica integridad de citas, ausencia de
PII, pares contrafácticos, cero fugas entre particiones (grupos, fechas y
similitud textual), genera el manifiesto compatible con `scripts/preparar.py`
y calcula hashes SHA-256.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import random
import re
import unicodedata

from extraer_anonimizar import OFICIO_INTERNO_RE
from preparar import CAMPOS, validar

RUT_RE = re.compile(r"\b\d{1,2}(?:\.?\d{3}){2}-[\dkK]\b|\b\d{7,8}-[\dkK]\b")
ROL_RE = re.compile(r"\b[CEVA]-\d{1,6}-\d{4}\b")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
JUZGADO_RE = re.compile(r"\b\d{1,2}\s*[°ºo]\s*Juzgado\b", re.I)
QUOTE_RE = re.compile(r"«([^»]*)»")


def norm_text(s: str) -> str:
    s = "".join(
        ch for ch in unicodedata.normalize("NFD", s)
        if unicodedata.category(ch) != "Mn"
    )
    s = re.sub(r"[^a-z0-9]+", " ", s.casefold())
    return " ".join(s.split())


def word_shingles(s: str, k: int = 5) -> set[tuple[str, ...]]:
    toks = norm_text(s).split()
    if len(toks) < k:
        return {tuple(toks)} if toks else set()
    return {tuple(toks[i : i + k]) for i in range(len(toks) - k + 1)}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / len(a | b)


def has_residual_pii(text: str) -> list[str]:
    found = []
    if OFICIO_INTERNO_RE.search(text):
        found.append("oficio_interno")
    if RUT_RE.search(text):
        found.append("rut")
    if ROL_RE.search(text):
        found.append("rol")
    if EMAIL_RE.search(text):
        found.append("email")
    if JUZGADO_RE.search(text):
        found.append("juzgado")
    return found


def verify_citations(fragmento: str, respuesta: str, cita_literal: str) -> tuple[bool, list[str]]:
    """Verifica que las citas entre «...» y `cita_literal` existan realmente en `fragmento`."""
    unmatched = []
    if not cita_literal.strip() or cita_literal not in fragmento:
        unmatched.append("cita_literal")
    for cita in QUOTE_RE.findall(respuesta):
        if not cita.strip() or cita not in fragmento:
            unmatched.append("cita_en_respuesta")
    return not unmatched, unmatched


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        try:
            rows.append(json.loads(s))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{n}: JSON inválido: {exc}") from exc
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidatos", type=Path, nargs="+", required=True)
    parser.add_argument("--clasificados", type=Path, nargs="+", required=True)
    parser.add_argument("--salida-dir", type=Path, required=True)
    parser.add_argument("--n-train", type=int, default=300)
    parser.add_argument("--n-valid", type=int, default=60)
    parser.add_argument("--n-test", type=int, default=100)
    parser.add_argument("--max-jaccard", type=float, default=0.80)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rng = random.Random(args.seed)

    cand_rows: list[dict] = []
    for p in args.candidatos:
        cand_rows.extend(load_jsonl(p))
    cand_by_id = {r["id"]: r for r in cand_rows}

    clf_by_id: dict[str, dict] = {}
    for p in args.clasificados:
        for r in load_jsonl(p):
            rid = str(r.get("id") or "").strip()
            if rid:
                clf_by_id[rid] = r

    stats = Counter()
    merged: list[dict] = []

    for cid, cand in cand_by_id.items():
        clf = clf_by_id.get(cid)
        if not clf:
            stats["sin_clasificacion"] += 1
            continue
        if clf.get("pii_ok") is not True:
            stats["descartado_pii_astra"] += 1
            continue
        if clf.get("apto_entrenamiento") is not True or clf.get("calidad_texto") == "baja":
            stats["descartado_calidad_astra"] += 1
            continue

        pregunta = str(clf.get("pregunta") or "").strip()
        respuesta = str(clf.get("respuesta") or "").strip()
        cita_literal = str(clf.get("cita_literal") or "").strip()
        if len(pregunta) < 10 or len(respuesta) < 25:
            stats["descartado_qa_vacio"] += 1
            continue

        # Doble verificación regex de PII en fragmento, pregunta y respuesta
        if has_residual_pii(cand["fragmento"]) or has_residual_pii(pregunta) or has_residual_pii(respuesta):
            stats["descartado_pii_regex"] += 1
            continue

        cites_ok, bad_cites = verify_citations(cand["fragmento"], respuesta, cita_literal)
        if not cites_ok:
            stats["descartado_cita_no_verificable"] += 1
            continue

        rec = {
            **cand,
            "tipo_actuacion": str(clf.get("tipo_actuacion") or "otro").strip(),
            "etapa_procesal": str(clf.get("etapa_procesal") or "otro").strip(),
            "resumen_procesal": str(clf.get("resumen_procesal") or "").strip(),
            "tarea_piloto": str(clf.get("tarea_piloto") or "resumir_con_cita").strip(),
            "requiere_abstencion": bool(clf.get("requiere_abstencion", False)),
            "pregunta": pregunta,
            "respuesta": respuesta,
            "cita_literal": cita_literal,
            "calidad_texto": str(clf.get("calidad_texto") or "alta").strip(),
        }
        merged.append(rec)

    # Verificar integridad de pares contrafácticos (ambas mitades deben existir)
    by_par: dict[str, list[dict]] = defaultdict(list)
    singles: list[dict] = []
    for r in merged:
        if r.get("par_id"):
            by_par[r["par_id"]].append(r)
        else:
            singles.append(r)

    valid_pairs: list[tuple[dict, dict]] = []
    for pid, items in by_par.items():
        if len(items) == 2 and len({it["particion"] for it in items}) == 1:
            items.sort(key=lambda x: 0 if x.get("rol_par") == "solo_escrito" else 1)
            valid_pairs.append((items[0], items[1]))
        else:
            stats["descartado_par_incompleto"] += len(items)

    # Reagrupar por unidades indivisibles (1 item o 1 par de 2 items) por partición
    units_by_part: dict[str, list[list[dict]]] = {"train": [], "valid": [], "test": []}
    for a, b in valid_pairs:
        units_by_part[a["particion"]].append([a, b])
    for s in singles:
        units_by_part[s["particion"]].append([s])

    # Filtrar casi-duplicados entre particiones (Jaccard sobre 5-gramas de palabras)
    # Orden de prioridad: test > valid > train (protegemos primero evaluación)
    shingles_by_part: dict[str, list[set]] = {"test": [], "valid": [], "train": []}
    clean_units: dict[str, list[list[dict]]] = {"train": [], "valid": [], "test": []}
    max_cross_j = 0.0

    for part in ("test", "valid", "train"):
        other_parts = [p for p in ("test", "valid", "train") if p != part]
        for unit in units_by_part[part]:
            unit_shingles = [word_shingles(it["fragmento"]) for it in unit]
            leak = False
            for op in other_parts:
                for os_set in shingles_by_part[op]:
                    for us in unit_shingles:
                        j = jaccard(us, os_set)
                        if j >= args.max_jaccard:
                            leak = True
                            break
                        if j > max_cross_j:
                            max_cross_j = j
                    if leak:
                        break
                if leak:
                    break
            if leak:
                stats["descartado_similitud_entre_particiones"] += len(unit)
                continue
            clean_units[part].append(unit)
            shingles_by_part[part].extend(unit_shingles)

    # Selección balanceada hasta las metas exactas (si hay excedente)
    targets = {"train": args.n_train, "valid": args.n_valid, "test": args.n_test}
    final_rows: list[dict] = []

    for part in ("train", "valid", "test"):
        units = clean_units[part]
        total_avail = sum(len(u) for u in units)
        target = targets[part]
        if total_avail <= target:
            chosen_units = units
        else:
            # Priorizar alta calidad y mantener diversidad de estratos/tareas + pares contrafácticos
            pairs_u = [u for u in units if len(u) == 2]
            singles_u = [u for u in units if len(u) == 1]
            rng.shuffle(pairs_u)
            rng.shuffle(singles_u)
            # Ordenar singles por calidad_texto alta primero y hacer round-robin por estrato
            by_estrato: dict[str, list[list[dict]]] = defaultdict(list)
            for u in singles_u:
                by_estrato[u[0]["estrato"]].append(u)
            for lst in by_estrato.values():
                lst.sort(key=lambda u: 0 if u[0]["calidad_texto"] == "alta" else 1)

            chosen_units = []
            count = 0
            # Reservar ~20% para pares contrafácticos
            pair_cap = max(2, int(round(target * 0.20)) // 2)
            for pu in pairs_u[:pair_cap]:
                if count + 2 <= target:
                    chosen_units.append(pu)
                    count += 2

            # Round-robin por estrato para balancear el resto
            estratos = sorted(by_estrato.keys())
            while count < target:
                progressed = False
                for est in estratos:
                    if by_estrato[est] and count < target:
                        chosen_units.append(by_estrato[est].pop(0))
                        count += 1
                        progressed = True
                if not progressed:
                    break

            # Si aún faltan cupos, agregar pares restantes
            for pu in pairs_u[pair_cap:]:
                if count + 2 <= target:
                    chosen_units.append(pu)
                    count += 2

        part_rows = [it for u in chosen_units for it in u]
        part_rows.sort(key=lambda x: (x["fecha"], x["id"]))
        final_rows.extend(part_rows)

    # Escribir artefactos
    args.salida_dir.mkdir(parents=True, exist_ok=True)
    manifiesto_path = args.salida_dir / "casos.jsonl"
    enriquecido_path = args.salida_dir / "casos_enriquecidos.jsonl"
    test_ciego_path = args.salida_dir / "evaluacion_ciega_test.jsonl"
    test_clave_path = args.salida_dir / "clave_test_privada.jsonl"
    resumen_path = args.salida_dir / "resumen_corpus.json"
    checksums_path = args.salida_dir / "checksums.sha256"

    with manifiesto_path.open("w", encoding="utf-8") as fm, \
         enriquecido_path.open("w", encoding="utf-8") as fe, \
         test_ciego_path.open("w", encoding="utf-8") as ftc, \
         test_clave_path.open("w", encoding="utf-8") as ftk:
        for r in final_rows:
            base_row = {k: r[k] for k in CAMPOS}
            fm.write(json.dumps(base_row, ensure_ascii=False) + "\n")
            fe.write(json.dumps(r, ensure_ascii=False) + "\n")
            if r["particion"] == "test":
                ftc.write(json.dumps({
                    "id": r["id"],
                    "grupo": r["grupo"],
                    "fecha": r["fecha"],
                    "localizador": r["localizador"],
                    "fragmento": r["fragmento"],
                    "pregunta": r["pregunta"],
                }, ensure_ascii=False) + "\n")
                ftk.write(json.dumps({
                    "id": r["id"],
                    "grupo": r["grupo"],
                    "tarea_piloto": r["tarea_piloto"],
                    "tipo_actuacion": r["tipo_actuacion"],
                    "requiere_abstencion": r["requiere_abstencion"],
                    "respuesta_referencia": r["respuesta"],
                    "cita_literal": r["cita_literal"],
                }, ensure_ascii=False) + "\n")

    # Validar con scripts/preparar.py (reglas oficiales del repo)
    validated = validar(manifiesto_path)

    # Construir resumen estadístico
    resumen: dict = {
        "total_candidatos_entrada": len(cand_rows),
        "total_clasificados_recibidos": len(clf_by_id),
        "descartes": dict(stats),
        "total_congelado": len(validated),
        "causas_unicas_totales": len({r["grupo"] for r in final_rows}),
        "max_jaccard_entre_particiones": round(max_cross_j, 4),
        "particiones": {},
    }
    for part in ("train", "valid", "test"):
        pr = [r for r in final_rows if r["particion"] == part]
        dates = [r["fecha"] for r in pr]
        resumen["particiones"][part] = {
            "ejemplos": len(pr),
            "causas_unicas": len({r["grupo"] for r in pr}),
            "rango_fechas": [min(dates), max(dates)] if dates else [],
            "pares_contrafacticos": len({r["par_id"] for r in pr if r.get("par_id")}),
            "requiere_abstencion": sum(1 for r in pr if r["requiere_abstencion"]),
            "por_tarea_piloto": dict(Counter(r["tarea_piloto"] for r in pr)),
            "por_tipo_actuacion": dict(Counter(r["tipo_actuacion"] for r in pr)),
            "por_etapa_procesal": dict(Counter(r["etapa_procesal"] for r in pr)),
            "por_estrato": dict(Counter(r["estrato"] for r in pr)),
        }

    resumen_path.write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Congelar checksums SHA-256
    files_to_hash = [manifiesto_path, enriquecido_path, test_ciego_path, test_clave_path, resumen_path]
    lines = [f"{sha256_file(p)}  {p.name}" for p in files_to_hash]
    checksums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps(resumen, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
