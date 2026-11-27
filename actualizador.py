"""Actualizador de Parley: consulta el último release en GitHub y, si es más nuevo,
descarga el zip y lo aplica sobre la carpeta del programa sin tocar los datos del usuario.
Solo biblioteca estándar. Repo público: no hace falta ninguna credencial."""

import io
import json
import os
import re
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

# «usuario/repositorio» en GitHub. Se puede cambiar con CHAT_IAS_REPO (útil para pruebas o forks).
REPO = os.environ.get("CHAT_IAS_REPO", "TwistedGrimTV12/Parley")
CARPETA = Path(__file__).resolve().parent
# Lo que nunca se sobrescribe ni se borra: datos y ajustes de cada equipo.
PROTEGIDOS = {"config.json", "uso.json", "conversaciones", "adjuntos", ".git", "__pycache__", ".github"}
MAX_ZIP = 100 * 1024 * 1024
TIEMPO = 15


class ErrorActualizacion(Exception):
    pass


def version_actual(carpeta=CARPETA):
    try:
        return (Path(carpeta) / "VERSION").read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


def numeros(version):
    """'v1.2.10' -> (1, 2, 10). Sin sufijos raros: lo que no sea número se ignora."""
    return tuple(int(n) for n in re.findall(r"\d+", str(version).split("-")[0])[:4]) or (0,)


def es_mas_nueva(nueva, actual):
    a, b = numeros(nueva), numeros(actual)
    largo = max(len(a), len(b))
    return a + (0,) * (largo - len(a)) > b + (0,) * (largo - len(b))


def _pedir(url, limite=None, aceptar="application/vnd.github+json"):
    if not url.startswith("https://"):
        raise ErrorActualizacion("Solo se aceptan descargas por HTTPS.")
    pet = urllib.request.Request(url, headers={"User-Agent": "Parley-actualizador",
                                               "Accept": aceptar})
    try:
        with urllib.request.urlopen(pet, timeout=TIEMPO) as r:
            datos = r.read(limite + 1 if limite else -1)
    except OSError as e:
        raise ErrorActualizacion(f"No pude conectar con GitHub: {e}")
    if limite and len(datos) > limite:
        raise ErrorActualizacion("La descarga es demasiado grande.")
    return datos


def ultimo_release(repo=None):
    repo = REPO if repo is None else repo
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo or ""):
        raise ErrorActualizacion("Falta configurar el repositorio de GitHub (CHAT_IAS_REPO o REPO).")
    try:
        r = json.loads(_pedir(f"https://api.github.com/repos/{repo}/releases/latest", 1_000_000))
    except ValueError:
        raise ErrorActualizacion("GitHub devolvió una respuesta que no entiendo.")
    version = str(r.get("tag_name", "")).lstrip("v")
    if not version:
        raise ErrorActualizacion("El release no tiene versión.")
    url = next((a["browser_download_url"] for a in r.get("assets", [])
                if str(a.get("name", "")).endswith(".zip") and a.get("browser_download_url")), None) \
        or r.get("zipball_url")
    return {"version": version, "url": url, "notas": str(r.get("body") or "")[:2000]}


def comprobar(repo=None, carpeta=CARPETA):
    """{'actual', 'ultima', 'hay_nueva', 'notas'}; lanza ErrorActualizacion si no se puede saber."""
    r = ultimo_release(repo)
    actual = version_actual(carpeta)
    return {"actual": actual, "ultima": r["version"], "hay_nueva": bool(r["url"]) and es_mas_nueva(r["version"], actual),
            "notas": r["notas"]}


def _raiz_del_zip(nombres):
    """Los zips de GitHub traen una carpeta superior; los nuestros, no. Devuelve el prefijo a quitar."""
    tops = {n.split("/")[0] for n in nombres if n.strip("/")}
    if len(tops) == 1 and all("/" in n for n in nombres if n.strip("/")) and "servidor.py" not in tops:
        return tops.pop() + "/"
    return ""


def aplicar_zip(datos, carpeta=CARPETA):
    """Extrae el zip a una carpeta temporal, comprueba que parece Parley y copia encima.
    Si algo falla antes de copiar, no se toca nada. Devuelve la lista de archivos escritos."""
    try:
        z = zipfile.ZipFile(io.BytesIO(datos))
    except zipfile.BadZipFile:
        raise ErrorActualizacion("El archivo descargado no es un zip válido.")
    carpeta = Path(carpeta)
    prefijo = _raiz_del_zip(z.namelist())
    with z, tempfile.TemporaryDirectory(prefix="chat-ias-upd-") as tmp:
        tmp = Path(tmp).resolve()
        for info in z.infolist():
            rel = info.filename[len(prefijo):] if info.filename.startswith(prefijo) else None
            if not rel or info.is_dir():
                continue
            destino = (tmp / rel).resolve()
            if tmp not in destino.parents:          # zip slip: rutas con ../ o absolutas
                raise ErrorActualizacion(f"El zip trae una ruta peligrosa: {info.filename}")
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(z.read(info))
        if not (tmp / "servidor.py").is_file() or not (tmp / "VERSION").is_file():
            raise ErrorActualizacion("El zip no parece de Parley (faltan servidor.py o VERSION).")
        escritos = []
        for origen in sorted(p for p in tmp.rglob("*") if p.is_file()):
            rel = origen.relative_to(tmp)
            if rel.parts[0] in PROTEGIDOS:
                continue
            destino = carpeta / rel
            destino.parent.mkdir(parents=True, exist_ok=True)
            parcial = destino.with_name(destino.name + ".nuevo")
            shutil.copy2(origen, parcial)
            os.replace(parcial, destino)            # reemplazo atómico: nunca queda un archivo a medias
            escritos.append(str(rel))
        return escritos


def actualizar(repo=None, carpeta=CARPETA):
    """Descarga el último release y lo aplica. Devuelve {'version', 'archivos'}."""
    r = ultimo_release(repo)
    if not r["url"]:
        raise ErrorActualizacion("El release no trae ningún zip.")
    if not es_mas_nueva(r["version"], version_actual(carpeta)):
        raise ErrorActualizacion("Ya tienes la última versión.")
    escritos = aplicar_zip(_pedir(r["url"], MAX_ZIP, "*/*"), carpeta)
    return {"version": r["version"], "archivos": escritos}
