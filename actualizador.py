"""Actualizador de Parley: consulta el último release en GitHub y, si es más nuevo,
descarga el zip y lo aplica sobre la carpeta del programa sin tocar los datos del usuario.
Solo biblioteca estándar. Repo público: no hace falta ninguna credencial."""

import hashlib
import hmac
import io
import json
import os
import re
import shutil
import stat
import tempfile
import urllib.parse
import urllib.request
import zipfile
import zlib
from pathlib import Path

# «usuario/repositorio» en GitHub. Se puede cambiar con CHAT_IAS_REPO (útil para pruebas o forks).
REPO = os.environ.get("CHAT_IAS_REPO", "TwistedGrimTV12/Parley")
CARPETA = Path(__file__).resolve().parent
# Lo que nunca se sobrescribe ni se borra: datos y ajustes de cada equipo.
PROTEGIDOS = {"config.json", "uso.json", "conversaciones", "adjuntos", ".git", "__pycache__", ".github"}
MAX_ZIP = 100 * 1024 * 1024
MAX_ENTRADA_DESCOMPRIMIDA = 50 * 1024 * 1024
MAX_TOTAL_DESCOMPRIMIDO = 200 * 1024 * 1024
MAX_ARCHIVOS_ZIP = 2000
_BLOQUE_ZIP = 64 * 1024
HOSTS_PERMITIDOS = {
    "api.github.com",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "codeload.github.com",
}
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


def _validar_url(url):
    p = urllib.parse.urlparse(str(url or ""))
    host = (p.hostname or "").lower()
    if p.scheme != "https":
        raise ErrorActualizacion("Solo se aceptan descargas por HTTPS.")
    if host not in HOSTS_PERMITIDOS:
        raise ErrorActualizacion(f"Dominio no permitido para actualizaciones: {host or '(vacío)'}")


class _RedirectSoloHttps(urllib.request.HTTPRedirectHandler):
    """Impide downgrade HTTPS→HTTP o saltos a dominios fuera de GitHub en redirecciones."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destino = urllib.parse.urljoin(req.full_url, newurl)
        _validar_url(destino)
        return super().redirect_request(req, fp, code, msg, headers, destino)


def _pedir(url, limite=None, aceptar="application/vnd.github+json"):
    _validar_url(url)
    pet = urllib.request.Request(url, headers={"User-Agent": "Parley-actualizador",
                                               "Accept": aceptar})
    opener = urllib.request.build_opener(_RedirectSoloHttps())
    try:
        with opener.open(pet, timeout=TIEMPO) as r:
            _validar_url(r.geturl())
            datos = r.read(limite + 1 if limite else -1)
    except ErrorActualizacion:
        raise
    except OSError as e:
        raise ErrorActualizacion(f"No pude conectar con GitHub: {e}")
    if limite and len(datos) > limite:
        raise ErrorActualizacion("La descarga es demasiado grande.")
    return datos


def _parsear_sha256(texto):
    for linea in str(texto or "").splitlines():
        partes = linea.strip().split()
        if not partes:
            continue
        candidato = partes[0].lower()
        if candidato.startswith("sha256:"):
            candidato = candidato.split(":", 1)[1]
        if re.fullmatch(r"[0-9a-f]{64}", candidato):
            return candidato
    raise ErrorActualizacion("El archivo de verificación SHA-256 no es válido.")


def verificar_sha256(datos, esperado):
    esperado = _parsear_sha256(esperado)
    calculado = hashlib.sha256(datos).hexdigest().lower()
    if not hmac.compare_digest(calculado, esperado):
        raise ErrorActualizacion("La suma SHA-256 del paquete descargado no coincide.")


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
    assets = [a for a in (r.get("assets") or []) if isinstance(a, dict)]
    asset_zip = next((a for a in assets
                      if str(a.get("name", "")).endswith(".zip") and a.get("browser_download_url")), None)
    url = asset_zip["browser_download_url"] if asset_zip else r.get("zipball_url")
    sha256 = None
    sha256_url = None
    if asset_zip:
        digest = str(asset_zip.get("digest") or "")
        if digest.lower().startswith("sha256:"):
            sha256 = _parsear_sha256(digest)
        nombre_sha = f"{asset_zip.get('name')}.sha256"
        asset_sha = next((a for a in assets if a.get("name") == nombre_sha and a.get("browser_download_url")), None)
        if asset_sha is None:
            asset_sha = next((a for a in assets
                              if str(a.get("name", "")).endswith(".zip.sha256") and a.get("browser_download_url")), None)
        if asset_sha:
            sha256_url = asset_sha["browser_download_url"]
    return {
        "version": version,
        "url": url,
        "sha256": sha256,
        "sha256_url": sha256_url,
        "notas": str(r.get("body") or "")[:2000],
    }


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
        total_descomprimido = 0
        archivos = 0
        for info in z.infolist():
            rel = info.filename[len(prefijo):] if info.filename.startswith(prefijo) else None
            if not rel or info.is_dir():
                continue
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ErrorActualizacion(f"El zip contiene un enlace simbólico no permitido: {info.filename}")
            archivos += 1
            if archivos > MAX_ARCHIVOS_ZIP:
                raise ErrorActualizacion("El zip contiene demasiados archivos.")
            destino = (tmp / rel).resolve()
            if tmp not in destino.parents:          # zip slip: rutas con ../ o absolutas
                raise ErrorActualizacion(f"El zip trae una ruta peligrosa: {info.filename}")
            if info.file_size > MAX_ENTRADA_DESCOMPRIMIDA or total_descomprimido + info.file_size > MAX_TOTAL_DESCOMPRIMIDO:
                raise ErrorActualizacion("El zip descomprimido supera el tamaño permitido.")
            destino.parent.mkdir(parents=True, exist_ok=True)
            entrada_bytes = 0
            try:
                with z.open(info) as src, open(destino, "wb") as dst:
                    while True:
                        restante = min(
                            MAX_ENTRADA_DESCOMPRIMIDA - entrada_bytes,
                            MAX_TOTAL_DESCOMPRIMIDO - total_descomprimido,
                        )
                        trozo = src.read(min(_BLOQUE_ZIP, restante + 1))
                        if not trozo:
                            break
                        entrada_bytes += len(trozo)
                        total_descomprimido += len(trozo)
                        if entrada_bytes > MAX_ENTRADA_DESCOMPRIMIDA or total_descomprimido > MAX_TOTAL_DESCOMPRIMIDO:
                            raise ErrorActualizacion("El zip descomprimido supera el tamaño permitido.")
                        dst.write(trozo)
            except (zipfile.BadZipFile, zlib.error):
                raise ErrorActualizacion("El archivo descargado es un zip dañado o inválido.")
            modo_zip = info.external_attr >> 16
            if rel.endswith(".sh") or (modo_zip & 0o111):
                os.chmod(destino, 0o755)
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
    """Descarga el último release, verifica su SHA-256 y lo aplica. Devuelve {'version', 'archivos'}."""
    r = ultimo_release(repo)
    if not r["url"]:
        raise ErrorActualizacion("El release no trae ningún zip.")
    if not es_mas_nueva(r["version"], version_actual(carpeta)):
        raise ErrorActualizacion("Ya tienes la última versión.")
    esperado = r.get("sha256")
    if not esperado:
        if not r.get("sha256_url"):
            raise ErrorActualizacion("El release no incluye verificación SHA-256.")
        esperado = _parsear_sha256(_pedir(r["sha256_url"], 4096, "*/*").decode("utf-8", "replace"))
    paquete = _pedir(r["url"], MAX_ZIP, "*/*")
    verificar_sha256(paquete, esperado)
    escritos = aplicar_zip(paquete, carpeta)
    return {"version": r["version"], "archivos": escritos}
