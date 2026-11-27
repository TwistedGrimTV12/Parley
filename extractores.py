"""
Extractores de contenido y diffs para el panel de documentos/artifacts de Parley.
Solo usa la biblioteca estándar de Python (sin dependencias externas).

Soporta:
- Office OOXML: .docx, .xlsx, .pptx (texto normalizado para diff + HTML saneado para vista previa)
- Tablas delimitadas: .csv, .tsv
- Texto, código, Markdown, HTML, SVG, JSON (pretty-print)
- Detección de PDF, imágenes y binarios
- Cálculo de unified diff con límites de tamaño
"""

import csv
import difflib
import html
import io
import json
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

EXT_IMAGEN = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".avif"}
EXT_TEXTO = {
    ".txt", ".md", ".markdown", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".html", ".htm", ".css", ".scss", ".json", ".xml", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".env", ".csv", ".tsv", ".sql", ".sh", ".bash", ".ps1",
    ".bat", ".cmd", ".svg", ".log", ".java", ".c", ".cpp", ".h", ".hpp", ".cs",
    ".go", ".rs", ".rb", ".php", ".r", ".tex", ".gitignore", ".dockerfile",
}

MAX_XML_BYTES = 25 * 1024 * 1024           # límite por entrada XML dentro de Office
MAX_OFFICE_TOTAL_BYTES = 50 * 1024 * 1024  # límite acumulado de XML descomprimidos por archivo Office
_BLOQUE_ZIP = 64 * 1024
MAX_TEXTO_PREVIEW = 300_000
MAX_DIFF_LINEAS = 2000
MAX_XLSX_HOJAS = 10
MAX_XLSX_FILAS = 300
MAX_XLSX_COLS = 40
MAX_PPTX_SLIDES = 100
MAX_CSV_FILAS = 400
MAX_CSV_COLS = 50

_W_URI = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = f"{{{_W_URI}}}"
_W_NS = {"w": _W_URI}
_VALORES_APAGADO = {"0", "false", "off", "none"}


def _leer_zip_xml(
    zf: zipfile.ZipFile,
    ruta: str,
    max_bytes: int | None = None,
    presupuesto: list[int] | None = None,
) -> ET.Element:
    """Lee y parsea un XML dentro de un ZIP acotando bytes reales descomprimidos (contra zip-bombs)."""
    limite = MAX_XML_BYTES if max_bytes is None else max_bytes
    if presupuesto is not None:
        limite = min(limite, presupuesto[0])
    if limite < 0:
        raise ValueError(f"Límite acumulado de XML agotado al leer: {ruta}")
    info = zf.getinfo(ruta)
    if info.file_size > limite:
        raise ValueError(f"Entrada XML demasiado grande: {ruta} ({info.file_size} bytes)")
    buf = bytearray()
    with zf.open(info) as f:
        while True:
            falta = limite - len(buf) + 1
            trozo = f.read(min(_BLOQUE_ZIP, falta))
            if not trozo:
                break
            buf.extend(trozo)
            if len(buf) > limite:
                raise ValueError(f"Entrada XML supera el límite real al descomprimir: {ruta}")
    if presupuesto is not None:
        presupuesto[0] -= len(buf)
    return ET.fromstring(bytes(buf))


def _normalizar_target_zip(base_dir: str, target: str) -> str:
    """Resuelve rutas relativas dentro de archivos .rels de OOXML."""
    tgt = (target or "").replace("\\", "/").strip()
    if not tgt:
        return ""
    if tgt.startswith("/"):
        return posixpath.normpath(tgt.lstrip("/"))
    return posixpath.normpath(posixpath.join(base_dir, tgt))


def _tag_local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def decodificar_texto(crudo: bytes) -> str | None:
    """Decodifica bytes de texto plano; devuelve None si parece binario (contiene NUL)."""
    if b"\x00" in crudo[:8192]:
        return None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return crudo.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


def _flag_docx(rpr: ET.Element | None, nombre: str) -> bool:
    """Devuelve True si una propiedad de formato (<w:b>, <w:i>, <w:u>) está activa."""
    if rpr is None:
        return False
    el = rpr.find(f"w:{nombre}", _W_NS)
    if el is None:
        return False
    val = el.attrib.get(f"{_W}val")
    if val is None:
        return True
    return val.strip().lower() not in _VALORES_APAGADO


def extraer_docx(crudo: bytes) -> tuple[str, str]:
    """Extrae (texto_normalizado, html_render) de un .docx usando solo stdlib."""
    presupuesto = [MAX_OFFICE_TOTAL_BYTES]
    with zipfile.ZipFile(io.BytesIO(crudo)) as zf:
        estilos = {}
        if "word/styles.xml" in zf.namelist():
            sroot = _leer_zip_xml(zf, "word/styles.xml", presupuesto=presupuesto)
            for st in sroot.findall(".//w:style", _W_NS):
                sid = st.attrib.get(f"{_W}styleId", "")
                sname_el = st.find("w:name", _W_NS)
                sname = sname_el.attrib.get(f"{_W}val", "") if sname_el is not None else ""
                if sid:
                    estilos[sid] = sname or sid
        root = _leer_zip_xml(zf, "word/document.xml", presupuesto=presupuesto)

    body = root.find("w:body", _W_NS)
    if body is None:
        return "", "<p>(Documento vacío)</p>"

    def nivel_heading(p: ET.Element) -> int:
        ppr = p.find("w:pPr", _W_NS)
        if ppr is None:
            return 0
        ps = ppr.find("w:pStyle", _W_NS)
        if ps is None:
            return 0
        val = ps.attrib.get(f"{_W}val", "")
        nombre = (estilos.get(val, val) or "").lower()
        if "subtitle" in nombre or "subtítulo" in nombre or "subtitulo" in nombre:
            return 2
        m = re.search(r"(?:heading|t[ií]tulo)\s*([1-6])", nombre)
        if m:
            return min(int(m.group(1)), 4)
        if "title" in nombre or nombre in ("título", "titulo"):
            return 1
        return 0

    def recorrer_runs(nodo: ET.Element, txt_partes: list[str], html_partes: list[str]) -> None:
        for hijo in nodo:
            tag = hijo.tag
            # Ignorar contenido eliminado en control de cambios o propiedades
            if tag in (f"{_W}del", f"{_W}moveFrom", f"{_W}pPr", f"{_W}rPr"):
                continue
            if tag == f"{_W}r":
                rpr = hijo.find("w:rPr", _W_NS)
                negrita = _flag_docx(rpr, "b")
                cursiva = _flag_docx(rpr, "i")
                subray = _flag_docx(rpr, "u")
                buf = []
                for h in hijo:
                    if h.tag == f"{_W}t" and h.text:
                        buf.append(h.text)
                    elif h.tag == f"{_W}tab":
                        buf.append("\t")
                    elif h.tag in (f"{_W}br", f"{_W}cr"):
                        buf.append("\n")
                s = "".join(buf)
                if not s:
                    continue
                txt_partes.append(s)
                seg = html.escape(s).replace("\n", "<br>").replace("\t", "&emsp;")
                if subray:
                    seg = f"<u>{seg}</u>"
                if cursiva:
                    seg = f"<em>{seg}</em>"
                if negrita:
                    seg = f"<strong>{seg}</strong>"
                html_partes.append(seg)
            else:
                # Permite atravesar <w:hyperlink>, <w:ins>, <w:sdtContent>, etc.
                recorrer_runs(hijo, txt_partes, html_partes)

    def texto_y_html_runs(p: ET.Element) -> tuple[str, str]:
        txt_partes: list[str] = []
        html_partes: list[str] = []
        recorrer_runs(p, txt_partes, html_partes)
        return "".join(txt_partes).strip(), "".join(html_partes)

    lineas_txt: list[str] = []
    bloques_html: list[str] = []
    en_lista = False

    def cerrar_lista() -> None:
        nonlocal en_lista
        if en_lista:
            bloques_html.append("</ul>")
            en_lista = False

    for child in body:
        if child.tag == f"{_W}p":
            txt, h_inner = texto_y_html_runs(child)
            if not txt:
                cerrar_lista()
                continue
            ppr = child.find("w:pPr", _W_NS)
            es_lista = ppr is not None and ppr.find("w:numPr", _W_NS) is not None
            h_lvl = nivel_heading(child)
            if h_lvl:
                cerrar_lista()
                lineas_txt.append(f"{'#' * h_lvl} {txt}")
                bloques_html.append(f"<h{h_lvl}>{h_inner}</h{h_lvl}>")
            elif es_lista:
                if not en_lista:
                    bloques_html.append("<ul>")
                    en_lista = True
                lineas_txt.append(f"- {txt}")
                bloques_html.append(f"<li>{h_inner}</li>")
            else:
                cerrar_lista()
                lineas_txt.append(txt)
                bloques_html.append(f"<p>{h_inner}</p>")
        elif child.tag == f"{_W}tbl":
            cerrar_lista()
            filas_html = []
            for r_idx, tr in enumerate(child.findall("w:tr", _W_NS)):
                celdas_txt = []
                celdas_html = []
                tag_c = "th" if r_idx == 0 else "td"
                for tc in tr.findall("w:tc", _W_NS):
                    ps = []
                    phs = []
                    for p in tc.findall("w:p", _W_NS):
                        pt, ph = texto_y_html_runs(p)
                        if pt:
                            ps.append(pt)
                            phs.append(ph)
                    celdas_txt.append(" ".join(ps))
                    celdas_html.append(f"<{tag_c}>{'<br>'.join(phs)}</{tag_c}>")
                lineas_txt.append(" | ".join(celdas_txt))
                filas_html.append(f"<tr>{''.join(celdas_html)}</tr>")
            if filas_html:
                thead = f"<thead>{filas_html[0]}</thead>"
                tbody = f"<tbody>{''.join(filas_html[1:])}</tbody>" if len(filas_html) > 1 else ""
                bloques_html.append(f'<div class="tabla"><table>{thead}{tbody}</table></div>')

    cerrar_lista()
    return "\n\n".join(lineas_txt), "".join(bloques_html) or "<p>(Sin texto visible)</p>"


def _texto_sin_rph(nodo: ET.Element) -> str:
    """Concatena texto de etiquetas <t> omitiendo guías fonéticas <rPh>."""
    partes: list[str] = []

    def caminar(el: ET.Element) -> None:
        loc = _tag_local(el.tag)
        if loc == "rPh":
            return
        if loc == "t" and el.text:
            partes.append(el.text)
            return
        for h in el:
            caminar(h)

    caminar(nodo)
    return "".join(partes)


def _col_a_indice(ref: str) -> int | None:
    """Convierte referencia de celda Excel ('A1' -> 0, 'D5' -> 3, 'AA1' -> 26)."""
    m = re.match(r"^([A-Za-z]+)", ref or "")
    if not m:
        return None
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def extraer_xlsx(crudo: bytes) -> tuple[str, str]:
    """Extrae (texto_normalizado, html_render) de un .xlsx usando solo stdlib."""
    presupuesto = [MAX_OFFICE_TOTAL_BYTES]
    with zipfile.ZipFile(io.BytesIO(crudo)) as zf:
        nombres = set(zf.namelist())
        compartidas: list[str] = []
        if "xl/sharedStrings.xml" in nombres:
            sroot = _leer_zip_xml(zf, "xl/sharedStrings.xml", presupuesto=presupuesto)
            for si in sroot:
                if _tag_local(si.tag) == "si":
                    compartidas.append(_texto_sin_rph(si))

        hojas_info: list[tuple[str, str]] = []
        if "xl/workbook.xml" in nombres:
            wroot = _leer_zip_xml(zf, "xl/workbook.xml", presupuesto=presupuesto)
            rels: dict[str, str] = {}
            if "xl/_rels/workbook.xml.rels" in nombres:
                rroot = _leer_zip_xml(zf, "xl/_rels/workbook.xml.rels", presupuesto=presupuesto)
                for rel in rroot:
                    rid = rel.attrib.get("Id", "")
                    tgt = _normalizar_target_zip("xl", rel.attrib.get("Target", ""))
                    if rid and tgt:
                        rels[rid] = tgt
            for sh in wroot.iter():
                if _tag_local(sh.tag) == "sheet":
                    nombre_sh = sh.attrib.get("name", "Hoja")
                    rid = next((v for k, v in sh.attrib.items() if k.endswith("}id") or k == "r:id"), "")
                    ruta_sh = rels.get(rid, "")
                    if ruta_sh in nombres:
                        hojas_info.append((nombre_sh, ruta_sh))

        if not hojas_info:
            hojas_xml = [n for n in nombres if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)]
            hojas_xml.sort(key=lambda s: int(re.search(r"sheet(\d+)\.xml$", s).group(1)))
            hojas_info = [(Path(n).stem, n) for n in hojas_xml]

        txt_hojas: list[str] = []
        html_hojas: list[str] = []
        for titulo_sh, ruta_sh in hojas_info[:MAX_XLSX_HOJAS]:
            sxml = _leer_zip_xml(zf, ruta_sh, presupuesto=presupuesto)
            filas: list[list[str]] = []
            for row in sxml.iter():
                if _tag_local(row.tag) != "row":
                    continue
                celdas_por_col: dict[int, str] = {}
                siguiente_col = 0
                for c in row:
                    if _tag_local(c.tag) != "c":
                        continue
                    col_idx = _col_a_indice(c.attrib.get("r", ""))
                    if col_idx is None:
                        col_idx = siguiente_col
                    siguiente_col = col_idx + 1
                    if col_idx >= MAX_XLSX_COLS:
                        continue

                    tipo = c.attrib.get("t", "")
                    v_el = next((ch for ch in c if _tag_local(ch.tag) == "v"), None)
                    is_el = next((ch for ch in c if _tag_local(ch.tag) == "is"), None)
                    val = ""
                    if tipo == "s" and v_el is not None and (v_el.text or "").isdigit():
                        idx = int(v_el.text)
                        val = compartidas[idx] if 0 <= idx < len(compartidas) else ""
                    elif tipo == "inlineStr" and is_el is not None:
                        val = _texto_sin_rph(is_el)
                    elif tipo == "b" and v_el is not None and v_el.text is not None:
                        val = "TRUE" if v_el.text.strip() in ("1", "true", "TRUE") else "FALSE"
                    elif v_el is not None and v_el.text is not None:
                        val = v_el.text
                    celdas_por_col[col_idx] = val

                if any(v != "" for v in celdas_por_col.values()):
                    ultimo = max(celdas_por_col.keys())
                    fila = [celdas_por_col.get(i, "") for i in range(ultimo + 1)]
                    filas.append(fila)
                if len(filas) >= MAX_XLSX_FILAS:
                    break

            txt_hojas.append(f"=== {titulo_sh} ===\n" + "\n".join("\t".join(r) for r in filas))
            if filas:
                max_cols = min(max(len(r) for r in filas), MAX_XLSX_COLS)
                filas_norm = [r[:max_cols] + [""] * max(0, max_cols - len(r)) for r in filas]
                th = "<thead><tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in filas_norm[0]) + "</tr></thead>"
                tb = "<tbody>" + "".join(
                    "<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>"
                    for r in filas_norm[1:]
                ) + "</tbody>"
                html_hojas.append(
                    f'<section class="doc-hoja"><h4>{html.escape(titulo_sh)}</h4>'
                    f'<div class="tabla"><table>{th}{tb}</table></div></section>'
                )
            else:
                html_hojas.append(
                    f'<section class="doc-hoja"><h4>{html.escape(titulo_sh)}</h4><p>(Hoja vacía)</p></section>'
                )

    return "\n\n".join(txt_hojas), "".join(html_hojas) or "<p>(Libro vacío)</p>"


def extraer_pptx(crudo: bytes) -> tuple[str, str]:
    """Extrae (texto_normalizado, html_render) de un .pptx usando solo stdlib."""
    presupuesto = [MAX_OFFICE_TOTAL_BYTES]
    with zipfile.ZipFile(io.BytesIO(crudo)) as zf:
        nombres = set(zf.namelist())
        slides: list[str] = []

        # Respeta el orden real de diapositivas en presentation.xml si está disponible
        if "ppt/presentation.xml" in nombres and "ppt/_rels/presentation.xml.rels" in nombres:
            proot = _leer_zip_xml(zf, "ppt/presentation.xml", presupuesto=presupuesto)
            rroot = _leer_zip_xml(zf, "ppt/_rels/presentation.xml.rels", presupuesto=presupuesto)
            rels = {
                rel.attrib.get("Id", ""): _normalizar_target_zip("ppt", rel.attrib.get("Target", ""))
                for rel in rroot
                if rel.attrib.get("Id")
            }
            for el in proot.iter():
                if _tag_local(el.tag) == "sldId":
                    rid = next((v for k, v in el.attrib.items() if k.endswith("}id") or k == "r:id"), "")
                    ruta = rels.get(rid, "")
                    if ruta in nombres and ruta not in slides:
                        slides.append(ruta)

        if not slides:
            slides = sorted(
                [n for n in nombres if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
                key=lambda s: int(re.search(r"slide(\d+)\.xml$", s).group(1)),
            )

        txt_slides: list[str] = []
        html_slides: list[str] = []
        for idx, sname in enumerate(slides[:MAX_PPTX_SLIDES], 1):
            sroot = _leer_zip_xml(zf, sname, presupuesto=presupuesto)
            parrafos: list[str] = []
            for p in sroot.iter():
                if _tag_local(p.tag) == "p":
                    t = "".join(el.text or "" for el in p.iter() if _tag_local(el.tag) == "t").strip()
                    if t:
                        parrafos.append(t)
            txt_slides.append(f"--- Diapositiva {idx} ---\n" + "\n".join(parrafos))
            cuerpo = "".join(f"<p>{html.escape(p)}</p>" for p in parrafos) or "<p>(Sin texto)</p>"
            html_slides.append(f'<section class="doc-slide"><h4>Diapositiva {idx}</h4>{cuerpo}</section>')

    return "\n\n".join(txt_slides), "".join(html_slides) or "<p>(Presentación vacía)</p>"


def extraer_csv(texto: str, es_tsv: bool = False) -> str:
    """Convierte texto CSV/TSV en una tabla HTML saneada."""
    delim = "\t" if es_tsv else ","
    if not es_tsv:
        primera = next((l for l in texto.splitlines() if l.strip()), "")
        if primera.count(";") > primera.count(","):
            delim = ";"
    lector = csv.reader(io.StringIO(texto), delimiter=delim)
    filas: list[list[str]] = []
    for fila in lector:
        filas.append(fila)
        if len(filas) >= MAX_CSV_FILAS:
            break
    if not filas:
        return "<p>(Tabla vacía)</p>"
    max_cols = min(max(len(r) for r in filas), MAX_CSV_COLS)
    if max_cols == 0:
        return "<p>(Tabla vacía)</p>"
    filas_norm = [r[:max_cols] + [""] * max(0, max_cols - len(r)) for r in filas]
    th = "<thead><tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in filas_norm[0]) + "</tr></thead>"
    tb = "<tbody>" + "".join(
        "<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>"
        for r in filas_norm[1:]
    ) + "</tbody>"
    return f'<div class="tabla"><table>{th}{tb}</table></div>'


def extraer_contenido(nombre: str, crudo: bytes) -> dict:
    """Devuelve {vista_tipo, texto, html_render, previsualizable} a partir del nombre y los bytes."""
    ext = Path(nombre).suffix.lower()
    if ext == ".pdf":
        return {"vista_tipo": "pdf", "texto": None, "html_render": "", "previsualizable": True}
    if ext in EXT_IMAGEN:
        return {"vista_tipo": "imagen", "texto": None, "html_render": "", "previsualizable": True}

    office = {".docx": extraer_docx, ".xlsx": extraer_xlsx, ".pptx": extraer_pptx}
    if ext in office:
        try:
            txt, html_doc = office[ext](crudo)
            return {"vista_tipo": "html_doc", "texto": txt, "html_render": html_doc, "previsualizable": True}
        except (zipfile.BadZipFile, zlib.error, ET.ParseError, OSError, KeyError, ValueError):
            return {"vista_tipo": "binario", "texto": None, "html_render": "", "previsualizable": False}

    texto = decodificar_texto(crudo)
    if texto is None:
        return {"vista_tipo": "binario", "texto": None, "html_render": "", "previsualizable": False}
    if ext in (".md", ".markdown"):
        return {"vista_tipo": "markdown", "texto": texto, "html_render": "", "previsualizable": True}
    if ext in (".html", ".htm"):
        return {"vista_tipo": "html", "texto": texto, "html_render": "", "previsualizable": True}
    if ext == ".svg":
        return {"vista_tipo": "svg", "texto": texto, "html_render": "", "previsualizable": True}
    if ext in (".csv", ".tsv"):
        return {
            "vista_tipo": "html_doc",
            "texto": texto,
            "html_render": extraer_csv(texto, ext == ".tsv"),
            "previsualizable": True,
        }
    if ext == ".json":
        try:
            formateado = json.dumps(json.loads(texto), indent=2, ensure_ascii=False)
            return {"vista_tipo": "codigo", "texto": formateado, "html_render": "", "previsualizable": True}
        except ValueError:
            pass
    return {"vista_tipo": "codigo", "texto": texto, "html_render": "", "previsualizable": True}


def texto_para_diff(nombre: str, crudo: bytes) -> str | None:
    """Devuelve el texto normalizado de un archivo para calcular diffs (incluidos .docx/.xlsx/.pptx)."""
    return extraer_contenido(nombre, crudo).get("texto")


def calcular_diff(
    nombre: str,
    texto_antes: str | None,
    texto_despues: str | None,
    max_texto: int | None = None,
    max_lineas: int | None = None,
) -> dict:
    """Calcula unified diff y estadísticas (+N / -M) con recorte seguro por tamaño."""
    if texto_antes is None or texto_despues is None:
        return {"lineas": [], "mas": None, "menos": None, "tiene_diff": False, "recortado": False}

    lim_texto = MAX_TEXTO_PREVIEW if max_texto is None else max_texto
    lim_lineas = MAX_DIFF_LINEAS if max_lineas is None else max_lineas
    la = texto_antes[:lim_texto].splitlines()
    ld = texto_despues[:lim_texto].splitlines()
    todas = list(difflib.unified_diff(la, ld, fromfile=f"a/{nombre}", tofile=f"b/{nombre}", lineterm="", n=3))
    mas = sum(1 for l in todas if l.startswith("+") and not l.startswith("+++"))
    menos = sum(1 for l in todas if l.startswith("-") and not l.startswith("---"))
    recortado = len(todas) > lim_lineas
    lineas = todas[:lim_lineas] + ["... (diff recortado por tamaño)"] if recortado else todas
    return {
        "lineas": lineas,
        "mas": mas,
        "menos": menos,
        "tiene_diff": bool(todas),
        "recortado": recortado,
    }
