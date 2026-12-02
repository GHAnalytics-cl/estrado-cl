"""Extrae actuaciones civiles desde eBooks PJUD, las anonimiza y arma una muestra estratificada.

Uso típico:
    python3 scripts/extraer_anonimizar.py \
        --origen /ruta/privada/lawyer_ebooks/output \
        --salida datos/piloto/candidatos_anonimizados.jsonl \
        --mapa-privado datos/privado/correspondencias.jsonl
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import random
import re
import unicodedata

PAGE_HEADER_RE = re.compile(
    r"^\[PÁGINA (?P<pdf_page>\d+)/(?P<total_pages>\d+)\]"
    r"(?: \[MARCADOR Página (?P<marker_page>\d+)\])?"
    r"(?: \[SECCION (?P<section>[^\]]+)\])?\s*$",
    re.MULTILINE,
)

TOC_LINE_RE = re.compile(
    r"^\s*(?P<num>\d+(?:\.\d+)*)\.\s+"
    r"(?P<title>.+?)\s+-\s+"
    r"(?P<date>\d{2}/\d{2}/\d{4})\s+"
    r"\(Folio\s+(?P<folio>\d+)\)\s+"
    r"(?P<marker_page>\d+)\s*$"
)

CUADERNO_LINE_RE = re.compile(r"^\s*(?P<idx>\d+)\.\s+(?P<name>[^\d].+?)(?:\s+\d+)?\s*$")
FILENAME_RE = re.compile(r"^ebook_(?P<rol>[^_]+)_(?P<tribunal>[^_]+)_(?P<ymd>\d{8})_(?P<hms>\d{6})\.txt$")

RUT_RE = re.compile(r"\b\d{1,2}(?:\.?\d{3}){2}-[\dkK]\b|\b\d{7,8}-[\dkK]\b")
CUSTODIA_RE = re.compile(
    r"(?P<label>\bcustod[ií](?:a(?:do)?|ese)\b(?:[ \t]+(?:el|t[ií]tulo|fundante|"
    r"bajo|n[uú]mero|n(?:ro)?[.°ºo]*))*[ \t:]*)(?P<numero>\d{2,}(?:[-/]\d{2,4})?)", re.I,
)
# El OCR puede separar serie y año con un guion discrecional o producir años de cinco dígitos.
OFICIO_INTERNO_RE = re.compile(
    r"(?P<label>\b(?:of(?:icio)?\.?\s*(?:n[ºo°.]*\s*)?|n[ºo°.]*\s*))"
    r"(?P<numero>\d{1,7}\s*[-\u00ad‐‑–—/]\s*\d{4,5})(?=\s*/\s*(?:sitci|interno)\b)", re.I,
)
ROL_RE = re.compile(r"\b(?:[CEVAFMRceva]|Rol\s*N?[°ºo.]*\s*:?\s*[CEVA]?)-?\d{1,6}-\d{4}\b")
EXHORTO_ROL_RE = re.compile(r"\b(Exhorto\s*(?:N[°ºo.]*)?\s*:?\s*)(?:[A-Z]-)?\d{1,6}-\d{2,4}\b", re.IGNORECASE)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@\s*[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?56\s*)?(?:\(?\d{1,2}\)?\s*)?(?:9\s*\d{4}\s*\d{4}|2\s*\d{4}\s*\d{4})\b")
URL_PJUD_RE = re.compile(r"https?://\S*pjud\.cl\S*", re.IGNORECASE)

# Títulos que conviene excluir (tablas crudas de domicilios, certificados de poder repetitivos o nulos)
EXCLUDED_TITLE_SUBSTRINGS = (
    "[nulo]",
    "acredita poder",
    "ingreso demanda",
    "ingreso exhorto",
    "certificado domicilio",
    "informacion de domicilio",
)

# Entidades públicas / términos jurídicos que NO son PII
PUBLIC_ENTITIES = (
    "servicio electoral",
    "servel",
    "registro civil",
    "servicio de registro civil",
    "tesoreria general",
    "servicio de impuestos internos",
    "policia de investigaciones",
    "jefatura nacional de extranjeria",
    "policia internacional",
    "carabineros de chile",
    "conservador de bienes raices",
    "tesoreria",
    "banco central",
    "banco estado",
    "superintendencia",
    "ministerio publico",
    "poder judicial",
    "codigo de procedimiento civil",
    "codigo civil",
    "codigo organico de tribunales",
    "ley de",
    "diario oficial",
    "estado diario",
    "oficina judicial virtual",
    "archivo judicial",
)

STOP_SURNAMES = {
    "civil", "juzgado", "tribunal", "letras", "santiago", "chile", "banco",
    "estado", "corte", "orden", "pagare", "cobro", "pesos", "autos", "causa",
    "folio", "cuaderno", "principal", "apremio", "escrito", "resolucion",
    "decreto", "oficio", "exhorto", "demanda", "sentencia", "certifica",
    "notifica", "embargo", "remate", "retiro", "pago", "plazo", "dias",
    "fecha", "parte", "demandante", "demandado", "ejecutante", "ejecutado",
    "abogado", "juez", "secretario", "receptor", "martillero", "notario",
    "sociedad", "anonima", "limitada", "inversiones", "servicios", "comercial",
    "financiera", "credito", "administradora", "compania", "general", "nacional",
    "corporacion", "cooperativa", "automotriz", "inmobiliaria", "constructora",
    "unidad", "garantia", "poder", "judicial", "chile", "credito", "consumo",
}

PRIVATE_BRANDS_RE = re.compile(
    r"\b(?:Banco\s+(?:de\s+Chile|Santander(?:\s+Chile)?|Ita[uú](?:\s+Corpbanca)?|BICE|Security|Falabella|Ripley|Consorcio|Internacional|de\s+Cr[eé]dito\s+e\s+Inversiones|BCI|Estado(?:\s+de\s+Chile)?|Edwards|BBVA)|"
    r"Scotiabank(?:\s+Chile)?|Santander\s+Consumer(?:\s+Finance)?|Tanner(?:\s+Servicios\s+Financieros)?|"
    r"Forum(?:\s+Servicios\s+Financieros)?|Autofin|Marubeni(?:\s+Auto\s+Finance)?|"
    r"General\s+Motors\s+Financial(?:\s+Chile)?|GM\s+Financial|GMAC|Coopeuch|"
    r"Caja\s+(?:Los\s+Andes|La\s+Araucana|18\s+de\s+Septiembre|Los\s+H[eé]roes)|"
    r"CMR\s+Falabella|Promotora\s+CMR|CAR\s+S\.A\.|Cencosud\s+Scotiabank|Hites|La\s+Polar|Abcdin|Tricot)\b",
    re.IGNORECASE,
)

PLATE_CHILE_RE = re.compile(
    r"\b(?:[B-DF-HJ-NP-TV-Z]{4}[-.\s]?\d{2}|[A-Z]{2}[-.\s]?\d{4})(?:-[\dkK])?\b"
)

# Ciudades/comunas chilenas usadas en encabezados de resoluciones y tribunales
CHILE_CITIES_RE = (
    r"Santiago|San\s+Miguel|Valpara[ií]so|Viña\s+del\s+Mar|Concepci[oó]n|Temuco|"
    r"Antofagasta|La\s+Serena|Coquimbo|Rancagua|Talca|Chill[aá]n|Iquique|Arica|"
    r"Puerto\s+Montt|Valdivia|Osorno|Punta\s+Arenas|Copiap[oó]|Calama|Quillota|"
    r"San\s+Antonio|San\s+Fernando|Curic[oó]|Linares|Los\s+[AÁ]ngeles|Ovalle|"
    r"Los\s+Andes|San\s+Felipe|Melipilla|Puente\s+Alto|San\s+Bernardo|Talagante|"
    r"Peñaflor|Buin|Colina|Casablanca|Lebu|Angol|Villarrica|Castro|Coyhaique|"
    r"Quilpu[eé]|Villa\s+Alemana|Limache|Coronel|Talcahuano|Lota|Tom[eé]|Cauquenes|"
    r"Parral|San\s+Carlos|Constituci[oó]n|Rengo|Santa\s+Cruz|Pichilemu|Illapel|"
    r"Vicuña|Vallenar|Tocopilla|Mejillones|Puerto\s+Varas|Ancud|Quellón|Victoria|"
    r"Traigu[eé]n|Lautaro|Nueva\s+Imperial|Pitrufqu[eé]n|Puc[oó]n|Loncoche|La\s+Uni[oó]n|"
    r"R[ií]o\s+Bueno|San\s+Vicente|Peumo|Molina|San\s+Javier|Quirihue|Bulnes|Yumbel|"
    r"Nacimiento|Mulch[eé]n|Cañete|Arauco|Curanilahue|La\s+Ligua|Petorca|Putaendo|"
    r"Calera|La\s+Calera|Nogales|Puchuncav[ií]|Quintero|Algarrobo|Cartagena|"
    r"El\s+Quisco|Peñalol[eé]n|Providencia|Las\s+Condes|Ñuñoa|Maip[uú]|La\s+Florida|"
    r"Pudahuel|Quilicura|Recoleta|Independencia|Estaci[oó]n\s+Central|San\s+Joaqu[ií]n"
)


@dataclass(frozen=True)
class TocPiece:
    num: str
    cuaderno_idx: int
    cuaderno_name: str
    title: str
    fecha: date
    folio: str
    marker_page: int


@dataclass
class CauseMeta:
    rol: str
    tribunal_slug: str
    tribunal_text: str
    caratulado: str
    procedimiento: str
    materia: str
    litigantes: list[tuple[str, str]]
    source_path: Path


def strip_accents(s: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", s)
        if unicodedata.category(ch) != "Mn"
    )


def norm_space(s: str) -> str:
    return " ".join(s.split())


def norm_key(s: str) -> str:
    return " ".join(strip_accents(s).casefold().split())


def has_severe_ocr_damage(text: str) -> bool:
    """Detecta texto con caracteres acentuados rotos o espaciados por OCR defectuoso."""
    if re.search(r"\b(?:presentaci|resoluci|notificaci|ejecucu|obligaci|interposici|liquidaci)\s+n\b", text, re.I):
        return True
    if re.search(r"\b(?:otros|se|d|v)\s+[íóáéú]\b|\bveintis\s+is\b|acompa\s+ado|tr\s+mite|se\s+notific\s+por", text, re.I):
        return True
    if re.search(r"(?:^|\n)[íóáéúñ](?:\n|$)", text):
        return True
    # Líneas con una sola palabra repetida en cascada (mal layout tabular)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if len(lines) >= 12:
        short_lines = sum(1 for l in lines if len(l) <= 4)
        if short_lines / len(lines) > 0.35:
            return True
    return False


def parse_portada(text: str, rol: str, tribunal_slug: str, source_path: Path) -> CauseMeta:
    m_p1 = re.search(r"\[PÁGINA 1/\d+\].*?(?=\[PÁGINA 2/|\Z)", text, re.S)
    p1 = m_p1.group(0) if m_p1 else text[:4000]

    tribunal_text = ""
    for line in p1.splitlines()[1:6]:
        s = line.strip()
        if s and not s.startswith("ROL:") and ("Juzgado" in s or "Tribunal" in s or "Letras" in s):
            tribunal_text = s
            break

    def _after_label(label: str) -> str:
        m = re.search(rf"^{re.escape(label)}\s*\n([^\n]+)", p1, re.MULTILINE)
        return m.group(1).strip() if m else ""

    caratulado = _after_label("Caratulado:")
    procedimiento = _after_label("Procedimiento:")
    materia = _after_label("Materia:")

    litigantes: list[tuple[str, str]] = []
    m_lit = re.search(r"Sujeto\s+RUT\s+Persona\s+Nombre\s+o\s+Raz[oó]n\s+Social(.*)", p1, re.S | re.I)
    if m_lit:
        block = m_lit.group(1)
        entries = list(re.finditer(
            r"([A-Z]{1,4}\.?[A-Z]{0,4}\.?)\s+(\d{1,2}\.?\d{3}\.?\d{3}-[\dkK])\s+",
            block,
        ))
        for idx, em in enumerate(entries):
            raw_role = em.group(1).upper().strip(".")
            start = em.end()
            end = entries[idx + 1].start() if idx + 1 < len(entries) else len(block)
            raw_name = norm_space(block[start:end])
            raw_name = re.sub(r"^(?:NATURAL|JUR[IÍ]DICA)\s+", "", raw_name, flags=re.I).strip()
            raw_name = re.sub(r"\s+(?:AP|AB|DTE|DDO|TERC|REP|EJEC)\.?$", "", raw_name).strip()
            # A veces el rol siguiente queda pegado sin espacio al último apellido
            raw_name = re.sub(r"(?:AP\.DTE|AB\.DTE|AP\.DDO|AB\.DDO|DTE|DDO|TERC)\.?$", "", raw_name).strip()
            if len(raw_name) < 3:
                continue
            if "DDO" in raw_role or "EJE" in raw_role:
                role_tag = "[DEMANDADO]"
            elif "AP" in raw_role or "AB" in raw_role:
                role_tag = "[ABOGADO]"
            elif "DTE" in raw_role:
                role_tag = "[DEMANDANTE]"
            elif "REP" in raw_role:
                role_tag = "[REPRESENTANTE]"
            else:
                role_tag = "[TERCERO]"
            litigantes.append((role_tag, raw_name))

    info_path = source_path.parent / f"infopjud_{source_path.stem}.json"
    if info_path.is_file():
        try:
            info = json.loads(info_path.read_text(encoding="utf-8"))
            ig = info.get("info_general") or {}
            if not tribunal_text and ig.get("Tribunal"):
                tribunal_text = str(ig["Tribunal"]).strip()
            dte = str(ig.get("Demandante (Info Gral)") or "").strip()
            if len(dte) >= 3:
                litigantes.append(("[DEMANDANTE]", dte))
        except Exception:
            pass

    return CauseMeta(
        rol=rol,
        tribunal_slug=tribunal_slug,
        tribunal_text=tribunal_text,
        caratulado=caratulado,
        procedimiento=procedimiento,
        materia=materia,
        litigantes=litigantes,
        source_path=source_path,
    )


def parse_toc_and_pages(text: str) -> tuple[list[TocPiece], dict[int, list[str]]]:
    m_toc = re.search(r"\[SECCION INDICE\](.*?)(?=\[PÁGINA \d+/\d+\] \[MARCADOR)", text, re.S)
    pieces: list[TocPiece] = []
    if m_toc:
        raw_lines = [l.strip() for l in m_toc.group(1).splitlines() if l.strip()]
        joined: list[str] = []
        for l in raw_lines:
            if l.startswith("[PÁGINA") or l == "Tabla de contenidos":
                continue
            if re.match(r"^\d+(?:\.\d+)*\.", l):
                joined.append(l)
            elif joined:
                joined[-1] = joined[-1] + " " + l

        cuadernos: dict[int, str] = {1: "Principal"}
        for l in joined:
            mm = TOC_LINE_RE.match(l)
            if mm:
                num = mm.group("num")
                c_idx = int(num.split(".")[0])
                try:
                    f = datetime.strptime(mm.group("date"), "%d/%m/%Y").date()
                except ValueError:
                    continue
                pieces.append(
                    TocPiece(
                        num=num,
                        cuaderno_idx=c_idx,
                        cuaderno_name=cuadernos.get(c_idx, f"Cuaderno {c_idx}"),
                        title=norm_space(mm.group("title")),
                        fecha=f,
                        folio=mm.group("folio"),
                        marker_page=int(mm.group("marker_page")),
                    )
                )
            else:
                cm = CUADERNO_LINE_RE.match(l)
                if cm and "." not in cm.group("idx"):
                    c_idx = int(cm.group("idx"))
                    c_name = norm_space(cm.group("name"))
                    if len(c_name) <= 60:
                        cuadernos[c_idx] = c_name

    matches = list(PAGE_HEADER_RE.finditer(text))
    marker_pages: dict[int, list[str]] = defaultdict(list)
    for i, m in enumerate(matches):
        mp = m.group("marker_page")
        if not mp:
            continue
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end]
        body = re.sub(r"^\s*P[aá]gina\s+\d+\s*\n", "", body, flags=re.I)
        body = re.sub(r"^\s*\[FOJA\]\s*Foja:\s*\d+\s*(?:\n.*?\.-)?\s*\n?", "", body, flags=re.I | re.M)
        body = re.sub(r"^\s*\[FOJA\]\s*FOJA:\s*\d+\s*\.-.*?\.-?\s*\n?", "", body, flags=re.I | re.M)
        marker_pages[int(mp)].append(body.strip())

    return pieces, marker_pages


def extract_piece_text(piece: TocPiece, all_starts: list[int], marker_pages: dict[int, list[str]], max_pages: int = 3) -> str:
    start = piece.marker_page
    next_starts = [s for s in all_starts if s > start]
    end = next_starts[0] if next_starts else start + max_pages
    end = min(end, start + max_pages)
    chunks: list[str] = []
    for p in range(start, end):
        if p in marker_pages:
            chunks.extend(marker_pages[p])
    return "\n\n".join(c for c in chunks if c).strip()


def _build_accent_insensitive_regex(phrase: str) -> re.Pattern[str]:
    accent_map = {
        "a": "[aáàäâ]",
        "e": "[eéèëê]",
        "i": "[iíìïî]",
        "o": "[oóòöô]",
        "u": "[uúùüû]",
        "n": "[nñ]",
    }
    tokens = [t for t in re.split(r"\s+", strip_accents(phrase).lower().strip()) if t]
    parts = []
    for tok in tokens:
        buf = []
        for ch in tok:
            buf.append(accent_map.get(ch, re.escape(ch)))
        parts.append("".join(buf))
    pattern = r"(?<!\w)" + r"[\s,.-]+".join(parts) + r"(?!\w)"
    return re.compile(pattern, re.IGNORECASE)


def _is_public_entity(name: str) -> bool:
    nk = norm_key(name)
    return any(pub in nk for pub in PUBLIC_ENTITIES)


def anonymize_text(raw: str, meta: CauseMeta) -> tuple[str, list[str]]:
    """Anonimiza nombres de personas, empresas, RUT, ROL, tribunal, domicilios y firmas PJUD."""
    text = CUSTODIA_RE.sub(r"\g<label>[NUM_CUSTODIA]", raw)
    text = OFICIO_INTERNO_RE.sub(r"\g<label>[NUM_OFICIO]", text)
    text = re.sub(r"https?://(?:[\w.-]+\.)?(?:zoom\.us|meet\.google\.com)/\S+",
                  "[ENLACE_PRIVADO]", text, flags=re.I)

    # Quitar etiquetas internas de extractor ([POR TANTO], [RUEGO A US.], [FOJA]) y números de foja sueltos al inicio
    text = re.sub(r"\[(?:POR TANTO|RUEGO A US\.|VISTOS|EN LO PRINCIPAL|OTROS[IÍ])\]\s*", "", text, flags=re.I)
    text = re.sub(r"(?m)^[ \t]*(?:uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|diecis[eé]is|diecisiete|dieciocho|diecinueve|veinte|veinti\w+|treinta(?:\s+y\s+\w+)?|cuarenta(?:\s+y\s+\w+)?|cincuenta(?:\s+y\s+\w+)?|sesenta(?:\s+y\s+\w+)?|setenta(?:\s+y\s+\w+)?|ochenta(?:\s+y\s+\w+)?|noventa(?:\s+y\s+\w+)?|cien(?:to\s+\w+)?)\s*\.?-?\s*\n(?=NOMENCLATURA)", "", text, flags=re.I)

    # Normalizar encabezados rotos por salto de línea antes de los dos puntos (ej. "JUZGADO\n: 11° ...")
    text = re.sub(
        r"(?im)^(NOMENCLATURA|JUZGADO|TRIBUNAL|CAUSA\s+ROL|ROL|CARATULADO|CUADERNO|DEMANDANTE|DEMANDADO|EJECUTANTE|EJECUTADO|PROCEDIMIENTO|MATERIA)\s*\n+\s*:",
        r"\1 :",
        text,
    )

    # 1. Quitar pie de firma electrónica PJUD y bloques de firma
    text = re.sub(
        r"Este documento tiene firma electr[oó]nica.*?(?:C[oó]digo\s*:\s*[A-Za-z0-9-]+|$)",
        "",
        text,
        flags=re.S | re.I,
    )
    text = URL_PJUD_RE.sub("", text)
    text = re.sub(r"\bC[oó]digo(?:\s+de\s+verificaci[oó]n)?\s*:\s*[A-Za-z0-9-]{6,}\b", "", text, flags=re.I)

    # Bloques de firma PJUD: Nombre \n Juez/Secretario/Ministro de Fe \n PJUD \n Fecha \n Hora UTC
    text = re.sub(
        r"(?:^|\n)[ \t]*[A-ZÁÉÍÓÚÑ][^\n]{3,65}\n"
        r"(?:[ \t]*[A-ZÁÉÍÓÚÑ][^\n]{2,40}\n)?"
        r"[ \t]*(?:Juez(?:a)?|Secretari[oa]|Ministr[oa]\s+de\s+Fe|Receptor(?:a)?(?:\s+Judicial)?)(?:[^\n]{0,40})?\n"
        r"[ \t]*PJUD\b[^\n]*(?:\n[^\n]*){0,3}",
        "\n[FIRMA_TRIBUNAL]\n",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"(?:^|\n)[ \t]*[A-ZÁÉÍÓÚÑ][a-záéíóúñA-ZÁÉÍÓÚÑ.\s]{4,60}\n"
        r"(?:[ \t]*[A-ZÁÉÍÓÚÑ][a-záéíóúñA-ZÁÉÍÓÚÑ.\s]{2,35}\n)?"
        r"[ \t]*(?:JUEZ(?:A)?(?:\s+(?:TITULAR|SUPLENTE|SUBROGANTE))?|SECRETARI[OA](?:\s+(?:TITULAR|SUPLENTE|SUBROGANTE))?|MINISTR[OA]\s+DE\s+FE|RECEPTOR(?:A)?\s+JUDICIAL)[ \t]*(?:\n|$)",
        "\n[FIRMA_TRIBUNAL]\n",
        text,
    )
    # Iniciales de funcionario
    text = re.sub(
        r"(se\s+notific[oó]\s+por\s+el\s+estado\s+diario,?\s+la\s+resoluci[oó]n\s+precedente\.?)\s*(?://\s*)?[a-zA-Z]{2,5}\.?-?\b",
        r"\1",
        text,
        flags=re.I,
    )
    text = re.sub(r"(?m)^[ \t]*(?:\([A-Za-z]{2,6}\)|[A-Z][a-z]{1,4}\.-|/{2}\s*[a-zA-Z]{2,5})\s*$", "", text)
    text = re.sub(r"(?m)^[ \t]*\[FOJA\]\s*Foja:.*$", "", text, flags=re.I)

    # 2. Encabezados estructurados PJUD y escritos (incluye caratulados multilínea hasta la fecha/cuerpo)
    text = re.sub(r"(?im)^([ \t]*JUZGADO\s*:\s*).*$", r"\1[TRIBUNAL]", text)
    text = re.sub(r"(?im)^([ \t]*TRIBUNAL\s*:\s*).*$", r"\1[TRIBUNAL]", text)
    text = re.sub(r"(?im)^([ \t]*(?:CAUSA\s+)?ROL\s*(?:N[°ºo.]*)?\s*:\s*).*$", r"\1[ROL]", text)
    text = re.sub(
        r"(?im)^([ \t]*CARATULADO\s*:\s*)[^\n]+(?:\n[ \t]*(?!(?:NOMENCLATURA|JUZGADO|CAUSA|CUADERNO|\[CIUDAD\]|En\s+|Proveyendo|A\s+la|A\s+lo|Vistos|CERTIFICO|Santiago|San\s+|Valpara))[^\n]{1,65}/[^\n]{1,65})?",
        r"\1[CARATULADO]",
        text,
    )
    text = re.sub(r"(?im)^([ \t]*OP(?:ERACI[OÓ]N)?\s*[:N°ºo.]*\s*)\d[\d.-]{3,}.*$", r"\1[OPERACION]", text)
    for hdr, repl in (
        (r"DEMANDANTE|EJECUTANTE|SOLICITANTE|ACTOR", "[DEMANDANTE]"),
        (r"DEMANDAD[OA]|EJECUTAD[OA]|REQUERID[OA]", "[DEMANDADO]"),
        (r"REPRESENTANTE(?:\s+LEGAL)?", "[REPRESENTANTE]"),
        (r"ABOGADO(?:\s+PATROCINANTE)?(?:\s+Y\s+APODERADO)?|PATROCINANTE|APODERADO|Y\s+APODERADO", "[ABOGADO]"),
    ):
        text = re.sub(rf"(?im)^([ \t]*(?:{hdr})\s*:\s*).*$", rf"\1{repl}", text)

    # 3. Reemplazo determinista de litigantes y caratulado de esta causa
    entity_pairs: list[tuple[str, str]] = []
    seen_norm: set[str] = set()
    for role_tag, name in meta.litigantes:
        if _is_public_entity(name):
            continue
        nk = norm_key(name)
        if len(nk) >= 4 and nk not in seen_norm:
            seen_norm.add(nk)
            entity_pairs.append((name, role_tag))
        words = [w for w in re.split(r"[\s,]+", name) if len(w) >= 2]
        if 3 <= len(words) <= 5 and not any(w.upper() in ("S.A", "S.A.", "SPA", "LTDA", "LTDA.", "LIMITADA") for w in words):
            reordered = " ".join(words[2:] + words[:2])
            for variant in (reordered, " ".join(words[:2]), " ".join(words[-2:])):
                vnk = norm_key(variant)
                vwords = [w for w in vnk.split() if len(w) >= 3 and w not in STOP_SURNAMES]
                if len(vwords) >= 2 and vnk not in seen_norm:
                    seen_norm.add(vnk)
                    entity_pairs.append((variant, role_tag))

    if meta.caratulado and "/" in meta.caratulado:
        left, right = [p.strip() for p in meta.caratulado.split("/", 1)]
        for part, rtag in ((left, "[DEMANDANTE]"), (right, "[DEMANDADO]")):
            pnk = norm_key(part)
            if len(pnk) >= 4 and pnk not in STOP_SURNAMES and not _is_public_entity(part) and pnk not in seen_norm:
                seen_norm.add(pnk)
                entity_pairs.append((part, rtag))

    entity_pairs.sort(key=lambda x: len(x[0]), reverse=True)
    for name, role_tag in entity_pairs:
        try:
            text = _build_accent_insensitive_regex(name).sub(role_tag, text)
        except re.error:
            continue

    # 4. Nombres de tribunales, S.J.L. con ciudad/número y ROLs
    if meta.tribunal_text:
        text = _build_accent_insensitive_regex(meta.tribunal_text).sub("[TRIBUNAL]", text)
    if meta.rol:
        base_rol = re.sub(r"^[A-Z]-", "", meta.rol)
        text = re.sub(rf"\b(?:[CEVA]-)?{re.escape(base_rol)}\b", "[ROL]", text, flags=re.I)

    # Marcas de bancos/financieras privadas chilenas (incluso sin sufijo S.A.)
    text = PRIVATE_BRANDS_RE.sub("[ENTIDAD]", text)

    # Encabezados abreviados con número y comuna.
    text = re.sub(
        rf"\bS\.?\s*J\.?\s*L\.?\s*(?:en\s+lo\s+)?Civil(?:\s+de\s+(?:{CHILE_CITIES_RE}))?(?:\s*\(\d+\s*[°ºo]?\))?",
        "S.J.L. [TRIBUNAL]",
        text,
        flags=re.I,
    )
    text = re.sub(r"(\[TRIBUNAL\])\s*\(\d+\s*[°ºo]?\)", r"\1", text)
    text = re.sub(
        rf"\b(?:\d{{1,2}}\s*[°ºo]?\s*)?(?:Juzgado(?:\s+de\s+Letras)?(?:\s+y\s+Garant[ií]a)?(?:\s+en\s+lo)?(?:\s+Civil)?|J\.?L\.?C\.?|Iltma\.?\s+Corte\s+de\s+Apelaciones|Corte\s+de\s+Apelaciones)\s+de\s+(?:{CHILE_CITIES_RE}|[A-ZÁÉÍÓÚÑ][a-záéíóúñA-ZÁÉÍÓÚÑ]+(?:\s+(?:de|del|la|las|los|San|Santa|Puerto|Los|Las)\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñA-ZÁÉÍÓÚÑ]+)?)",
        "[TRIBUNAL]",
        text,
        flags=re.I,
    )
    # Números de juzgado que permanecen junto al nombre genérico.
    text = re.sub(
        r"\b\d{1,2}\s*[°ºo]\s*(?:Juzgado(?:\s+(?:Civil|de\s+Letras(?:\s+y\s+Garant[ií]a)?))?|J\.?L\.?C\.?)\b",
        "[TRIBUNAL]",
        text,
        flags=re.I,
    )
    text = re.sub(
        rf"\bJuez\s+de\s+(?:turno\s+(?:en\s+lo\s+|de\s+)?)?(?:Civil|Letras)\s+de\s+(?:{CHILE_CITIES_RE}|[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)",
        "Juez competente de [TRIBUNAL]",
        text,
        flags=re.I,
    )
    text = re.sub(
        rf"\b(Conservador\s+de\s+Bienes\s+Ra[ií]ces\s+de\s+)(?:{CHILE_CITIES_RE}|[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)?)",
        r"\1[CIUDAD]",
        text,
        flags=re.I,
    )
    text = re.sub(
        rf"\b(comuna\s+de\s+|ciudad\s+de\s+)(?:{CHILE_CITIES_RE}|[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+(?:de|del|la|las|los)\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+|\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)?)",
        r"\1[COMUNA]",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"\bRegi[oó]n\s+(?:Metropolitana(?:\s+de\s+Santiago)?|de\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+(?:y|de|del|la|las|los)\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){0,3})\b",
        "[REGION]",
        text,
        flags=re.I,
    )
    # Encabezado ciudad + fecha en resoluciones (permite mayúsculas completas)
    text = re.sub(
        rf"(?im)^([ \t]*)(?:En\s+)?(?:{CHILE_CITIES_RE})\s*,\s*(a\s+)?(?=\d{{1,2}}\s+de\b|(?:uno|primero|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|diecis[eé]is|diecisiete|dieciocho|diecinueve|veinte|veinti[uú]n|veintid[oó]s|veintitr[eé]s|veinticuatro|veinticinco|veintis[eé]is|veintisiete|veintiocho|veintinueve|treinta)\s+de\b)",
        r"\1[CIUDAD], \2",
        text,
    )
    # Iniciales de funcionario al final de la línea de fecha ("veintiséis./lvv")
    text = re.sub(r"(?m)(dos mil veinti\w+\.?)\s*/+[a-zA-Z]{2,5}\b", r"\1", text, flags=re.I)

    text = ROL_RE.sub("[ROL]", text)
    text = EXHORTO_ROL_RE.sub(r"\1[ROL]", text)
    text = re.sub(r"\b(Rol\s*(?:N[°ºo.]*)?\s*:?\s*)(?:[A-Z]-)?\d[\d.]*-\d{2,4}\b", r"\1[ROL]", text, flags=re.I)
    text = re.sub(r"\b(caratulad[oa]s?\s*[«\"“])[^»\"”]{3,120}([»\"”])", r"\1[CARATULADO]\2", text, flags=re.I)
    text = re.sub(r"\b(OFICIO\s*N[°ºo.]*\s*)\d+(?:-\d{2,4})?\b", r"\1[NUM_OFICIO]", text, flags=re.I)

    # 5. Personas en prosa (permite saltos de línea entre "don(a)" y el nombre, y comparecencias de abogados)
    name_token = r"[A-ZÁÉÍÓÚÑ][a-záéíóúñA-ZÁÉÍÓÚÑ]{1,22}"
    full_name_pat = rf"{name_token}(?:[\s]+(?:de|del|la|las|los|y|San|Santa)[\s]+{name_token}|[\s]+{name_token}){{1,4}}"

    # Comparecencia de abogado al inicio de escritos: "<Nombre Apellido>, abogado / por la parte demandante"
    text = re.sub(
        rf"(?m)^([ \t]*(?:S\.?J\.?L\.?\s*(?:\[TRIBUNAL\]\s*)?)?)(?!\[)({full_name_pat})(\s*,\s*(?:abogad[oa]|por\s+la\s+parte\s+(?:demandante|demandada|ejecutante|ejecutada)|en\s+representaci[oó]n|mandatari[oa]\s+judicial))",
        r"\1[ABOGADO]\3",
        text,
        flags=re.I,
    )
    # También tras [TRIBUNAL] en la misma línea
    text = re.sub(
        rf"(\[TRIBUNAL\]\s+)(?!\[)({full_name_pat})(\s*,\s*(?:abogad[oa]|por\s+la\s+parte))",
        r"\1[ABOGADO]\3",
        text,
        flags=re.I,
    )

    text = re.sub(
        rf"\b(don\(ña\)|don\(a\)|don/ña|doña|don|Sr\.|Sra\.|señor(?:a)?)\s+(?!\[)({full_name_pat})",
        lambda m: m.group(0) if _is_public_entity(m.group(2)) else f"{m.group(1)} [PERSONA]",
        text,
    )
    text = re.sub(
        rf"\b(Receptor(?:a)?\s+Judicial(?:\s+(?:don|doña|Sr\.|Sra\.))?\s+)(?!\[)({full_name_pat})",
        r"\1[RECEPTOR]",
        text,
        flags=re.I,
    )
    text = re.sub(
        rf"\b(Martiller[oa]\s+P[uú]blic[oa](?:\s+(?:Judicial|don|doña|Sr\.|Sra\.))?\s+)(?!\[)({full_name_pat})",
        r"\1[MARTILLERO]",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"\b(Registro\s+(?:Nacional\s+de\s+Martilleros\s+)?N[°ºo.]*\s*|RNM\s*N?[°ºo.]*\s*)\d[\d.-]*\b",
        r"\1[REGISTRO_MARTILLERO]",
        text,
        flags=re.I,
    )
    text = re.sub(
        rf"\b(Notar[ií][oa]\s+P[uú]blic[oa](?:\s+(?:de\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\s+)?(?:don|doña)?)?\s+)(?!\[)({full_name_pat})",
        r"\1[NOTARIO]",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"\bNotar[ií]a\s+(?:de\s+)?(?:don|doña)?\s*(?!\[)[A-ZÁÉÍÓÚÑ][^\n.;,]{3,60}",
        "[NOTARIA]",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"\b(Pronunciada\s+por|Dictada\s+por)\s+(?!\[)([^\n.;]{4,70})",
        r"\1 [FUNCIONARIO_TRIBUNAL]",
        text,
        flags=re.I,
    )
    # Razones sociales remanentes
    text = re.sub(
        r"\b(?!(?:Servicio|Registro|Tesorer[ií]a|Poder|Corte|Juzgado|Banco\s+Central|Estado)\b)"
        r"(?:[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ0-9&.-]*\s+){1,5}(?:S\.A\.|S\.A|SpA|S\.P\.A\.|Ltda\.|Limitada|E\.I\.R\.L\.)\b",
        "[ENTIDAD]",
        text,
    )

    # 6. RUT, correos, teléfonos, domicilios, patentes, pagarés/cuentas/CBR
    text = RUT_RE.sub("[RUT]", text)
    text = EMAIL_RE.sub("[CORREO]", text)
    text = PHONE_RE.sub("[TELEFONO]", text)
    text = re.sub(
        r"\b((?:con\s+)?domicili[oa]d?[oa]?s?(?:\s+para\s+(?:estos\s+)?efectos(?:\s+procesales)?|\s+ubicado|\s+comercial|\s+particular)?\s+en\s+|ubicad[oa]\s+en\s+)([^\n.;]{5,120})",
        r"\1[DOMICILIO]",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"\b(?:Calle|Avenida|Avda\.?|Av\.|Pasaje|Psje\.?)\s+[A-ZÁÉÍÓÚÑ][^\n.;]{3,75}\d+[^\n.;]{0,35}",
        "[DOMICILIO]",
        text,
    )
    text = re.sub(
        r"\b((?:patente|P\.?P\.?U\.?|placa\s+[uú]nica|inscripci[oó]n)\s*(?:N[°ºo.]*)?\s*:?\s*)[A-Z]{2,4}[-.\s]?\d{2,4}(?:-[\dkK])?\b",
        r"\1[PATENTE]",
        text,
        flags=re.I,
    )
    if re.search(r"veh[ií]culo|autom[oó]vil|camioneta|prenda|patente|placa|embargo|retiro|martillero", text, re.I):
        text = PLATE_CHILE_RE.sub("[PATENTE]", text)
    text = re.sub(
        r"\b(pagar[eé]\s*(?:N[°ºo.]*)?\s*:?\s*|cuenta\s+corriente\s*(?:N[°ºo.]*)?\s*:?\s*|cheque\s*(?:serie\s+[A-Z0-9]+\s*)?(?:N[°ºo.]*)?\s*:?\s*|repertorio\s*(?:N[°ºo.]*)?\s*:?\s*|(?:consignaci[oó]n|dep[oó]sito|cup[oó]n|boleta|comprobante)\s*(?:N[°ºo.]*)?\s*:?\s*)[\dA-Za-z/-]{4,}\b",
        r"\1[NUM_DOC]",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"\bfojas\s+\d+\s*(?:vuelta\s*)?,?\s*N[°ºo.]*\s*\d+(?:\s+del\s+a[ñn]o\s+\d{4})?",
        "[INSCRIPCION_CBR]",
        text,
        flags=re.I,
    )

    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    # 7. Auto-auditoría estricta de PII residual
    warnings: list[str] = []
    # Los números de motor y chasis pueden estar partidos por OCR. Apartar la pieza
    # evita interpretar un segmento del identificador como un número de teléfono.
    if re.search(r"\b(?:motor|chasis|vin)\s*(?:n[°ºo.]*)?\s*[:#-]?\s*(?=[A-Z0-9-]{3,}\b)(?=[A-Z0-9-]*\d)", raw, re.I):
        warnings.append("identificador_vehiculo")
    if RUT_RE.search(text):
        warnings.append("rut_residual")
    if EMAIL_RE.search(text):
        warnings.append("correo_residual")
    if PHONE_RE.search(text):
        warnings.append("telefono_residual")
    if ROL_RE.search(text):
        warnings.append("rol_residual")
    if re.search(r"\b\d{1,2}\s*[°ºo]\s*Juzgado|\bJuzgado\s+(?:Civil|de\s+Letras)\s+de\s+[A-ZÁÉÍÓÚÑ]", text, re.I):
        warnings.append("tribunal_residual")
    if re.search(r"verificadoc\.pjud\.cl|firma electr[oó]nica", text, re.I):
        warnings.append("firma_pjud_residual")
    if re.search(r"INFORMACI[OÓ]N\s+DE\s+DOMICILIO", text, re.I):
        warnings.append("tabla_domicilio_tgr")

    # Revisar tokens de litigantes >= 5 letras
    nk_text = norm_key(text)
    for _, name in meta.litigantes:
        if _is_public_entity(name):
            continue
        for tok in norm_key(name).split():
            if len(tok) >= 5 and tok.isalpha() and tok not in STOP_SURNAMES:
                if re.search(rf"(?<!\w){re.escape(tok)}(?!\w)", nk_text):
                    warnings.append(f"token_litigante_residual:{tok}")
                    break

    return text, warnings


def classify_bucket(piece: TocPiece, clean_text: str) -> str:
    t = norm_key(piece.title)
    if any(ex in t for ex in EXCLUDED_TITLE_SUBSTRINGS):
        return "excluir"

    # Extraer el cuerpo sustantivo sin encabezados ni pie de estado diario
    core = re.sub(
        r"(?im)^(?:NOMENCLATURA|JUZGADO|CAUSA ROL|CARATULADO|\[CIUDAD\]|\[FIRMA_TRIBUNAL\]|En \[CIUDAD\]|Firma digitalmente).*$",
        "",
        clean_text,
    )
    core = re.sub(r"se notific[oó] por el estado diario.*$", "", core, flags=re.I | re.S).strip()

    if t.startswith("resolucion:"):
        ncore = norm_key(core)
        # Resoluciones escuetas que remiten a un escrito/folio ausente -> abstención
        if len(core) <= 280 and any(
            kw in ncore
            for kw in (
                "traslado", "como se pide", "tengase presente",
                "estese a lo resuelto", "tengase por acompanado",
                "no ha lugar por ahora", "autos", "a lo principal: como se pide",
            )
        ) and not any(
            kw in ncore
            for kw in ("oficiese", "exhortese", "despachese", "mandamiento", "bajo apercibimiento", "fuerza publica")
        ):
            return "resolucion_escueta_abstencion"

        if any(
            kw in t
            for kw in (
                "no ha lugar", "apercibimiento", "pospone", "negativo",
                "archivo", "dese cuenta", "previo", "abandono", "rechaza",
            )
        ) or any(
            kw in ncore
            for kw in ("no ha lugar", "previo a resolver", "bajo apercibimiento", "traslado")
        ):
            return "resolucion_adversa_condicional"

        if any(
            kw in t
            for kw in ("sentencia", "prueba", "excepcion", "incidente", "liquidacion", "recurso", "reposicion", "apelacion")
        ):
            return "sentencia_incidente_fondo"
        return "resolucion_concesiva"

    if t.startswith("escrito:"):
        if any(
            kw in t
            for kw in ("excepcion", "incidente", "abandono", "terceria", "liquidacion", "recurso", "reposicion", "apelacion", "avenimiento", "desistimiento", "remate")
        ):
            return "sentencia_incidente_fondo"
        return "escrito_solo"

    if t.startswith(("(cer)", "(req)", "(not)", "oficio:")) or "[mandamiento]" in t:
        return "certificacion_receptor_oficio"

    return "otro"


def assign_partition(d: date, corte_train: date, corte_valid: date) -> str | None:
    if d < date(2022, 1, 1):
        return None
    if d <= corte_train:
        return "train"
    if d <= corte_valid:
        return "valid"
    return "test"


def trim_fragment(text: str, max_chars: int = 2000) -> str:
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    last_nl = cut.rfind("\n")
    if last_nl > max_chars * 0.65:
        cut = cut[:last_nl]
    return cut.strip() + "\n[...]"


def collect_latest_ebooks(origen: Path) -> list[tuple[tuple[str, str], Path]]:
    latest: dict[tuple[str, str], tuple[tuple[str, str], Path]] = {}
    for p in origen.glob("2026*/**/raw/ebook_*.txt"):
        m = FILENAME_RE.match(p.name)
        if not m:
            continue
        key = (m.group("rol"), m.group("tribunal"))
        ts = (m.group("ymd"), m.group("hms"))
        if key not in latest or ts > latest[key][0]:
            latest[key] = (ts, p)
    return [(k, v[1]) for k, v in sorted(latest.items())]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origen", type=Path, required=True)
    parser.add_argument("--salida", type=Path, required=True)
    parser.add_argument("--mapa-privado", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--corte-train", default="2026-05-31")
    parser.add_argument("--corte-valid", default="2026-09-15")
    parser.add_argument("--n-train", type=int, default=340)
    parser.add_argument("--n-valid", type=int, default=72)
    parser.add_argument("--n-test", type=int, default=116)
    parser.add_argument("--max-causas-scan", type=int, default=3500)
    parser.add_argument("--excluir-grupos", type=Path, nargs="+", default=[], help="Manifiestos JSONL cuyos grupos se excluyen")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    corte_train = date.fromisoformat(args.corte_train)
    corte_valid = date.fromisoformat(args.corte_valid)

    ebooks = collect_latest_ebooks(args.origen)
    rng.shuffle(ebooks)
    print(f"Causas únicas disponibles: {len(ebooks)}. Escaneando hasta {args.max_causas_scan}...")

    bucket_weights = {
        "resolucion_concesiva": 0.21,
        "resolucion_adversa_condicional": 0.17,
        "escrito_solo": 0.17,
        "par_contrafactico": 0.20,
        "certificacion_receptor_oficio": 0.10,
        "sentencia_incidente_fondo": 0.07,
        "resolucion_escueta_abstencion": 0.08,
    }
    targets = {"train": args.n_train, "valid": args.n_valid, "test": args.n_test}
    quotas: dict[str, dict[str, int]] = {}
    for part, total in targets.items():
        q = {b: max(2, int(round(total * w))) if total else 0 for b, w in bucket_weights.items()}
        if q["par_contrafactico"] % 2 == 1:
            q["par_contrafactico"] += 1
        quotas[part] = q

    selected: dict[str, dict[str, list[dict]]] = {
        p: {b: [] for b in bucket_weights} for p in targets
    }
    seen_frag_hashes: set[str] = set()
    seen_skeletons: Counter[str] = Counter()
    used_causes: set[str] = set()
    excluded_grupos: set[str] = set()
    for manifiesto in args.excluir_grupos:
        for line in manifiesto.read_text(encoding="utf-8").splitlines():
            if line.strip():
                excluded_grupos.add(json.loads(line)["grupo"])
    private_map: list[dict] = []
    pii_rejected = 0
    ocr_rejected = 0
    scanned = 0

    def needs_more(part: str, bucket: str) -> bool:
        return len(selected[part][bucket]) < quotas[part][bucket]

    def all_done() -> bool:
        return all(
            len(selected[p][b]) >= quotas[p][b]
            for p in targets
            for b in bucket_weights
        )

    for (rol, trib), txt_path in ebooks:
        if scanned >= args.max_causas_scan or all_done():
            break
        scanned += 1
        cause_raw_key = f"{rol}|{trib}"
        if cause_raw_key in used_causes:
            continue

        try:
            raw_text = txt_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if len(raw_text) < 2500:
            continue

        meta = parse_portada(raw_text, rol, trib, txt_path)
        pieces, marker_pages = parse_toc_and_pages(raw_text)
        if len(pieces) < 3 or not marker_pages:
            continue

        all_starts = sorted({pc.marker_page for pc in pieces})
        by_num = {pc.num: pc for pc in pieces}

        pieces_by_part: dict[str, list[TocPiece]] = defaultdict(list)
        for pc in pieces:
            part = assign_partition(pc.fecha, corte_train, corte_valid)
            if part:
                pieces_by_part[part].append(pc)

        part_order = sorted(
            [p for p in pieces_by_part if any(needs_more(p, b) for b in bucket_weights)],
            key=lambda p: sum(len(selected[p][b]) for b in bucket_weights) / max(1, targets[p]),
        )
        if not part_order:
            continue
        chosen_part = part_order[0]
        part_pieces = pieces_by_part[chosen_part]
        rng.shuffle(part_pieces)

        cause_id_hash = hashlib.sha256(f"estrado-cl|{cause_raw_key}".encode()).hexdigest()[:10]
        grupo = f"causa-{cause_id_hash}"
        if grupo in excluded_grupos:
            continue
        added_from_cause = 0

        # 1. Intentar par contrafáctico (escrito + resolución posterior en la misma partición)
        if needs_more(chosen_part, "par_contrafactico"):
            for pc in part_pieces:
                if not norm_key(pc.title).startswith("resolucion:"):
                    continue
                child = by_num.get(f"{pc.num}.1")
                if not child or not norm_key(child.title).startswith("escrito:"):
                    continue
                if child.fecha > pc.fecha or assign_partition(child.fecha, corte_train, corte_valid) != chosen_part:
                    continue
                if any(ex in norm_key(child.title) for ex in EXCLUDED_TITLE_SUBSTRINGS):
                    continue

                esc_raw = extract_piece_text(child, all_starts, marker_pages, max_pages=2)
                res_raw = extract_piece_text(pc, all_starts, marker_pages, max_pages=2)
                if len(esc_raw) < 120 or len(res_raw) < 80:
                    continue
                if has_severe_ocr_damage(esc_raw) or has_severe_ocr_damage(res_raw):
                    ocr_rejected += 1
                    continue

                esc_clean, w1 = anonymize_text(esc_raw, meta)
                res_clean, w2 = anonymize_text(res_raw, meta)
                if w1 or w2:
                    pii_rejected += 1
                    continue

                esc_frag = trim_fragment(esc_clean, 1400)
                res_frag = trim_fragment(res_clean, 1100)
                if len(esc_frag) < 100 or len(res_frag) < 70:
                    continue

                combined_frag = (
                    f"[Actuación 1 — Folio {child.folio}, {child.fecha.isoformat()}]\n{esc_frag}\n\n"
                    f"[Actuación 2 — Folio {pc.folio}, {pc.fecha.isoformat()}]\n{res_frag}"
                )
                h_a = hashlib.sha256(norm_space(esc_frag.casefold()).encode()).hexdigest()
                h_b = hashlib.sha256(norm_space(combined_frag.casefold()).encode()).hexdigest()
                if h_a in seen_frag_hashes or h_b in seen_frag_hashes:
                    continue

                seen_frag_hashes.update((h_a, h_b))
                pair_uid = f"{grupo}-par-{child.folio}-{pc.folio}"
                item_a = {
                    "id": f"{pair_uid}-a",
                    "grupo": grupo,
                    "fecha": child.fecha.isoformat(),
                    "particion": chosen_part,
                    "fuente": f"registro-privado:{grupo}",
                    "localizador": f"Cuaderno {child.cuaderno_name}, Folio {child.folio}, escrito",
                    "titulo_pjud": child.title,
                    "estrato": "par_contrafactico",
                    "rol_par": "solo_escrito",
                    "par_id": pair_uid,
                    "fragmento": esc_frag,
                }
                item_b = {
                    "id": f"{pair_uid}-b",
                    "grupo": grupo,
                    "fecha": max(child.fecha, pc.fecha).isoformat(),
                    "particion": chosen_part,
                    "fuente": f"registro-privado:{grupo}",
                    "localizador": (
                        f"Cuaderno {pc.cuaderno_name}, Folio {child.folio} (escrito) "
                        f"y Folio {pc.folio} (resolución)"
                    ),
                    "titulo_pjud": f"{child.title} -> {pc.title}",
                    "estrato": "par_contrafactico",
                    "rol_par": "escrito_y_resolucion",
                    "par_id": pair_uid,
                    "fragmento": combined_frag,
                }
                selected[chosen_part]["par_contrafactico"].extend([item_a, item_b])
                added_from_cause += 2
                break

        # 2. Pieza individual para un estrato pendiente
        if added_from_cause == 0:
            for pc in part_pieces:
                raw_piece = extract_piece_text(pc, all_starts, marker_pages, max_pages=2)
                if len(raw_piece) < 80:
                    continue
                bucket_pre = classify_bucket(pc, raw_piece)
                if bucket_pre not in bucket_weights or not needs_more(chosen_part, bucket_pre):
                    continue
                if has_severe_ocr_damage(raw_piece):
                    ocr_rejected += 1
                    continue

                clean_piece, warns = anonymize_text(raw_piece, meta)
                if warns:
                    pii_rejected += 1
                    continue
                clean_piece = trim_fragment(clean_piece, 1900)
                if len(clean_piece) < 70:
                    continue

                bucket = classify_bucket(pc, clean_piece)
                if bucket not in bucket_weights or not needs_more(chosen_part, bucket):
                    continue

                h = hashlib.sha256(norm_space(clean_piece.casefold()).encode()).hexdigest()
                if h in seen_frag_hashes:
                    continue

                skel = re.sub(r"\d+", "#", norm_key(clean_piece))[:160]
                max_per_skel = 4 if bucket == "resolucion_escueta_abstencion" else 2
                if seen_skeletons[skel] >= max_per_skel:
                    continue

                seen_frag_hashes.add(h)
                seen_skeletons[skel] += 1

                tipo_doc = (
                    "resolución" if norm_key(pc.title).startswith("resolucion:")
                    else "escrito" if norm_key(pc.title).startswith("escrito:")
                    else "actuación"
                )
                item = {
                    "id": f"{grupo}-f{pc.folio}-{pc.marker_page}",
                    "grupo": grupo,
                    "fecha": pc.fecha.isoformat(),
                    "particion": chosen_part,
                    "fuente": f"registro-privado:{grupo}",
                    "localizador": f"Cuaderno {pc.cuaderno_name}, Folio {pc.folio}, {tipo_doc}",
                    "titulo_pjud": pc.title,
                    "estrato": bucket,
                    "rol_par": None,
                    "par_id": None,
                    "fragmento": clean_piece,
                }
                selected[chosen_part][bucket].append(item)
                added_from_cause += 1
                break

        if added_from_cause > 0:
            used_causes.add(cause_raw_key)
            private_map.append({
                "grupo": grupo,
                "particion": chosen_part,
                "rol": rol,
                "tribunal": trib,
                "procedimiento": meta.procedimiento,
                "materia": meta.materia,
                "archivo_origen": str(txt_path),
            })

    all_items: list[dict] = []
    for part in ("train", "valid", "test"):
        part_items = [item for b in bucket_weights for item in selected[part][b]]
        part_items.sort(key=lambda x: (x["fecha"], x["id"]))
        all_items.extend(part_items)

    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.mapa_privado.parent.mkdir(parents=True, exist_ok=True)

    with args.salida.open("w", encoding="utf-8") as f:
        for item in all_items:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    with args.mapa_privado.open("w", encoding="utf-8") as f:
        for row in private_map:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(
        f"Escaneadas {scanned} causas | Rechazadas PII: {pii_rejected} | "
        f"Rechazadas OCR: {ocr_rejected}"
    )
    print(f"Causas únicas seleccionadas: {len(used_causes)} | Total candidatos: {len(all_items)}")
    for part in ("train", "valid", "test"):
        counts = {b: len(selected[part][b]) for b in bucket_weights}
        tot = sum(counts.values())
        dates = [it["fecha"] for b in bucket_weights for it in selected[part][b]]
        drange = f"{min(dates)} .. {max(dates)}" if dates else "vacío"
        print(f"  {part:5s}: {tot:3d} ({drange}) -> {counts}")


if __name__ == "__main__":
    main()
