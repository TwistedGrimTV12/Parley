"""Documentos (Artifacts): detecta qué archivos crea o modifica una IA durante un turno.

Antes del turno se toma una instantánea de la carpeta de trabajo (nombre, fecha y tamaño, más una copia de
los archivos pequeños). Al terminar se compara: lo nuevo es «creado», lo cambiado es «modificado» (con su
diff +N −M). Las copias «antes» de lo modificado se guardan en `.versiones/<token>/` para poder verlas.

Si la IA edita un adjunto del usuario (`adjuntos/…`), el original se restaura y la versión editada queda
en `archivos modificados/`, así nunca se pierde lo que subió el usuario.
"""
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
