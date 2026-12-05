"""Actualizador de Parley: consulta el último release en GitHub (latest.json, sin API REST) y, si es más nuevo,
descarga el zip y lo aplica sobre la carpeta del programa sin tocar los datos del usuario.
Solo biblioteca estándar. Repo público: no hace falta ninguna credencial."""

import ast
import hashlib
import hmac
import io
import json
import os
import re
import shutil
import stat
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from pathlib import Path

import licencia

# Ancla de confianza incorporada al cliente; nunca se recibe de la red.
REPO = "TwistedGrimTV12/Parley-releases"
# Introducir las claves PÚBLICAS generadas offline antes de distribuir.
# Una sola clave: la versión puente sustituye la anterior por la nueva.
CLAVES_RELEASE_HEX = ("083c9a21f2fbf676962bbbcee1a4f59a9268d6ffb76563b3d350d91016967233",)
VERSION_RE = r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})"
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
}
TIEMPO = 15


class ErrorActualizacion(Exception):
    pass


def leer_version(datos):
    try:
        texto = datos.decode("ascii")
    except UnicodeError as e:
        raise ErrorActualizacion("VERSION no es ASCII válido.") from e
    if not re.fullmatch(VERSION_RE + r"(?:\r?\n)?", texto):
        raise ErrorActualizacion("VERSION debe contener X.Y.Z canónico.")
    return texto.rstrip("\r\n")


def version_actual(carpeta=CARPETA):
    try:
        return leer_version((Path(carpeta) / "VERSION").read_bytes())
    except OSError as e:
        raise ErrorActualizacion("No se pudo leer VERSION local.") from e


def numeros(version):
    if not isinstance(version, str) or not re.fullmatch(VERSION_RE, version):
        raise ErrorActualizacion("Versión no canónica.")
    return tuple(int(n) for n in version.split("."))


def es_mas_nueva(nueva, actual):
    return numeros(nueva) > numeros(actual)


def nombre_release(tag):
    if not isinstance(tag, str) or not re.fullmatch("v" + VERSION_RE, tag):
        raise ErrorActualizacion("Tag de release no canónico.")
    return f"Parley-{tag}.zip"


def mensaje_release(tag, datos):
    nombre = nombre_release(tag)
    return f"parley-release-v1\n{tag}\n{nombre}\n{hashlib.sha256(datos).hexdigest()}\n".encode("ascii")


def claves_release(textos=None):
    textos = CLAVES_RELEASE_HEX if textos is None else textos
    if not isinstance(textos, tuple) or len(textos) != 1:
        raise ErrorActualizacion("Se exige exactamente una clave pública de releases.")
    claves = []
    for texto in textos:
        if not isinstance(texto, str) or not re.fullmatch(r"[0-9a-f]{64}", texto):
            raise ErrorActualizacion("Clave pública de releases inválida.")
        clave = bytes.fromhex(texto)
        # Rechaza puntos inválidos y de orden pequeño usando las primitivas existentes.
        punto = licencia._descomprimir(clave)
        if punto is None or licencia._comprimir(licencia._multiplicar(8, punto)) == b"\x01" + b"\x00" * 31:
            raise ErrorActualizacion("Clave pública de releases inválida.")
        claves.append(clave)
    return claves


def claves_del_cliente(datos):
    """Lee la declaración literal del cliente firmado sin ejecutar su código.

    Esto valida el formato de entrega; no analiza la seguridad del código firmado.
    """
    try:
        arbol = ast.parse(datos)
        declaraciones = [n for n in arbol.body if isinstance(n, ast.Assign)
                         and any(isinstance(t, ast.Name) and t.id == "CLAVES_RELEASE_HEX"
                                 for t in n.targets)]
        if len(declaraciones) != 1:
            raise ValueError("Declaración ausente o duplicada")
        textos = ast.literal_eval(declaraciones[0].value)
    except (SyntaxError, ValueError, TypeError, RecursionError) as e:
        raise ErrorActualizacion("El cliente del paquete no declara una clave válida.") from e
    claves_release(textos)
    return textos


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
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise ErrorActualizacion("GitHub limitó temporalmente las consultas. Inténtalo de nuevo más tarde.") from e
        raise ErrorActualizacion(f"GitHub respondió con el error {e.code}.") from e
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


class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _tag_por_redireccion():
    """Respaldo sin api.github.com: /releases/latest redirige a /releases/tag/vX.Y.Z."""
    url = f"https://github.com/{REPO}/releases/latest"
    _validar_url(url)
    pet = urllib.request.Request(url, headers={"User-Agent": "Parley-actualizador"})
    opener = urllib.request.build_opener(_SinRedireccion())
    try:
        with opener.open(pet, timeout=TIEMPO) as r:
            raise ErrorActualizacion(f"GitHub no indicó el último release (HTTP {r.status}).")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise ErrorActualizacion("GitHub limitó temporalmente las consultas. Inténtalo de nuevo más tarde.") from e
        if e.code not in (301, 302, 303, 307, 308):
            raise ErrorActualizacion(f"GitHub respondió con el error {e.code}.") from e
        destino = urllib.parse.urljoin(url, e.headers.get("Location") or "")
    except OSError as e:
        raise ErrorActualizacion(f"No pude conectar con GitHub: {e}") from e
    _validar_url(destino)
    p = urllib.parse.urlparse(destino)
    m = re.fullmatch(f"/{re.escape(REPO)}/releases/tag/(v{VERSION_RE})", p.path)
    if p.hostname.lower() != "github.com" or not m:
        raise ErrorActualizacion("GitHub devolvió un destino de release que no entiendo.")
    return m.group(1)


def _tag_y_notas():
    """Lee latest.json (descarga web, sin cuota de API); si falta, usa la redirección.

    De latest.json solo se aceptan `tag` y `notas`. Las URLs del paquete y de la firma
    se construyen aquí a partir de REPO; la confianza sigue estando en la firma Ed25519."""
    try:
        datos = json.loads(_pedir(f"https://github.com/{REPO}/releases/latest/download/latest.json",
                                  100_000, "application/json"))
        if not isinstance(datos, dict):
            raise ErrorActualizacion("latest.json inválido.")
        tag = datos.get("tag")
        nombre_release(tag)
        notas = datos.get("notas")
        return tag, (notas if isinstance(notas, str) else "")[:2000]
    except (ErrorActualizacion, ValueError):
        return _tag_por_redireccion(), ""


def ultimo_release():
    tag, notas = _tag_y_notas()
    nombre = nombre_release(tag)
    base = f"https://github.com/{REPO}/releases/download/{tag}/"
    return {"tag": tag, "version": tag[1:], "url": base + nombre,
            "firma_url": base + nombre + ".sig", "notas": notas}


def comprobar(carpeta=CARPETA):
    actual = version_actual(carpeta)
    try:
        r = ultimo_release()
    except ErrorActualizacion as e:
        # El manejador HTTP puede conservar la versión sin releer VERSION.
        e.actual = actual
        raise
    return {"actual": actual, "ultima": r["version"],
            "hay_nueva": es_mas_nueva(r["version"], actual), "notas": r["notas"]}


def aplicar_zip(datos, carpeta=CARPETA, *, version_esperada):
    """Extrae el zip a una carpeta temporal, comprueba que parece Parley y copia encima.
    Si algo falla antes de copiar, no se toca nada. Devuelve la lista de archivos escritos."""
    global CLAVES_RELEASE_HEX
    try:
        z = zipfile.ZipFile(io.BytesIO(datos))
    except zipfile.BadZipFile:
        raise ErrorActualizacion("El archivo descargado no es un zip válido.")
    carpeta = Path(carpeta)
    with z, tempfile.TemporaryDirectory(prefix="chat-ias-upd-") as tmp:
        tmp = Path(tmp).resolve()
        numeros(version_esperada)
        versiones = [i for i in z.infolist() if i.filename == "VERSION"]
        if len(versiones) != 1 or versiones[0].is_dir():
            raise ErrorActualizacion("El zip exige una única VERSION regular en la raíz.")
        vi = versiones[0]
        tipo = stat.S_IFMT(vi.external_attr >> 16)
        if tipo not in (0, stat.S_IFREG) or vi.file_size > 128:
            raise ErrorActualizacion("VERSION no es un archivo regular válido.")
        try:
            with z.open(vi) as f:
                interna = leer_version(f.read(129))
        except (zipfile.BadZipFile, zlib.error, RuntimeError) as e:
            raise ErrorActualizacion("VERSION no se puede leer del zip.") from e
        if interna != version_esperada:
            raise ErrorActualizacion("VERSION interna no coincide con el tag firmado.")
        vistos = set()
        total_descomprimido = 0
        archivos = 0
        for info in z.infolist():
            rel = info.filename
            partes = rel.rstrip("/").split("/")
            if "\\" in rel or ":" in rel or any(p in ("", ".", "..") or p.endswith((".", " ")) for p in partes):
                raise ErrorActualizacion(f"Ruta no canónica en el zip: {rel}")
            identidad = rel.rstrip("/").casefold()
            if identidad in vistos:
                raise ErrorActualizacion(f"Entrada duplicada en el zip: {rel}")
            vistos.add(identidad)
            if info.is_dir():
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
        cliente = tmp / "actualizador.py"
        if not cliente.is_file():
            raise ErrorActualizacion("El paquete no incluye actualizador.py con su clave.")
        claves_nuevas = claves_del_cliente(cliente.read_bytes())
        escritos = []
        # El cliente (con la clave nueva) se copia el último: si algo se corta antes,
        # sigue instalado el cliente viejo y se puede reinstalar la misma puente.
        for origen in sorted((p for p in tmp.rglob("*") if p.is_file()),
                             key=lambda p: (str(p.relative_to(tmp)) == "actualizador.py",
                                            str(p.relative_to(tmp)))):
            rel = origen.relative_to(tmp)
            if str(rel) == "VERSION" or rel.parts[0].casefold() in PROTEGIDOS:
                continue
            destino = carpeta / rel
            destino.parent.mkdir(parents=True, exist_ok=True)
            parcial = destino.with_name(destino.name + ".nuevo")
            shutil.copy2(origen, parcial)
            os.replace(parcial, destino)            # reemplazo atómico: nunca queda un archivo a medias
            escritos.append(str(rel))
        # Preparar VERSION sin publicarla; incluso la limpieza temporal puede fallar.
        version_parcial = carpeta / "VERSION.nuevo"
        shutil.copy2(tmp / "VERSION", version_parcial)
        escritos.append("VERSION")
    os.replace(version_parcial, carpeta / "VERSION")
    # Retirar también la anterior en el proceso vivo, antes del reinicio.
    CLAVES_RELEASE_HEX = claves_nuevas
    return escritos


def actualizar(carpeta=CARPETA):
    """Verifica autenticidad y versión antes de escribir cualquier archivo."""
    actual = version_actual(carpeta)
    claves = claves_release()
    r = ultimo_release()
    if not es_mas_nueva(r["version"], actual):
        raise ErrorActualizacion("Ya tienes la última versión o una posterior.")
    firma = _pedir(r["firma_url"], 64, "*/*")
    if len(firma) != 64:
        raise ErrorActualizacion("La firma debe contener exactamente 64 bytes.")
    paquete = _pedir(r["url"], MAX_ZIP, "*/*")
    mensaje = mensaje_release(r["tag"], paquete)
    if not any(licencia.verificar_firma(clave, mensaje, firma) for clave in claves):
        raise ErrorActualizacion("La firma de la actualización no es válida.")
    escritos = aplicar_zip(paquete, carpeta, version_esperada=r["version"])
    return {"version": r["version"], "archivos": escritos}
