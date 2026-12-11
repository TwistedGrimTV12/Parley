"""Documentos (Artifacts): detecta qué archivos crea o modifica una IA durante un turno.

Antes del turno se toma una instantánea de la carpeta de trabajo (nombre, fecha y tamaño, más una copia de
los archivos pequeños). Al terminar se compara: lo nuevo es «creado», lo cambiado es «modificado» (con su
diff +N −M). Las copias «antes» de lo modificado se guardan en `.versiones/<token>/` para poder verlas.

Si la IA edita un adjunto del usuario (`adjuntos/…`), el original se restaura y la versión editada queda
en `archivos modificados/`, así nunca se pierde lo que subió el usuario.
"""
from collections import deque
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import threading
import time
from pathlib import Path

import extractores

MAX_ARCHIVOS = 20000                # archivos que se miran en la carpeta de trabajo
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
RE_UNDO_TOKEN = re.compile(r"^undo-[0-9a-f]{16}$")

_CANDADO_ACTIVAS = threading.Lock()
_ACTIVAS = {}


def _menciona(evidencias, rel, nombre):
    rel_norm = rel.replace("\\", "/")
    for ev in evidencias:
        if not ev:
            continue
        s = str(ev).replace("\\", "/")
        if rel_norm in s or (nombre and nombre in s):
            return True
    return False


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
        self._trabajo_real = self.trabajo.resolve()
        self.creada_en = time.time()
        self.meta = {}                                   # ruta -> (mtime_ns, tamaño)
        self.token = secrets.token_hex(6)
        self.tmp = self.trabajo / CARPETA_VERSIONES / f"_tmp-{self.token}"
        self._registrada = False
        self.vio_herramientas = False
        self.uso_escritura = False
        self.uso_shell = False
        self.rutas_escritura = set()
        self.evidencia_escritura = []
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
        with _CANDADO_ACTIVAS:
            _ACTIVAS.setdefault(self._trabajo_real, []).append(self)
            self._registrada = True

    def _desregistrar(self):
        with _CANDADO_ACTIVAS:
            lista = _ACTIVAS.get(self._trabajo_real)
            if lista and self in lista:
                lista.remove(self)
                if not lista:
                    _ACTIVAS.pop(self._trabajo_real, None)
            self._registrada = False

    def registrar_herramienta(self, nombre, ruta=None, texto="", escritura=False, shell=False):
        with _CANDADO_ACTIVAS:
            self.vio_herramientas = True
            if escritura:
                self.uso_escritura = True
            if shell:
                self.uso_shell = True
            if ruta and escritura:
                try:
                    p = Path(ruta)
                    if not p.is_absolute():
                        p = self.trabajo / p
                    rel = p.resolve().relative_to(self._trabajo_real).as_posix()
                    if rel and not any(part.startswith(".") for part in Path(rel).parts):
                        self.rutas_escritura.add(rel)
                except (OSError, ValueError):
                    pass
                self.evidencia_escritura.append(str(ruta))
            if texto and escritura:
                self.evidencia_escritura.append(str(texto))

    def _pertenece_a_este_turno(self, rel, nombre, otras, texto_final):
        if rel in self.rutas_escritura:
            return True
        if any(rel in o.rutas_escritura for o in otras):
            return False
        if self.vio_herramientas and not self.uso_escritura:
            return False
        if self.rutas_escritura and not self.uso_shell:
            return False
        if otras:
            self_menciona = _menciona(self.evidencia_escritura, rel, nombre) or _menciona(
                [texto_final] if texto_final else [], rel, nombre
            )
            otra_menciona = any(_menciona(o.evidencia_escritura, rel, nombre) for o in otras)
            if otra_menciona and not self_menciona:
                return False
            if not self.vio_herramientas and any(o.uso_escritura for o in otras) and not self_menciona:
                return False
        return True

    def descartar(self):
        self._desregistrar()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cerrar(self, texto_final=""):
        """Compara con el estado actual y devuelve la lista de documentos (dicts para guardar en el mensaje)."""
        try:
            return self._comparar(texto_final=texto_final)
        finally:
            self.descartar()

    def _comparar(self, texto_final=""):
        docs = []
        candidatos = []
        vistos = set()

        def _evaluar(rel, p):
            try:
                st = p.stat()
            except OSError:
                return
            antes = self.meta.get(rel)
            if antes is None:
                if rel.startswith("adjuntos/"):
                    return               # subidas del usuario, no creaciones de la IA
                candidatos.append((rel, p, "creado", st.st_mtime_ns, st.st_size))
            elif antes != (st.st_mtime_ns, st.st_size):
                candidatos.append((rel, p, "modificado", st.st_mtime_ns, st.st_size))

        for rel, p in _recorrer(self.trabajo):
            vistos.add(rel)
            _evaluar(rel, p)

        with _CANDADO_ACTIVAS:
            rutas_extra = [r for r in self.rutas_escritura if r not in vistos]

        for rel in rutas_extra:
            p = self.trabajo / rel
            try:
                partes = Path(rel).parts
                if (not partes or any(_ignorado(parte) for parte in partes)
                        or p.is_symlink() or not p.is_file()):
                    continue
                if p.resolve().relative_to(self._trabajo_real).as_posix() != rel:
                    continue
            except (OSError, ValueError):
                continue
            _evaluar(rel, p)

        with _CANDADO_ACTIVAS:
            otras = [s for s in _ACTIVAS.get(self._trabajo_real, []) if s is not self]
            cambios = [
                c for c in candidatos
                if self._pertenece_a_este_turno(c[0], c[1].name, otras, texto_final)
            ]
            for rel, p, _, mtime_ns, size in cambios:
                if rel.startswith("adjuntos/"):
                    continue
                for o in otras:
                    o.meta[rel] = (mtime_ns, size)
                    if o.tmp.is_dir() and size <= MAX_COPIA:
                        try:
                            dest_o = o.tmp / rel
                            dest_o.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(p, dest_o)
                        except OSError:
                            pass
            lista = _ACTIVAS.get(self._trabajo_real)
            if lista and self in lista:
                lista.remove(self)
                if not lista:
                    _ACTIVAS.pop(self._trabajo_real, None)
            self._registrada = False

        cambios.sort(key=lambda c: c[0])
        guardado = self.trabajo / CARPETA_VERSIONES / self.token
        for rel, p, estado, _, _ in cambios[:MAX_DOCUMENTOS]:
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
        st = p.stat()
        tamano = st.st_size
        despues = p.read_bytes() if tamano <= extractores.MAX_TEXTO_PREVIEW * 8 else None
        sha256_despues = hashlib.sha256(despues).hexdigest() if (despues is not None and tamano <= MAX_COPIA) else None
        doc = {"ruta": rel, "nombre": p.name, "estado": estado, "tamano": tamano,
               "mas": None, "menos": None, "version": None, "antes": None,
               "sha256_despues": sha256_despues,
               "mtime_ns_despues": st.st_mtime_ns,
               "tomada_en": round(self.creada_en, 3),
               "revertible": bool(estado == "creado" or tiene_antes)}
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


def _ruta_objetivo_segura(trabajo, rel):
    """Valida una ruta relativa para revertir/deshacer dentro de `trabajo`, sin escapes, ocultos ni symlinks."""
    if not isinstance(rel, str) or not rel or "\x00" in rel or "\\" in rel or rel.startswith("/") or Path(rel).is_absolute():
        return None
    partes = Path(rel).parts
    if not partes or any(x in ("", ".", "..") or x.startswith(".") for x in partes):
        return None
    if partes[0] == "adjuntos":
        return None
    ignorados_padre = DIRS_IGNORADOS - {CARPETA_MODIFICADOS}
    if any(parte in ignorados_padre for parte in partes[:-1]):
        return None
    trabajo_real = Path(trabajo).resolve()
    if not trabajo_real.is_dir():
        return None
    cur = trabajo_real
    for parte in partes[:-1]:
        cur = cur / parte
        if cur.is_symlink():
            return None
        if cur.exists() and not cur.is_dir():
            return None
    p = cur / partes[-1]
    if p.is_symlink() or (p.exists() and p.is_dir()):
        return None
    try:
        if p.parent.exists():
            p.parent.resolve().relative_to(trabajo_real)
        if p.exists():
            p.resolve().relative_to(trabajo_real)
    except (OSError, ValueError):
        return None
    return p, "/".join(partes)


def _sha256_archivo(p, max_bytes=MAX_COPIA):
    """Devuelve `(sha256_hex_o_None, stat_o_None)` abriendo sin seguir enlaces simbólicos."""
    if p.is_symlink() or not p.exists():
        return None, None
    try:
        fd = os.open(str(p), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None, None
    try:
        f = os.fdopen(fd, "rb")
    except OSError:
        os.close(fd)
        return None, None
    try:
        with f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode):
                return None, None
            if st.st_size > max_bytes:
                return None, st
            h = hashlib.sha256()
            while True:
                bloque = f.read(65536)
                if not bloque:
                    break
                h.update(bloque)
            return h.hexdigest(), st
    except OSError:
        return None, None


def _asegurar_sin_symlinks_hasta(raiz, carpeta):
    """Verifica que ninguna carpeta desde `raiz` hasta `carpeta` sea un enlace simbólico."""
    raiz_real = Path(raiz).resolve()
    try:
        rel = carpeta.relative_to(raiz_real)
    except ValueError:
        rel = carpeta.resolve().relative_to(raiz_real)
    cur = raiz_real
    for parte in rel.parts:
        cur = cur / parte
        if cur.is_symlink():
            raise ValueError(f"No se permiten enlaces simbólicos en {parte}.")
        if cur.exists() and not cur.is_dir():
            raise ValueError(f"La ruta padre {parte} no es una carpeta.")


def _copiar_atomico_seguro(origen, destino, raiz=None):
    """Copia `origen` a `destino` de forma atómica sin seguir enlaces simbólicos."""
    if origen.is_symlink() or not origen.is_file():
        raise ValueError("El archivo de origen no es un archivo regular.")
    if raiz is not None:
        _asegurar_sin_symlinks_hasta(raiz, destino.parent)
    elif destino.parent.is_symlink():
        raise ValueError("La carpeta de destino no puede ser un enlace simbólico.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.is_symlink() or (destino.exists() and destino.is_dir()):
        raise ValueError("El destino no puede ser un enlace simbólico ni una carpeta.")
    tmp = destino.parent / f".parley-rev-{secrets.token_hex(6)}.tmp"
    fd_in = os.open(str(origen), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        fin = os.fdopen(fd_in, "rb")
    except Exception:
        os.close(fd_in)
        raise
    try:
        with fin:
            fd_out = os.open(
                str(tmp),
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            try:
                fout = os.fdopen(fd_out, "wb")
            except Exception:
                os.close(fd_out)
                raise
            with fout:
                shutil.copyfileobj(fin, fout, 65536)
                fout.flush()
                os.fsync(fout.fileno())
        os.replace(tmp, destino)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def _escribir_json_atomico(destino, datos):
    """Escribe JSON UTF-8 de forma atómica en `destino`."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.is_symlink() or (destino.exists() and destino.is_dir()):
        raise ValueError("El archivo de manifiesto no es válido.")
    tmp = destino.parent / f".parley-json-{secrets.token_hex(6)}.tmp"
    fd = os.open(
        str(tmp),
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        f = os.fdopen(fd, "w", encoding="utf-8")
    except Exception:
        os.close(fd)
        tmp.unlink(missing_ok=True)
        raise
    try:
        with f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, destino)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def _carpeta_undo_segura(trabajo, undo_token):
    """Valida `undo_token` y devuelve su carpeta dentro de `.versiones/` sin enlaces simbólicos."""
    if not isinstance(undo_token, str) or not RE_UNDO_TOKEN.fullmatch(undo_token):
        raise ValueError("Token de deshacer no válido.")
    trabajo_real = Path(trabajo).resolve()
    base = trabajo_real / CARPETA_VERSIONES
    if base.is_symlink():
        raise ValueError("La carpeta .versiones no puede ser un enlace simbólico.")
    carpeta = base / undo_token
    if carpeta.is_symlink():
        raise ValueError("La carpeta de respaldo no puede ser un enlace simbólico.")
    if carpeta.exists() and carpeta.resolve().parent != base.resolve():
        raise ValueError("Ruta de respaldo fuera de .versiones.")
    return carpeta


def _accion_doc(doc):
    estado = doc.get("estado") or "modificado"
    if estado == "creado" or doc.get("adjunto_original"):
        return "borrar"
    return "restaurar"


def consolidar_documentos_ronda(mensajes):
    """Consolida por ruta los documentos tocados por una o más IAs dentro de la misma ronda."""
    por_ruta = {}
    orden = []
    for msg in mensajes or ():
        if not isinstance(msg, dict):
            continue
        autor = msg.get("autor") or ""
        for raw in msg.get("documentos") or ():
            if not isinstance(raw, dict):
                continue
            rel = raw.get("ruta")
            if not isinstance(rel, str) or not rel:
                continue
            if rel not in por_ruta:
                copia = dict(raw)
                accion = _accion_doc(copia)
                autores = list(copia.get("autores") or [])
                if not autores and copia.get("autor"):
                    autores.append(copia["autor"])
                if autor and autor not in autores:
                    autores.append(autor)
                copia["accion"] = accion
                copia["autores"] = autores
                copia["autor"] = ", ".join(autores)
                copia["revertible"] = True if accion == "borrar" else bool(copia.get("version") and copia.get("antes"))
                por_ruta[rel] = copia
                orden.append(rel)
            else:
                actual = por_ruta[rel]
                if autor and autor not in actual["autores"]:
                    actual["autores"].append(autor)
                actual["autor"] = ", ".join(actual["autores"])
                for campo in ("nombre", "tamano", "sha256_despues", "mtime_ns_despues"):
                    if raw.get(campo) is not None:
                        actual[campo] = raw[campo]
                if isinstance(actual.get("mas"), int) and isinstance(raw.get("mas"), int):
                    actual["mas"] += raw["mas"]
                elif raw.get("mas") is not None and actual.get("mas") is None:
                    actual["mas"] = raw["mas"]
                if isinstance(actual.get("menos"), int) and isinstance(raw.get("menos"), int):
                    actual["menos"] += raw["menos"]
                elif raw.get("menos") is not None and actual.get("menos") is None:
                    actual["menos"] = raw["menos"]
    return [por_ruta[r] for r in orden]


def estado_revertir(trabajo, docs):
    """Evalúa qué documentos de una ronda pueden revertirse y detecta ediciones posteriores del usuario."""
    items = []
    for doc in docs or ():
        if not isinstance(doc, dict):
            continue
        rel = doc.get("ruta", "")
        estado = doc.get("estado") or "modificado"
        accion = doc.get("accion") or _accion_doc(doc)
        autores = list(doc.get("autores") or ([doc["autor"]] if doc.get("autor") else []))
        autor = doc.get("autor") or ", ".join(autores)

        res = _ruta_objetivo_segura(trabajo, rel)
        if res is None:
            items.append({
                "ruta": rel,
                "nombre": doc.get("nombre") or Path(str(rel)).name,
                "estado": estado,
                "accion": accion,
                "autor": autor,
                "autores": autores,
                "tamano": doc.get("tamano") or 0,
                "mas": doc.get("mas"),
                "menos": doc.get("menos"),
                "revertible": False,
                "motivo_no_revertible": "ruta_invalida",
                "editado_despues": False,
                "editado_en": None,
                "tomada_en": doc.get("tomada_en"),
                "existe": False,
            })
            continue

        p, rel_norm = res
        sha_actual, st = _sha256_archivo(p)
        existe = st is not None
        if existe:
            tamano = st.st_size
            if doc.get("sha256_despues"):
                editado_despues = sha_actual != doc["sha256_despues"]
            elif doc.get("mtime_ns_despues") is not None:
                editado_despues = st.st_mtime_ns != doc["mtime_ns_despues"] or st.st_size != doc.get("tamano")
            else:
                editado_despues = False
            editado_en = round(st.st_mtime, 3) if editado_despues else None
        else:
            tamano = doc.get("tamano") or 0
            editado_despues = accion == "restaurar"
            editado_en = None

        if accion == "borrar":
            revertible = existe
            motivo_no = None if existe else "ya_borrado"
        else:
            previa = ruta_version(trabajo, doc.get("version"), doc.get("antes"))
            if previa:
                revertible = True
                motivo_no = None
            else:
                revertible = False
                pasa_limite = (
                    tamano > MAX_COPIA
                    or (doc.get("tamano") or 0) > MAX_COPIA
                    or doc.get("revertible") is False
                )
                motivo_no = "tamano_mayor_2mb" if pasa_limite else "sin_copia_previa"

        items.append({
            "ruta": rel_norm,
            "nombre": doc.get("nombre") or p.name,
            "estado": estado,
            "accion": accion,
            "autor": autor,
            "autores": autores,
            "tamano": tamano,
            "mas": doc.get("mas"),
            "menos": doc.get("menos"),
            "revertible": revertible,
            "motivo_no_revertible": motivo_no,
            "editado_despues": editado_despues,
            "editado_en": editado_en,
            "tomada_en": doc.get("tomada_en"),
            "existe": existe,
        })

    tomadas = [x["tomada_en"] for x in items if x.get("tomada_en") is not None]
    return {
        "archivos": items,
        "total": len(items),
        "revertibles": sum(1 for x in items if x["revertible"]),
        "tomada_en": min(tomadas) if tomadas else None,
    }


def revertir_ronda(trabajo, docs, rutas=None, meta=None):
    """Revierte los archivos indicados de una ronda y guarda respaldo en `.versiones/undo-<token>/`."""
    trabajo_real = Path(trabajo).resolve()
    por_ruta = {}
    orden_docs = []
    for doc in docs or ():
        if not isinstance(doc, dict):
            continue
        res = _ruta_objetivo_segura(trabajo_real, doc.get("ruta", ""))
        if res is None:
            continue
        _, rel_norm = res
        if rel_norm not in por_ruta:
            por_ruta[rel_norm] = doc
            orden_docs.append(rel_norm)

    if rutas is not None:
        if not isinstance(rutas, (list, tuple, set)) or not rutas:
            raise ValueError("Debes elegir al menos un archivo para revertir.")
        seleccionadas = []
        vistas = set()
        for r in rutas:
            res = _ruta_objetivo_segura(trabajo_real, r)
            if res is None:
                raise ValueError(f"Ruta no permitida: {r!r}.")
            _, rel_norm = res
            if rel_norm not in por_ruta:
                raise ValueError(f"La ruta {rel_norm!r} no pertenece a esta ronda.")
            if rel_norm not in vistas:
                vistas.add(rel_norm)
                seleccionadas.append(rel_norm)
    else:
        seleccionadas = orden_docs

    undo_token = f"undo-{secrets.token_hex(8)}"
    carpeta_undo = _carpeta_undo_segura(trabajo_real, undo_token)
    base_despues = carpeta_undo / "despues"

    revertidos = []
    omitidos = []
    entradas_manifiesto = []

    for rel in seleccionadas:
        res = _ruta_objetivo_segura(trabajo_real, rel)
        if res is None:
            raise ValueError(f"Ruta no permitida: {rel!r}.")
        p, rel_norm = res
        doc = por_ruta[rel_norm]
        accion = doc.get("accion") or _accion_doc(doc)

        if accion == "restaurar":
            previa = ruta_version(trabajo_real, doc.get("version"), doc.get("antes"))
            if not previa:
                omitidos.append({"ruta": rel_norm, "motivo": "sin_copia_previa"})
                continue
            existia = p.exists()
            respaldo = None
            sha_respaldo = None
            if existia:
                sha_prev, st_act = _sha256_archivo(p)
                if st_act is None:
                    raise ValueError(f"Ruta no permitida: {rel_norm!r}.")
                sha_respaldo = sha_prev
                if st_act.st_size <= MAX_COPIA:
                    _copiar_atomico_seguro(p, base_despues / rel_norm, raiz=trabajo_real)
                    respaldo = rel_norm
            _copiar_atomico_seguro(previa, p, raiz=trabajo_real)
            sha_tras, _ = _sha256_archivo(p)
            entradas_manifiesto.append({
                "ruta": rel_norm,
                "accion_revertir": "restaurar",
                "existia_antes_revertir": existia,
                "respaldo": respaldo,
                "sha256_respaldo": sha_respaldo,
                "sha256_tras_revertir": sha_tras,
            })
            revertidos.append({"ruta": rel_norm, "accion": "restaurar"})
        else:
            if not p.exists():
                omitidos.append({"ruta": rel_norm, "motivo": "ya_borrado"})
                continue
            sha_prev, st_act = _sha256_archivo(p)
            if st_act is None:
                raise ValueError(f"Ruta no permitida: {rel_norm!r}.")
            respaldo = None
            if st_act.st_size <= MAX_COPIA:
                _copiar_atomico_seguro(p, base_despues / rel_norm, raiz=trabajo_real)
                respaldo = rel_norm
            p.unlink()
            entradas_manifiesto.append({
                "ruta": rel_norm,
                "accion_revertir": "borrar",
                "existia_antes_revertir": True,
                "respaldo": respaldo,
                "sha256_respaldo": sha_prev,
                "sha256_tras_revertir": None,
            })
            revertidos.append({"ruta": rel_norm, "accion": "borrar"})

    if not entradas_manifiesto:
        shutil.rmtree(carpeta_undo, ignore_errors=True)
        return {"ok": True, "undo_token": None, "revertidos": [], "omitidos": omitidos}

    manifiesto = {
        "token": undo_token,
        "creado_en": round(time.time(), 3),
        "archivos": entradas_manifiesto,
        "deshecho": False,
        **(meta or {}),
    }
    _escribir_json_atomico(carpeta_undo / "manifiesto.json", manifiesto)
    return {"ok": True, "undo_token": undo_token, "revertidos": revertidos, "omitidos": omitidos}


def deshacer_revertir(trabajo, undo_token, forzar=False, conv_esperada=None):
    """Deshace un revertir previo. Si el usuario editó archivos entre medias, avisa salvo `forzar=True`."""
    trabajo_real = Path(trabajo).resolve()
    carpeta_undo = _carpeta_undo_segura(trabajo_real, undo_token)
    ruta_man = carpeta_undo / "manifiesto.json"
    if ruta_man.is_symlink() or not ruta_man.is_file():
        raise FileNotFoundError("No encuentro ese respaldo para deshacer.")
    try:
        manifiesto = json.loads(ruta_man.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"Manifiesto de respaldo dañado: {e}")
    if not isinstance(manifiesto, dict):
        raise ValueError("Manifiesto de respaldo no válido.")
    if conv_esperada and manifiesto.get("conv") and manifiesto["conv"] != conv_esperada:
        raise ValueError("Ese respaldo pertenece a otra conversación.")
    if manifiesto.get("deshecho"):
        raise ValueError("Este revertir ya se deshizo.")

    base_despues = (carpeta_undo / "despues").resolve()
    base_antes_deshacer = carpeta_undo / "antes-deshacer"
    conflictos = []
    operaciones = []

    for item in manifiesto.get("archivos") or ():
        res = _ruta_objetivo_segura(trabajo_real, item.get("ruta", ""))
        if res is None:
            raise ValueError(f"Ruta no permitida en manifiesto: {item.get('ruta')!r}.")
        p, rel_norm = res
        respaldo_rel = item.get("respaldo")
        ruta_respaldo = None
        if respaldo_rel is not None:
            if not base_despues.is_dir():
                ruta_respaldo = None
            else:
                res_resp = _ruta_objetivo_segura(base_despues, respaldo_rel)
                if res_resp is None:
                    raise ValueError(f"Ruta de respaldo no permitida: {respaldo_rel!r}.")
                ruta_respaldo = res_resp[0]
                try:
                    ruta_respaldo.resolve().relative_to(base_despues)
                except ValueError:
                    raise ValueError(f"Respaldo fuera de lugar: {respaldo_rel!r}.")

        es_conflicto = False
        if item.get("accion_revertir") == "restaurar":
            sha_actual, _ = _sha256_archivo(p)
            if not p.exists() or (
                item.get("sha256_tras_revertir") is not None and sha_actual != item["sha256_tras_revertir"]
            ):
                es_conflicto = True
        elif item.get("accion_revertir") == "borrar":
            if p.exists():
                sha_actual, _ = _sha256_archivo(p)
                if item.get("sha256_respaldo") is None or sha_actual != item["sha256_respaldo"]:
                    es_conflicto = True

        if es_conflicto:
            conflictos.append({
                "ruta": rel_norm,
                "motivo": "editado_entre_medias",
                "existe": p.exists(),
            })
        operaciones.append((item, p, rel_norm, ruta_respaldo, es_conflicto))

    if conflictos and not forzar:
        return {
            "ok": False,
            "requiere_confirmacion": True,
            "conflictos": conflictos,
            "deshechos": [],
            "omitidos": [],
        }

    deshechos = []
    omitidos = []
    for item, p, rel_norm, ruta_respaldo, es_conflicto in operaciones:
        if forzar and es_conflicto and p.exists():
            _, st_act = _sha256_archivo(p)
            if st_act is not None and st_act.st_size <= MAX_COPIA:
                _copiar_atomico_seguro(p, base_antes_deshacer / rel_norm, raiz=trabajo_real)
        if item.get("existia_antes_revertir"):
            if ruta_respaldo is not None and ruta_respaldo.is_file():
                _copiar_atomico_seguro(ruta_respaldo, p, raiz=trabajo_real)
                deshechos.append({"ruta": rel_norm, "accion": "restaurar"})
            else:
                omitidos.append({"ruta": rel_norm, "motivo": "sin_respaldo"})
        else:
            p.unlink(missing_ok=True)
            deshechos.append({"ruta": rel_norm, "accion": "borrar"})

    manifiesto["deshecho"] = True
    manifiesto["deshecho_en"] = round(time.time(), 3)
    _escribir_json_atomico(ruta_man, manifiesto)
    return {
        "ok": True,
        "requiere_confirmacion": False,
        "conflictos": conflictos,
        "deshechos": deshechos,
        "omitidos": omitidos,
    }
