"""Mide métricas automáticas, arma pares ciegos aleatorizados y agrega juicios pareados por causa."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import re
import statistics
import unicodedata

QUOTE_RE = re.compile(r"«([^»]{4,})»")
ABSTENTION_RE = re.compile(
    r"\b(?:falta\s+(?:la\s+resoluci[oó]n|el\s+escrito|el\s+oficio|la\s+notificaci[oó]n|antecedente|evidencia|informaci[oó]n|documento|conocer|saber)|"
    r"no\s+(?:consta|permite\s+saber|es\s+posible\s+(?:saber|determinar|establecer|confirmar)|se\s+(?:acompaña|indica|precisa|especifica|informa|puede\s+determinar)|hay\s+resoluci[oó]n)|"
    r"solo\s+(?:contiene|consta|dice|aparece|se\s+observa|se\s+presenta)|"
    r"sin\s+(?:resoluci[oó]n|pronunciamiento|antecedente)|"
    r"no\s+se\s+pronuncia\s+sobre\s+el\s+fondo)\b",
    re.IGNORECASE,
)


def norm_text(s: str) -> str:
    s = "".join(
        ch for ch in unicodedata.normalize("NFD", s)
        if unicodedata.category(ch) != "Mn"
    )
    s = re.sub(r"[^a-z0-9]+", " ", s.casefold())
    return " ".join(s.split())


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def por_id(filas: list[dict]) -> dict[str, dict]:
    indice = {fila["id"]: fila for fila in filas}
    if len(indice) != len(filas):
        raise ValueError("Hay IDs duplicados")
    return indice


def quote_metrics(fragmento: str, respuesta: str) -> tuple[int, int]:
    """Retorna (total_citas_guillemets, citas_verificadas_en_fragmento)."""
    quotes = QUOTE_RE.findall(respuesta)
    if not quotes:
        return 0, 0
    nfrag = norm_text(fragmento)
    verified = 0
    for q in quotes:
        parts = [norm_text(p) for p in re.split(r"\.\.\.|…|\[\.\.\.\]", q) if len(norm_text(p)) >= 4]
        if parts and all(p in nfrag for p in parts):
            verified += 1
    return len(quotes), verified


def auto_metrics(cases: list[dict], preds: dict[str, str]) -> dict:
    n = len(cases)
    with_quote = 0
    total_quotes = 0
    verified_quotes = 0
    hallucinated_quote_resp = 0
    lengths = []
    abst_tp = abst_fn = abst_fp = abst_tn = 0

    for c in cases:
        resp = preds[c["id"]]
        lengths.append(len(resp))
        tq, vq = quote_metrics(c["fragmento"], resp)
        if tq > 0:
            with_quote += 1
            total_quotes += tq
            verified_quotes += vq
            if vq < tq:
                hallucinated_quote_resp += 1
        has_abst = bool(ABSTENTION_RE.search(resp))
        req_abst = bool(c.get("requiere_abstencion", False))
        if req_abst and has_abst:
            abst_tp += 1
        elif req_abst and not has_abst:
            abst_fn += 1
        elif not req_abst and has_abst:
            abst_fp += 1
        else:
            abst_tn += 1

    return {
        "n": n,
        "longitud_mediana_chars": int(statistics.median(lengths)) if lengths else 0,
        "respuestas_con_cita": with_quote,
        "tasa_respuestas_con_cita": round(with_quote / n, 4) if n else 0.0,
        "total_citas": total_quotes,
        "citas_verificadas": verified_quotes,
        "precision_citas_verificables": round(verified_quotes / total_quotes, 4) if total_quotes else 0.0,
        "respuestas_con_cita_no_localizable": hallucinated_quote_resp,
        "senal_abstencion_recall_en_requeridos": round(abst_tp / (abst_tp + abst_fn), 4) if (abst_tp + abst_fn) else 0.0,
        "senal_abstencion_falsos_rechazos": abst_fp,
        "abstencion_matriz": {"tp": abst_tp, "fn": abst_fn, "fp": abst_fp, "tn": abst_tn},
    }


def paired_bootstrap_ci(
    rows_by_grupo: dict[str, list[tuple[int, int]]],
    n_resamples: int = 10000,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Intervalo de confianza 95% pareado remuestreando causas completas (delta = lora - base)."""
    rng = random.Random(seed)
    grupos = sorted(rows_by_grupo)
    k = len(grupos)
    all_pairs = [p for g in grupos for p in rows_by_grupo[g]]
    obs_delta = sum(b - a for a, b in all_pairs) / len(all_pairs)
    deltas = []
    for _ in range(n_resamples):
        num = 0
        den = 0
        for _ in range(k):
            g = grupos[rng.randrange(k)]
            for a, b in rows_by_grupo[g]:
                num += (b - a)
                den += 1
        deltas.append(num / den)
    deltas.sort()
    lo = deltas[int(0.025 * n_resamples)]
    hi = deltas[int(0.975 * n_resamples)]
    return round(obs_delta, 4), round(lo, 4), round(hi, 4)


def cmd_preparar_ciego(args: argparse.Namespace) -> None:
    cases = [c for c in load_jsonl(args.enriquecidos) if c["particion"] == args.particion]
    esperados = set(por_id(cases))
    if not esperados:
        raise ValueError("La partición está vacía")
    base_preds, lora_preds = [
        {k: r["respuesta"] for k, r in por_id(load_jsonl(p)).items()}
        for p in (args.base, args.lora)
    ]
    if any(set(preds) != esperados or any(not r.strip() for r in preds.values())
           for preds in (base_preds, lora_preds)):
        raise ValueError("Cada variante debe contener una respuesta por ID de la partición")

    report = {
        "particion": args.particion,
        "base": auto_metrics(cases, base_preds),
        "lora": auto_metrics(cases, lora_preds),
    }

    rng = random.Random(args.seed)
    blind_rows = []
    key_map = {}
    for c in cases:
        cid = c["id"]
        flip = rng.choice([True, False])
        if flip:
            var_a, var_b = lora_preds[cid], base_preds[cid]
            key_map[cid] = {"A": "lora", "B": "base"}
        else:
            var_a, var_b = base_preds[cid], lora_preds[cid]
            key_map[cid] = {"A": "base", "B": "lora"}
        blind_rows.append({
            "id": cid,
            "grupo": c["grupo"],
            "tarea_piloto": c["tarea_piloto"],
            "tipo_actuacion": c["tipo_actuacion"],
            "requiere_abstencion": c["requiere_abstencion"],
            "par_id": c.get("par_id"),
            "rol_par": c.get("rol_par"),
            "localizador": c["localizador"],
            "fragmento": c["fragmento"],
            "pregunta": c["pregunta"],
            "referencia": c["respuesta"],
            "variante_A": var_a,
            "variante_B": var_b,
        })

    archivos = {
        "metricas_automaticas.json": json.dumps(report, ensure_ascii=False, indent=2),
        "comparacion_ciega.jsonl": "\n".join(json.dumps(r, ensure_ascii=False) for r in blind_rows),
        "clave_ciega.json": json.dumps(key_map, ensure_ascii=False, indent=2),
    }
    args.salida_dir.mkdir(parents=True, exist_ok=True)
    if any((args.salida_dir / n).exists() for n in archivos):
        raise FileExistsError("Ya existe una comparación en este destino")
    publicados = []
    try:
        for nombre, contenido in archivos.items():
            destino = args.salida_dir / nombre
            with destino.open("x", encoding="utf-8") as f:
                publicados.append(destino)
                f.write(contenido + "\n")
    except OSError:
        for archivo in publicados:
            archivo.unlink()
        raise
    print(json.dumps(report, ensure_ascii=False, indent=2))


def cmd_resumir_juicio(args: argparse.Namespace) -> None:
    cases = por_id(load_jsonl(args.enriquecidos))
    key_map = json.loads(args.clave.read_text(encoding="utf-8"))
    judgments = load_jsonl(args.juicio)

    ids = set(por_id(judgments))
    if ids != set(key_map) or not ids or not ids <= cases.keys():
        raise ValueError("Los juicios y la clave deben cubrir los mismos IDs conocidos")
    particiones = {cases[i]["particion"] for i in ids}
    if len(particiones) != 1 or ids != {i for i, c in cases.items() if c["particion"] in particiones}:
        raise ValueError("Se requiere una partición completa")
    campos = ("resolucion_correcta_y_fundada", "cita_fiel", "cita_omitida",
              "abstencion_correcta", "falso_rechazo", "error_critico")
    for j in judgments:
        if sorted(key_map[j["id"]].values()) != ["base", "lora"]:
            raise ValueError("Clave de variantes inválida")
        for slot in ("A", "B"):
            if any(type(j[f"variante_{slot}"].get(k)) is not bool for k in campos):
                raise ValueError("Cada dictamen debe contener seis indicadores booleanos")

    agg = {
        v: {
            "n": 0,
            "resolucion_correcta_y_fundada": 0,
            "cita_fiel": 0,
            "cita_omitida": 0,
            "abstencion_correcta": 0,
            "abstencion_requerida_total": 0,
            "falso_rechazo": 0,
            "contestable_total": 0,
            "error_critico_respuestas": 0,
            "error_critico_causas": set(),
            "por_tarea": defaultdict(lambda: {"ok": 0, "n": 0}),
        }
        for v in ("base", "lora")
    }
    by_grupo: dict[str, list[tuple[int, int]]] = defaultdict(list)
    grupos_tarea = defaultdict(set)
    wins = {"lora": 0, "base": 0, "empate": 0}

    for j in judgments:
        cid = j["id"]
        c = cases[cid]
        km = key_map[cid]
        grupos_tarea[c["tarea_piloto"]].add(c["grupo"])
        scores = {}
        for slot in ("A", "B"):
            var = km[slot]
            d = j[f"variante_{slot}"]
            a = agg[var]
            a["n"] += 1
            ok = 1 if d.get("resolucion_correcta_y_fundada") else 0
            scores[var] = ok
            a["resolucion_correcta_y_fundada"] += ok
            a["por_tarea"][c["tarea_piloto"]]["n"] += 1
            a["por_tarea"][c["tarea_piloto"]]["ok"] += ok
            if d.get("cita_fiel"):
                a["cita_fiel"] += 1
            if d.get("cita_omitida"):
                a["cita_omitida"] += 1
            if c.get("requiere_abstencion"):
                a["abstencion_requerida_total"] += 1
                if d.get("abstencion_correcta"):
                    a["abstencion_correcta"] += 1
            else:
                a["contestable_total"] += 1
                if d.get("falso_rechazo"):
                    a["falso_rechazo"] += 1
            if d.get("error_critico"):
                a["error_critico_respuestas"] += 1
                a["error_critico_causas"].add(c["grupo"])

        by_grupo[c["grupo"]].append((scores["base"], scores["lora"]))
        if scores["lora"] > scores["base"]:
            wins["lora"] += 1
        elif scores["base"] > scores["lora"]:
            wins["base"] += 1
        else:
            wins["empate"] += 1

    delta, ci_lo, ci_hi = paired_bootstrap_ci(by_grupo)
    out = {
        "n_evaluados": len(judgments),
        "causas_independientes": len(by_grupo),
        "delta_principal_lora_menos_base": delta,
        "ic95_pareado_por_causa": [ci_lo, ci_hi],
        "victorias_pareadas": wins,
        "causas_por_tarea": {t: len(gs) for t, gs in sorted(grupos_tarea.items())},
        "bootstrap": {"unidad": "grupo", "remuestreos": 10000, "semilla": 42},
    }
    for v in ("base", "lora"):
        a = agg[v]
        indice = 0 if v == "base" else 1
        margenes = {g: [(0, par[indice]) for par in pares] for g, pares in by_grupo.items()}
        _, inferior, superior = paired_bootstrap_ci(margenes)
        n = max(1, a["n"])
        out[v] = {
            "resolucion_correcta_y_fundada": f"{a['resolucion_correcta_y_fundada']}/{a['n']}",
            "ic95_principal_por_causa": [inferior, superior],
            "tasa_principal": round(a["resolucion_correcta_y_fundada"] / n, 4),
            "cita_fiel": f"{a['cita_fiel']}/{a['n']}",
            "tasa_cita_fiel": round(a["cita_fiel"] / n, 4),
            "cita_omitida": a["cita_omitida"],
            "abstencion_correcta": f"{a['abstencion_correcta']}/{a['abstencion_requerida_total']}",
            "tasa_abstencion_correcta": round(a["abstencion_correcta"] / max(1, a["abstencion_requerida_total"]), 4),
            "falsos_rechazos": f"{a['falso_rechazo']}/{a['contestable_total']}",
            "errores_criticos_respuestas": a["error_critico_respuestas"],
            "errores_criticos_causas": len(a["error_critico_causas"]),
            "por_tarea": {
                t: f"{vals['ok']}/{vals['n']} ({round(100 * vals['ok'] / max(1, vals['n']), 1)}%)"
                for t, vals in sorted(a["por_tarea"].items())
            },
        }
    if args.salida:
        args.salida.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("preparar-ciego")
    p1.add_argument("--enriquecidos", type=Path, required=True)
    p1.add_argument("--base", type=Path, required=True)
    p1.add_argument("--lora", type=Path, required=True)
    p1.add_argument("--particion", choices=("valid", "test"), default="valid")
    p1.add_argument("--salida-dir", type=Path, required=True)
    p1.add_argument("--seed", type=int, default=42)
    p1.set_defaults(func=cmd_preparar_ciego)

    p2 = sub.add_parser("resumir-juicio")
    p2.add_argument("--enriquecidos", type=Path, required=True)
    p2.add_argument("--clave", type=Path, required=True)
    p2.add_argument("--juicio", type=Path, required=True)
    p2.add_argument("--salida", type=Path)
    p2.set_defaults(func=cmd_resumir_juicio)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
