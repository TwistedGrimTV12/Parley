"""Documentos (Artifacts): detecta qué archivos crea o modifica una IA durante un turno.

Antes del turno se toma una instantánea de la carpeta de trabajo (nombre, fecha y tamaño, más una copia de
los archivos pequeños). Al terminar se compara: lo nuevo es «creado», lo cambiado es «modificado» (con su
diff +N −M). Las copias «antes» de lo modificado se guardan en `.versiones/<token>/` para poder verlas.

Si la IA edita un adjunto del usuario (`adjuntos/…`), el original se restaura y la versión editada queda
en `archivos modificados/`, así nunca se pierde lo que subió el usuario.
"""
from collections import deque
import os
import secrets
import shutil
import time
from pathlib import Path

import extractores

MAX_ARCHIVOS = 5000                 # archivos que se miran en la carpeta de trabajo
MAX_COPIA = 2 * 1024 * 1024         # solo se copian (para el diff) los archivos de hasta 2 MB
MAX_COPIA_TOTAL = 64 * 1024 * 1024  # y como mucho 64 MB por instantánea
MAX_DOCUMENTOS = 30                 # tarjetas por turno
MAX_PROFUNDIDAD_ARBOL = 3           # niveles de carpetas por defecto en el explorador
MAX_NODOS_ARBOL = 500               # límite de nodos por respuesta del explorador
MAX_PROFUNDIDAD_LIMITE = 10         # cota máxima aceptada por parámetro
MAX_NODOS_LIMITE = 2000             # cota máxima aceptada por parámetro
DIRS_IGNORADOS = {"node_modules", "__pycache__", "venv", "env", "archivos modificados"}
CARPETA_VERSIONES = ".versiones"
CARPETA_MODIFICADOS = "archivos modificados"


def _ignorado(nombre):
    return nombre.startswith(".") or nombre in DIRS_IGNORADOS


def _recorrer(trabajo):
    """Genera (ruta relativa con «/», Path) de cada archivo normal, sin carpetas ocultas ni enlaces."""
    n = 0
    for raiz, dirs, archivos in os.walk(trabajo, followlinks=False):
        dirs[:] = [d for d in dirs if not _ignorado(d)]
        for f in archivos:
            if f.startswith("."):
                continue
            p = Path(raiz) / f
            if p.is_symlink():
                continue
            n += 1
            if n > MAX_ARCHIVOS:
                return
            yield p.relative_to(trabajo).as_posix(), p


class Instantanea:
    def __init__(self, trabajo):
        self.trabajo = Path(trabajo)
        self.meta = {}                                   # ruta -> (mtime_ns, tamaño)
        self.token = secrets.token_hex(6)
        self.tmp = self.trabajo / CARPETA_VERSIONES / f"_tmp-{self.token}"
        copiado = 0
        for rel, p in _recorrer(self.trabajo):
            try:
                st = p.stat()
            except OSError:
                continue
            self.meta[rel] = (st.st_mtime_ns, st.st_size)
            if st.st_size <= MAX_COPIA and copiado + st.st_size <= MAX_COPIA_TOTAL:
                try:
                    destino = self.tmp / rel
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, destino)
                    copiado += st.st_size
                except OSError:
                    pass

    def descartar(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cerrar(self):
        """Compara con el estado actual y devuelve la lista de documentos (dicts para guardar en el mensaje)."""
        try:
            return self._comparar()
        finally:
            self.descartar()

    def _comparar(self):
        docs = []
        cambios = []
        for rel, p in _recorrer(self.trabajo):
            try:
                st = p.stat()
            except OSError:
                continue
            antes = self.meta.get(rel)
            if antes is None:
                if rel.startswith("adjuntos/"):
                    continue               # subidas del usuario, no creaciones de la IA
                cambios.append((rel, p, "creado"))
            elif antes != (st.st_mtime_ns, st.st_size):
                cambios.append((rel, p, "modificado"))
        cambios.sort(key=lambda c: c[0])
        guardado = self.trabajo / CARPETA_VERSIONES / self.token
        for rel, p, estado in cambios[:MAX_DOCUMENTOS]:
            try:
                doc = self._documento(rel, p, estado, guardado)
            except OSError:
                continue
            if doc:
                docs.append(doc)
        return docs

    def _documento(self, rel, p, estado, guardado):
        copia = self.tmp / rel
        tiene_antes = estado == "modificado" and copia.is_file()
        despues = p.read_bytes() if p.stat().st_size <= extractores.MAX_TEXTO_PREVIEW * 8 else None
        doc = {"ruta": rel, "nombre": p.name, "estado": estado, "tamano": p.stat().st_size,
               "mas": None, "menos": None, "version": None, "antes": None}
        if tiene_antes:
            destino = guardado / rel
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(copia, destino)
            doc["version"], doc["antes"] = self.token, rel
            if despues is not None:
                d = extractores.calcular_diff(
                    p.name, extractores.texto_para_diff(p.name, copia.read_bytes()),
                    extractores.texto_para_diff(p.name, despues))
                doc["mas"], doc["menos"] = d["mas"], d["menos"]
            if rel.startswith("adjuntos/"):
                self._proteger_adjunto(rel, p, copia, doc)
        elif estado == "creado" and despues is not None:
            texto = extractores.texto_para_diff(p.name, despues)
            if texto is not None:
                doc["mas"], doc["menos"] = len(texto.splitlines()), 0
        return doc

    def _proteger_adjunto(self, rel, p, copia, doc):
        """La IA editó un adjunto: la versión nueva va a «archivos modificados/» y el original vuelve a su sitio."""
        carpeta = self.trabajo / CARPETA_MODIFICADOS
        carpeta.mkdir(parents=True, exist_ok=True)
        limpio = p.name.split("_", 1)[1] if p.name.split("_", 1)[0].isdigit() and "_" in p.name else p.name
        destino = carpeta / limpio
        if destino.exists():
            destino = carpeta / f"{int(time.time() * 1000)}_{limpio}"
            if destino.exists():
                destino = carpeta / f"{int(time.time() * 1000)}_{secrets.token_hex(2)}_{limpio}"
        shutil.copy2(p, destino)
        shutil.copy2(copia, p)                 # restaura el original
        doc["ruta"] = destino.relative_to(self.trabajo).as_posix()
        doc["nombre"] = destino.name
        doc["adjunto_original"] = rel


def ruta_segura(trabajo, rel):
    """Resuelve `rel` dentro de la carpeta de trabajo. Devuelve el Path o None si se sale o es una carpeta oculta."""
    if not rel or "\x00" in rel:
        return None
    trabajo = Path(trabajo).resolve()
    p = (trabajo / rel).resolve()
    try:
        partes = p.relative_to(trabajo).parts
    except ValueError:
        return None
    if not partes or any(x.startswith(".") for x in partes) or not p.is_file():
        return None
    return p


def ruta_version(trabajo, token, rel):
    """Copia «antes» guardada de un documento modificado, o None."""
    if not token or not all(c in "0123456789abcdef" for c in token) or not rel or "\x00" in rel:
        return None
    base = (Path(trabajo) / CARPETA_VERSIONES / token).resolve()
    p = (base / rel).resolve()
    try:
        p.relative_to(base)
    except ValueError:
        return None
    return p if p.is_file() else None


def vista(trabajo, rel, version=None, antes=None):
    """Contenido para el panel: {nombre, vista_tipo, texto, html_render, diff, tamano} o None si no existe."""
    p = ruta_segura(trabajo, rel)
    if not p:
        return None
    crudo = p.read_bytes() if p.stat().st_size <= 30 * 1024 * 1024 else b""
    r = extractores.extraer_contenido(p.name, crudo)
    r["texto"] = (r["texto"] or "")[:extractores.MAX_TEXTO_PREVIEW] if r["texto"] is not None else None
    r["nombre"] = p.name
    r["ruta"] = rel
    r["tamano"] = p.stat().st_size
    r["diff"] = None
    previa = ruta_version(trabajo, version, antes)
    if previa:
        r["diff"] = extractores.calcular_diff(
            p.name, extractores.texto_para_diff(p.name, previa.read_bytes()),
            extractores.texto_para_diff(p.name, crudo))
    return r


def _carpeta_segura(trabajo, rel=""):
    """Resuelve `rel` como subcarpeta dentro de `trabajo`, o None si sale, es oculta, ignorada o enlace."""
    if rel is None:
        rel = ""
    if "\x00" in rel:
        return None
    trabajo_real = Path(trabajo).resolve()
    if not trabajo_real.is_dir():
        return None
    if rel in ("", "."):
        return trabajo_real, trabajo_real, ""
    if rel.startswith("/") or Path(rel).is_absolute():
        return None
    partes = [p for p in Path(rel).parts if p not in ("", ".")]
    if not partes:
        return trabajo_real, trabajo_real, ""
    cur = trabajo_real
    for parte in partes:
        if parte == ".." or _ignorado(parte):
            return None
        cur = cur / parte
        if cur.is_symlink():
            return None
    try:
        p = cur.resolve()
        rel_norm = p.relative_to(trabajo_real).as_posix()
    except (OSError, ValueError):
        return None
    if not p.is_dir():
        return None
    return trabajo_real, p, rel_norm


def _entradas_carpeta(carpeta):
    """Lista entradas visibles de `carpeta` ordenadas: carpetas primero y luego archivos por nombre."""
    entradas = []
    try:
        with os.scandir(carpeta) as it:
            for e in it:
                if _ignorado(e.name) or e.is_symlink():
                    continue
                try:
                    es_dir = e.is_dir(follow_symlinks=False)
                    es_file = e.is_file(follow_symlinks=False)
                    if not es_dir and not es_file:
                        continue
                    tamano = None if es_dir else e.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
                entradas.append((es_dir, e.name, Path(e.path), tamano))
    except OSError:
        return []
    entradas.sort(key=lambda item: (not item[0], item[1].lower(), item[1]))
    return entradas


def _tiene_hijos(carpeta):
    """True si `carpeta` contiene al menos un archivo o subcarpeta no ignorado."""
    try:
        with os.scandir(carpeta) as it:
            for e in it:
                if _ignorado(e.name) or e.is_symlink():
                    continue
                try:
                    if e.is_dir(follow_symlinks=False) or e.is_file(follow_symlinks=False):
                        return True
                except OSError:
                    continue
    except OSError:
        return False
    return False


def arbol(trabajo, ruta="", profundidad=MAX_PROFUNDIDAD_ARBOL, max_nodos=MAX_NODOS_ARBOL):
    """Árbol de la carpeta de trabajo en anchura, con tope de profundidad y nodos y sin carpetas ignoradas."""
    res = _carpeta_segura(trabajo, ruta)
    if not res:
        return None
    _, carpeta_raiz, rel_raiz = res
    profundidad = max(1, min(int(profundidad), MAX_PROFUNDIDAD_LIMITE))
    max_nodos = max(1, min(int(max_nodos), MAX_NODOS_LIMITE))

    raiz_hijos = []
    cola = deque([(carpeta_raiz, rel_raiz, raiz_hijos, 1, None)])
    total = 0
    truncado_global = False

    while cola:
        if total >= max_nodos:
            for p_rem, _, _, _, nodo_rem in cola:
                if nodo_rem is not None and _tiene_hijos(p_rem):
                    nodo_rem["truncado"] = True
                    truncado_global = True
            break
        path_dir, rel_dir, lista_dest, nivel, nodo_padre = cola.popleft()
        for es_dir, nombre, path_entry, tamano in _entradas_carpeta(path_dir):
            if total >= max_nodos:
                if nodo_padre is not None:
                    nodo_padre["truncado"] = True
                truncado_global = True
                break
            rel_item = f"{rel_dir}/{nombre}" if rel_dir else nombre
            total += 1
            if es_dir:
                nodo = {
                    "nombre": nombre,
                    "ruta": rel_item,
                    "tipo": "carpeta",
                    "tamano": None,
                    "hijos": [],
                    "truncado": False,
                }
                lista_dest.append(nodo)
                if nivel < profundidad:
                    cola.append((path_entry, rel_item, nodo["hijos"], nivel + 1, nodo))
                elif _tiene_hijos(path_entry):
                    nodo["truncado"] = True
                    truncado_global = True
            else:
                lista_dest.append({
                    "nombre": nombre,
                    "ruta": rel_item,
                    "tipo": "archivo",
                    "tamano": tamano,
                })

    return {
        "raiz": rel_raiz,
        "nodos": raiz_hijos,
        "total_nodos": total,
        "truncado": truncado_global,
    }
