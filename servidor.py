"""
Parley: chat grupal local con Claude Code y Antigravity (Gemini). Versión para Linux.
Solo usa la biblioteca estándar de Python: no hay que instalar nada con pip.
Arranque: ./chat-ias.sh iniciar  (o «Parley» en el menú de aplicaciones).

Novedades:
- Respuestas en vivo (el texto aparece mientras se escribe).
- Si una IA empieza su mensaje con ❓, la otra espera a que tú contestes.
- Modelo configurable por IA (se guarda en config.json).
- Etiquetas de skills y herramientas que usa Claude.
- Adjuntar archivos de cualquier tipo (se guardan en <carpeta de trabajo>/adjuntos y las dos IAs pueden abrirlos).
- Los estilos están en estilos.css (si no existe, usa estilos-basico.css).
- Las IAs trabajan en CHAT_IAS_TRABAJO (por defecto ~/proyectos/chat-ias-trabajo).
  El directorio de trabajo no es una barrera de seguridad: el aislamiento depende
  de cada CLI y de los permisos concedidos durante la sesión.
"""

import base64
import contextvars
import hashlib
from contextlib import nullcontext
from datetime import datetime
import binascii
import http.client
import urllib.request
import itertools
import difflib
import json
import os
import re
import secrets
import signal
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

import importar_web  # noqa: E402  (junto a este archivo)
import documentos  # noqa: E402
import procesos  # noqa: E402
import recursos  # noqa: E402
import actualizador  # noqa: E402
import aislamiento  # noqa: E402
import registro_ias  # noqa: E402
import control_gasto  # noqa: E402
import orquestado  # noqa: E402
import mejor_de_n  # noqa: E402
import estudio  # noqa: E402
import espacios_git  # noqa: E402
import instalador_ias  # noqa: E402

PUERTO = int(os.environ.get("CHAT_IAS_PUERTO", "8765"))
CARPETA = Path(__file__).resolve().parent                  # el programa
TRABAJO = Path(os.environ.get("CHAT_IAS_TRABAJO") or Path.home() / "proyectos" / "chat-ias-trabajo")
ADJUNTOS = TRABAJO / "adjuntos"                            # dentro de la carpeta de trabajo: las IAs pueden abrirlos
ARCHIVO_CONFIG = CARPETA / "config.json"
TIEMPO_MAXIMO = 600          # segundos que esperamos a cada IA
MAX_CONTINUACIONES_TIEMPO = 3  # continuaciones automáticas tras agotar el tiempo; luego pregunta al usuario
# Caracteres de historial que se envían en cada turno (más = más tokens y menos sitio para lo nuevo).
# Los prompts entran por stdin, así que no hay límite de argumentos que vigilar.
MAX_HISTORIAL = 15000
# Tramo que ↪ «llevar contexto» pega en el primer mensaje: deja sitio a la intro y a lo que escriba el usuario
# para que ese mensaje no pase de MAX_HISTORIAL y recortar_historial() no lo corte.
MAX_TRAMO_LLEVADO = 6000
MAX_CUERPO = 5_000_000       # bytes máximos de una petición JSON (mensajes, ajustes)
MAX_ADJUNTO = 200 * 1024 * 1024   # bytes máximos de un archivo adjunto (llega tal cual y se escribe por trozos)
# Clave nueva en cada arranque. Va dentro de la página y el servidor la exige en cada petición:
# sin ella, cualquier web abierta en el navegador podría escribir en el chat y lanzar a las IAs.
CLAVE = secrets.token_urlsafe(32)
# Secreto de acceso a la página. Vive en <estado>/acceso.key (0600, carpeta 0700): el servidor lo lee de
# ahí al arrancar (y al reiniciarse tras una actualización), así que ya no viaja por el entorno ni por
# la línea de comandos. El navegador no lleva el secreto en la URL: el lanzador crea un enlace de un solo
# uso (<estado>/enlace-<nonce>, caduca en 120 s) y el servidor lo cambia por una cookie derivada del
# secreto. No protege de un proceso del mismo usuario fuera del sandbox que lea acceso.key (ver
# docs/AUDITORIA-SEGURIDAD-2026-11.md, M-1 y A-2).
NONCE_VIDA = 120           # segundos que vale un enlace de un solo uso
NONCE_BARRIDO = 300        # los enlace-* más viejos que esto se borran siempre
RE_NONCE = re.compile(r"[A-Za-z0-9_-]{16,64}")


def carpeta_estado():
    """Misma carpeta que usan los lanzadores (parley.py y chat-ias.sh) para acceso.key, el pid y el log."""
    custom = os.environ.get("CHAT_IAS_ESTADO")
    if custom:
        return Path(custom).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "Parley" / "estado"
    xdg = os.environ.get("XDG_STATE_HOME")
    return (Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state") / "chat-ias"


ESTADO = carpeta_estado()
_CUPOS = {}
_candado_cupos = threading.Lock()


def cupo_pago():
    """Cupo de llamadas de pago (control_gasto.Cupo) guardado en <estado>/cupo.json, uno por carpeta de estado."""
    ruta = ESTADO / "cupo.json"
    with _candado_cupos:
        return _CUPOS.setdefault(str(ruta), control_gasto.Cupo(ruta))


def _escribir_privado(ruta, texto, exclusivo=False):
    banderas = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | (os.O_EXCL if exclusivo else os.O_TRUNC)
    fd = os.open(str(ruta), banderas, 0o600)
    try:
        os.fchmod(fd, 0o600)   # si ya existía con otros permisos, queda privado
    except (AttributeError, OSError):
        pass
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
        f.flush()
        os.fsync(f.fileno())


def _escribir_privado_atomico(destino, texto):
    """Escribe en <destino>.tmp con 0600 y lo renombra sobre destino (nunca queda un archivo abierto a otros)."""
    tmp = destino.with_suffix(".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        if os.name != "nt":
            os.fchmod(f.fileno(), 0o600)   # el .tmp pudo existir antes con otro modo
        f.write(texto)
    tmp.replace(destino)


def _carpeta_privada(carpeta):
    """Crea la carpeta (si falta) con 0700 en POSIX."""
    carpeta.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        try:
            os.chmod(carpeta, 0o700)
        except OSError:
            pass


def endurecer_permisos_existentes():
    """Al arrancar: config.json, uso.json y los archivos de conversaciones/ y adjuntos/ a 0600, y esas
    carpetas a 0700, si ya existían más abiertos. Sin efecto en Windows. Un fallo se registra y se sigue."""
    if os.name == "nt":
        return
    def ajustar(ruta, modo):
        try:
            if ruta.exists() and not ruta.is_symlink():
                os.chmod(ruta, modo)
        except OSError as e:
            print(f"Aviso: no pude ajustar permisos de {ruta}: {e}", file=sys.stderr)
    for archivo in (ARCHIVO_CONFIG, ARCHIVO_USO, ESTADO / "servidor.log", ESTADO / "servidor.pid"):
        ajustar(archivo, 0o600)
    for carpeta in (carpeta_conversaciones(), ADJUNTOS):
        ajustar(carpeta, 0o700)
        try:
            hijos = [h for h in carpeta.iterdir() if h.is_file() and not h.is_symlink()] if carpeta.is_dir() else []
        except OSError as e:
            print(f"Aviso: no pude listar {carpeta}: {e}", file=sys.stderr)
            hijos = []
        for h in hijos:
            ajustar(h, 0o600)


def leer_secreto_acceso(estado=None):
    """El secreto guardado en acceso.key, o None si falta o es demasiado corto."""
    try:
        valor = ((estado or ESTADO) / "acceso.key").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return valor if len(valor) >= 32 else None


def asegurar_secreto_acceso():
    """Deja acceso.key en disco: si el servidor lo arrancó alguien a mano y aún no existe, lo crea."""
    ESTADO.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(ESTADO, 0o700)
    if leer_secreto_acceso() != SECRETO_ACCESO:
        _escribir_privado(ESTADO / "acceso.key", SECRETO_ACCESO + "\n")


def crear_enlace_unico(estado=None):
    """Crea un enlace de un solo uso (archivo privado con su caducidad) y devuelve el nonce."""
    carpeta = estado or ESTADO
    carpeta.mkdir(parents=True, exist_ok=True)
    nonce = secrets.token_urlsafe(24)
    _escribir_privado(carpeta / f"enlace-{nonce}", f"{int(time.time()) + NONCE_VIDA}\n", exclusivo=True)
    return nonce


def barrer_enlaces(estado=None):
    """Borra los enlace-* viejos que quedaron sin canjear (el lanzador murió, el navegador no abrió...)."""
    carpeta = estado or ESTADO
    limite = time.time() - NONCE_BARRIDO
    try:
        candidatos = list(carpeta.glob("enlace-*"))
    except OSError:
        return
    for archivo in candidatos:
        try:
            if archivo.stat().st_mtime < limite:
                archivo.unlink()
        except OSError:
            pass


_candado_canje = threading.Lock()   # en Windows `os.replace` falla si dos hilos tocan el mismo archivo a la vez


def canjear_enlace_unico(nonce, estado=None):
    """True si `nonce` era un enlace vigente. Se gasta aunque haya caducado; si dos peticiones lo intentan
    a la vez, `os.replace` solo deja pasar a una."""
    if not RE_NONCE.fullmatch(nonce or ""):
        return False
    carpeta = estado or ESTADO
    barrer_enlaces(carpeta)
    origen = carpeta / f"enlace-{nonce}"
    propio = carpeta / f"canjeado-{secrets.token_hex(8)}"
    try:
        with _candado_canje:
            os.replace(origen, propio)
    except OSError:
        return False
    try:
        caduca = int(propio.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        caduca = 0
    finally:
        try:
            propio.unlink()
        except OSError:
            pass
    return time.time() <= caduca


SECRETO_ACCESO = leer_secreto_acceso() or secrets.token_urlsafe(32)

CONFIG_INICIAL = {
    "claude_modelo": "",         # vacío = el modelo por defecto de tu cuenta
    "claude_esfuerzo": "",       # low / medium / high / xhigh / max  (vacío = el de tu cuenta)
    "gemini_modelo": "",
    "codex_modelo": "",          # vacío = el modelo por defecto de tu cuenta en ~/.codex/config.toml
    "codex_esfuerzo": "",        # low / medium / high / xhigh / max / ultra  (vacío = el del modelo)
    "claude_puede_editar": True, # True = Claude crea/edita archivos sin preguntarte
    "gemini_puede_editar": False, # True = Gemini puede editar Y ejecutar comandos sin sandbox
    "codex_puede_editar": True,  # True = Codex crea/edita archivos en el trabajo (--sandbox workspace-write)
    "deepseek_modelo": "",       # vacío = deepseek-v4-pro
    "deepseek_esfuerzo": "",     # none / low / high / max  (vacío = high; none = sin razonamiento). Solo texto: no edita archivos
    "aistudio_modelo": "",       # vacío = gemini/gemini-3.1-flash-lite (500 peticiones/día gratis). Solo texto
    "aistudio_esfuerzo": "",     # vacío = no se envía; none / minimal / low. Solo texto: no edita archivos
    "acceso_pc": False,          # True = las IAs con herramientas ven toda tu carpeta de usuario (~)
    "sin_permisos": False,       # True = ejecutan cualquier comando en tu PC sin preguntar (úsalo con cuidado)
    "windows_permitir_shell": False,   # solo Windows: con acceso_pc, las IAs NO ejecutan comandos salvo que lo actives (no hay sandbox del sistema)
    "recursos": recursos.PERFIL_DEFECTO,   # ligero / normal / sin_limites: cuánto se cuida la RAM y la CPU (ver recursos.py)
    "skills_fijas": [],          # nombres de skills activas en todos los mensajes (global, no por conversación)
    "skills_carpetas": {},       # carpetas virtuales {nombre_carpeta: [skill1, skill2]} para organizar el menú /
    "idioma_ias": "",            # "" = responden en el idioma en que les escribes; "en" = piden responder en inglés
    "mcp_permitidos": [],        # nombres de servidores MCP que Claude/Gemini pueden usar (vacío = ninguno). Se guarda en config.json; el aviso de Ajustes explica que la IA puede ver sus credenciales
    "ias_personalizadas": [],    # IAs que añade el usuario (cualquier CLI). Solo se cambian por /ias/* (ver registro_ias.py)
    "ias_inactivas": [],         # ids que no aparecen en «Quién responde» (integradas o personalizadas)
    "consentimiento_terceros": False,   # True = aceptas enviar el texto de la conversación a proveedores externos (OpenRouter/Google vía OmniRoute). Permiso POR SESIÓN: no se guarda en config.json (ver CLAVES_PERMISOS)
}
MAX_SKILLS_FIJAS = 8             # más haría el prompt largo y las skills se pisarían entre sí
MAX_CARPETAS_SKILLS = 30
MAX_NOMBRE_CARPETA_SKILL = 40
IDIOMAS_IAS = ("", "en")
MAX_MCP_PERMITIDOS = 10
RE_NOMBRE_MCP = re.compile(r"[A-Za-z0-9_.\-]{1,64}")

# Los permisos no se recuperan del disco, tampoco al reiniciar. Solo los ajustes
# de la sesión pueden cambiarlos. Esto evita escaladas editando config.json;
# no aísla procesos que ya tengan acceso amplio al programa o a la API local.
CLAVES_PERMISOS = frozenset(("claude_puede_editar", "gemini_puede_editar",
                            "codex_puede_editar", "acceso_pc", "sin_permisos",
                            "windows_permitir_shell", "consentimiento_terceros"))
PERMISOS_SESION = {k: CONFIG_INICIAL[k] for k in CLAVES_PERMISOS}
CLAVES_REGISTRO = frozenset(("ias_personalizadas", "ias_inactivas"))

# Uso acumulado + límites que informa Claude Code (no existen para agy ni codex). Se guarda en uso.json para
# sobrevivir a los reinicios. "tope" de Gemini es solo la referencia de la barra (editable a mano en uso.json).
ARCHIVO_USO = CARPETA / "uso.json"
TOPE_GEMINI_DEFECTO = 2_000_000
USO = {"claude": {"tokens": 0, "turnos": 0, "coste": 0.0, "cinco_h": None, "siete_d": None},
       "gemini": {"tokens": 0, "turnos": 0, "tope": TOPE_GEMINI_DEFECTO},
       "codex": {"tokens": 0, "turnos": 0},
       "deepseek": {"tokens": 0, "turnos": 0, "coste": 0.0},
       "aistudio": {"tokens": 0, "turnos": 0}}      # cuota gratuita: sin coste en dólares
candado_uso = threading.Lock()


def cargar_uso():
    """Recupera el uso guardado; descarta los límites de Claude cuya ventana ya se renovó."""
    try:
        datos = json.loads(ARCHIVO_USO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(datos, dict):
        return
    for ia in USO:
        guardado = datos.get(ia)
        if isinstance(guardado, dict):
            for k in USO[ia]:
                if k in guardado:
                    USO[ia][k] = guardado[k]
    ahora = time.time()
    for k in ("cinco_h", "siete_d"):
        v = USO["claude"].get(k)
        if not isinstance(v, dict) or (v.get("reinicia") or 0) < ahora:
            USO["claude"][k] = None
    tope = USO["gemini"].get("tope")
    if not isinstance(tope, (int, float)) or tope <= 0:
        USO["gemini"]["tope"] = TOPE_GEMINI_DEFECTO


def guardar_uso():
    """Escribe uso.json (con candado_uso tomado). Un fallo de disco no debe romper el chat."""
    try:
        _escribir_privado_atomico(ARCHIVO_USO, json.dumps(USO, indent=2))
    except OSError:
        pass


def sumar_uso(ia, tokens, coste=0.0):
    with candado_uso:
        u = USO[ia]
        u["tokens"] += int(tokens or 0)
        u["turnos"] += 1
        if "coste" in u:
            u["coste"] += float(coste or 0)
        guardar_uso()
        return dict(u)


cargar_uso()


HOME = Path.home()
# DeepSeek: tercer colega, solo texto (sin herramientas). La clave vive FUERA de la carpeta del proyecto,
# en un archivo que solo lee el usuario: nunca va en config.json, ni en el historial, ni se manda a la página.
ARCHIVO_CLAVE_DEEPSEEK = HOME / ".config" / "parley" / "deepseek.key"


def migrar_config_vieja():
    """Antes la app se llamaba «SupremacyChat»: si existe su carpeta de configuración y la nueva no,
    la renombra para no perder la clave. Es compatibilidad a propósito: no borrar el nombre viejo."""
    vieja = HOME / ".config" / "supremacychat"
    nueva = ARCHIVO_CLAVE_DEEPSEEK.parent
    try:
        if vieja.is_dir() and not nueva.exists():
            vieja.rename(nueva)
    except OSError:
        pass


migrar_config_vieja()
# Sustituto de DeepSeek: OmniRoute local (API compatible con OpenAI) enrutando a OpenRouter free.
# Localmente no pide clave; si existe deepseek.key, se envía igualmente.
DEEPSEEK_URL = "http://127.0.0.1:20128/v1"
MODELO_DEEPSEEK = "openrouter/openrouter/free"
# Gemini AI Studio (proveedor «gemini» de OmniRoute, con una API key gratuita): cuarto colega, también solo texto.
MODELO_AISTUDIO = "gemini/gemini-3.1-flash-lite"
NOMBRE_OPENROUTER = "OpenRouter free"
NOMBRE_AISTUDIO = "Gemini AI Studio"
SOLO_TEXTO = (NOMBRE_OPENROUTER, NOMBRE_AISTUDIO)     # colegas sin herramientas: no ven archivos ni skills ni imágenes
_HERRAMIENTAS_ESCRITURA_CLAUDE = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})
_HERRAMIENTAS_LECTURA_CLAUDE = frozenset({
    "Read", "Glob", "Grep", "LS", "WebFetch", "WebSearch", "Skill", "TodoRead", "TodoWrite", "AskUserQuestion",
})
_HERRAMIENTAS_ESCRITURA_GEMINI = frozenset({"write_file", "edit_file"})
_HERRAMIENTAS_LECTURA_GEMINI = frozenset({
    "read_file", "search_web", "list_resources", "read_resource", "update_steps", "ask_question",
    "batch_search", "read_slices", "quick_outline",
})
SIN_DATOS_DEEPSEEK = 120     # segundos sin recibir ni un byte (ni siquiera «keep-alive») antes de darla por colgada
CARPETAS_SKILLS = [p for p in (HOME / ".claude" / "skills", HOME / ".claude" / "plugins") if p.exists()]


def leer_cabecera(archivo):
    """Lee name y description del frontmatter de un SKILL.md (también descripciones en varias líneas)."""
    datos = {}
    try:
        texto = archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return datos
    if not texto.startswith("---"):
        return datos
    lineas = texto.split("---", 2)[1].splitlines()
    clave = None
    for linea in lineas:
        m = re.match(r"^(\w[\w-]*):\s*(.*)$", linea)
        if m:
            clave, valor = m.group(1), m.group(2).strip()
            datos[clave] = "" if valor in (">", "|", ">-", "|-") else valor.strip("\"'")
        elif clave and linea.startswith((" ", "\t")):
            datos[clave] = (datos[clave] + " " + linea.strip()).strip()
    return datos


def leer_skills():
    """Skills de Claude con su descripción (para el menú / y para Gemini)."""
    skills = {}
    for carpeta in CARPETAS_SKILLS:
        for archivo in carpeta.rglob("SKILL.md"):
            cab = leer_cabecera(archivo)
            nombre = cab.get("name") or archivo.parent.name
            descripcion = cab.get("description", "")
            if len(descripcion) > 600:
                descripcion = descripcion[:597].rsplit(" ", 1)[0] + "…"
            origen = "plugin" if "plugins" in archivo.parts else "personal"
            skills.setdefault(nombre, {"nombre": nombre, "descripcion": descripcion, "ruta": str(archivo),
                                       "origen": origen})
    return sorted(skills.values(), key=lambda s: s["nombre"].lower())


INFO_SKILLS = leer_skills()
SKILLS = [s["nombre"] for s in INFO_SKILLS]


def buscar_skill(nombre):
    """Encuentra la skill que el usuario escribió con /nombre (tolera prefijos y erratas)."""
    nombre = nombre.lower().split(":")[-1]
    for s in INFO_SKILLS:
        if s["nombre"].lower().split(":")[-1] == nombre:
            return s
    parecidas = difflib.get_close_matches(nombre, [s["nombre"].lower() for s in INFO_SKILLS], n=1, cutoff=0.8)
    return next((s for s in INFO_SKILLS if s["nombre"].lower() == parecidas[0]), None) if parecidas else None

RE_SLASH = re.compile(r"(?:^|\s)/([\w:.\-]+)")


def skills_en(texto):
    """Todas las /skills escritas en cualquier parte del mensaje (sin repetir)."""
    vistas = []
    for nombre in RE_SLASH.findall(texto or ""):
        s = buscar_skill(nombre)
        if s and s not in vistas:
            vistas.append(s)
    return vistas


candado = threading.Lock()   # protege las conversaciones en memoria y config.json (se suelta enseguida)


# ---------- conversaciones (como /resume de Claude Code) ----------
# Cada conversación se guarda en conversaciones/<id>.json junto a servidor.py (las IAs no escriben ahí).
# No hay una «conversación actual» del servidor: cada ventana del navegador manda el id de la suya en
# cada petición. Así dos ventanas abiertas a la vez no se mezclan nunca (antes compartían una sola).
conversaciones = {}          # id -> {"id", "creada", "mensajes": [...]}: las que se han usado desde que arrancó
turnos = {}                  # id -> Lock: una IA a la vez en cada conversación (puede durar minutos)
# Proceso de la IA que responde en cada conversación, para poder pararla desde su ventana.
en_marcha = {}               # id -> {"proc": Popen | None, "detenido": bool}
candado_proc = threading.Lock()
rondas = {}                  # id -> Ronda (la última de cada conversación)
candado_rondas = threading.Lock()
# Mejor de N: carpeta de trabajo del turno en curso (el espacio aislado de esa IA). Es por hilo, así que
# las demás conversaciones siguen trabajando en TRABAJO.
_TRABAJO_TURNO = contextvars.ContextVar("trabajo_turno", default=None)
mejores = {}                 # id -> {"conv", "proyecto", "espacios": {ia: Espacio}, "mensajes": {ia: índice}}
candado_mejores = threading.Lock()


# Espacios Git: el registro del espacio de la conversación del turno en curso (para el prompt y el sandbox).
_ESPACIO_GIT = contextvars.ContextVar("espacio_git", default=None)
candado_espacios = threading.Lock()
_registro_espacios = None


def registro_espacios():
    global _registro_espacios
    with candado_espacios:
        if _registro_espacios is None:
            _registro_espacios = espacios_git.Registro(ESTADO / "espacios-git.json")
        return _registro_espacios


def espacio_de(conv_id):
    reg = registro_espacios()
    with candado_espacios:
        rec = reg.datos.get(str(conv_id))
        return dict(rec) if rec else None


def trabajo_turno():
    return _TRABAJO_TURNO.get() or TRABAJO
RE_ID_CONVERSACION = re.compile(r"^\d{10,15}$")
_candado_indice = threading.Lock()
_candado_actualizar = threading.Lock()
_candado_revertir = threading.Lock()
_indice_carpeta = None
_indice_convs = {}   # id -> ((mtime_ns, size), resumen | None)
# Datos de una conversación que hay que conservar al guardarla (proyecto y de dónde se importó).
EXTRA = ("proyecto", "importada_de", "titulo_fijo", "importada_huella", "skills_fijas", "oculta")   # titulo_fijo: el nombre que tenía en claude.ai
_IDS = itertools.count(int(time.time() * 1000))


class ConversacionDesconocida(Exception):
    pass


def carpeta_conversaciones():
    # CHAT_IAS_CONVERSACIONES: sobre todo para las pruebas, que no escriban en el historial real.
    otra = os.environ.get("CHAT_IAS_CONVERSACIONES")
    return Path(otra) if otra else CARPETA / "conversaciones"


def titulo_de(mensajes):
    primero = next((m for m in mensajes if m.get("autor") == "Tú" and (m.get("texto") or "").strip()), None)
    if not primero:
        return "(solo adjuntos)" if mensajes else "(vacía)"
    linea = " ".join(primero["texto"].split())
    return linea if len(linea) <= 70 else linea[:69] + "…"


def nueva_conversacion():
    """Crea una conversación vacía con id único (con candado tomado). Se escribe al disco con su primer mensaje."""
    while True:
        id_ = str(next(_IDS))
        if id_ not in conversaciones and not (carpeta_conversaciones() / f"{id_}.json").exists():
            break
    conversaciones[id_] = {"id": id_, "creada": time.time(), "mensajes": []}
    return conversaciones[id_]


def obtener(id_):
    """La conversación con ese id (con candado tomado), leída del disco si hace falta.
    Lanza ConversacionDesconocida si no existe o se borró."""
    id_ = str(id_ or "")
    if id_ in conversaciones:
        return conversaciones[id_]
    datos = leer_conversacion(id_)
    if not datos:
        raise ConversacionDesconocida(id_)
    conversaciones[id_] = {"id": id_, "creada": datos.get("creada") or time.time(), "mensajes": datos["mensajes"],
                           **{k: datos[k] for k in EXTRA if datos.get(k)}}
    return conversaciones[id_]


def _resumen_conversacion(id_, datos):
    """Resumen de una conversación para el listado, o None si está vacía/dañada."""
    if not datos or not datos.get("mensajes") or datos.get("oculta"):   # «oculta»: la de una función interna (Estudio)
        return None
    return {
        "id": id_,
        "titulo": datos.get("titulo") or titulo_de(datos["mensajes"]),
        "actualizada": datos.get("actualizada") or 0,
        "mensajes": len(datos["mensajes"]),
        "proyecto": str(datos.get("proyecto") or ""),
    }


def _actualizar_indice_conv(carpeta, id_, ruta, datos):
    """Actualiza el índice en memoria tras guardar una conversación en disco."""
    global _indice_carpeta
    if not RE_ID_CONVERSACION.match(str(id_)):
        return
    try:
        st = ruta.stat()
    except OSError:
        return
    firma = (st.st_mtime_ns, st.st_size)
    resumen = _resumen_conversacion(id_, datos)
    clave_carpeta = str(carpeta)
    with _candado_indice:
        if _indice_carpeta != clave_carpeta:
            _indice_convs.clear()
            _indice_carpeta = clave_carpeta
        _indice_convs[id_] = (firma, resumen)


def _eliminar_indice_conv(carpeta, id_):
    """Elimina una conversación del índice en memoria tras borrarla del disco."""
    clave_carpeta = str(carpeta)
    with _candado_indice:
        if _indice_carpeta == clave_carpeta:
            _indice_convs.pop(id_, None)


def guardar(conv, tocar=True):
    """Escribe la conversación en disco (con candado tomado). Un fallo de disco se comunica al llamador.
    tocar=False conserva la fecha de última actividad (p. ej. al moverla de proyecto)."""
    if not conv["mensajes"]:
        return
    try:
        destino = carpeta_conversaciones()
        _carpeta_privada(destino)
        actualizada = time.time()
        if not tocar:
            antes = leer_conversacion(conv["id"]) or {}
            actualizada = antes.get("actualizada") or actualizada
        datos = {"id": conv["id"], "titulo": conv.get("titulo_fijo") or titulo_de(conv["mensajes"]),
                 "creada": conv["creada"], "actualizada": actualizada, "mensajes": conv["mensajes"],
                 **{k: conv[k] for k in EXTRA if conv.get(k)}}
        ruta = destino / f"{conv['id']}.json"
        _escribir_privado_atomico(ruta, json.dumps(datos, ensure_ascii=False))
        _actualizar_indice_conv(destino, conv["id"], ruta, datos)
    except OSError as e:
        raise ErrorPeticion(500, f"No pude guardar la conversación: {e}") from e


def exportar_conversacion(conv, formato):
    """{"nombre", "contenido"} para descargar una conversación como Markdown o JSON (sin tocar el disco)."""
    titulo = conv.get("titulo_fijo") or titulo_de(conv["mensajes"])
    base = re.sub(r"[^\w\-]+", "-", titulo, flags=re.UNICODE).strip("-")[:50] or "conversacion"
    if formato == "json":
        datos = {"id": conv["id"], "titulo": titulo, "creada": conv.get("creada"),
                 "proyecto": conv.get("proyecto", ""), "mensajes": conv["mensajes"]}
        return {"nombre": f"{base}.json", "contenido": json.dumps(datos, ensure_ascii=False, indent=2)}
    lineas = [f"# {titulo}", ""]
    if conv.get("proyecto"):
        lineas += [f"Proyecto: {conv['proyecto']}", ""]
    if conv.get("creada"):
        lineas += [f"Creada: {time.strftime('%Y-%m-%d %H:%M', time.localtime(conv['creada']))}", ""]
    for m in conv["mensajes"]:
        lineas += [f"## {m['autor']}", "", m["texto"].strip()]
        adjuntos = list(m.get("imagenes") or []) + list(m.get("archivos") or [])
        if adjuntos:
            lineas += ["", "Adjuntos: " + ", ".join(f"`{a}`" for a in adjuntos)]
        lineas.append("")
    return {"nombre": f"{base}.md", "contenido": "\n".join(lineas).rstrip() + "\n"}


def exportar_todas(formato, ids):
    """Une varias conversaciones en un solo archivo (md o json). `ids` ya viene validado y ordenado."""
    convs = []
    for id_ in ids:
        try:
            conv = obtener(id_)
        except ConversacionDesconocida:
            continue
        if conv["mensajes"]:
            convs.append({**conv, "mensajes": list(conv["mensajes"])})
    if not convs:
        raise ErrorPeticion(404, "No hay conversaciones con mensajes para exportar.")
    sello = time.strftime("%Y%m%d")
    if formato == "json":
        datos = [json.loads(exportar_conversacion(c, "json")["contenido"]) for c in convs]
        return {"nombre": f"parley-conversaciones-{sello}.json",
                "contenido": json.dumps(datos, ensure_ascii=False, indent=2), "total": len(convs)}
    partes = [exportar_conversacion(c, "md")["contenido"].rstrip() for c in convs]
    return {"nombre": f"parley-conversaciones-{sello}.md",
            "contenido": "\n\n---\n\n".join(partes) + "\n", "total": len(convs)}


def contexto_para_llevar(conv, ia=""):
    """Prepara «llevar este chat a otra IA»: guarda la transcripción COMPLETA como adjunto y devuelve
    {"adjunto", "tamano", "texto", "recortado"}. `texto` es el primer mensaje del chat nuevo: la intro más el
    tramo reciente (hasta MAX_TRAMO_LLEVADO) y, si hubo recorte, la ruta del archivo con todo."""
    completo = exportar_conversacion(conv, "md")
    base = re.sub(r"[^\w\-]", "_", Path(completo["nombre"]).stem)[:60] or "conversacion"
    nombre = f"{next(_IDS)}_contexto_{base}.md"
    _carpeta_privada(ADJUNTOS)
    ruta = ADJUNTOS / nombre
    _escribir_privado_atomico(ruta, completo["contenido"])
    lineas = [f"[{m['autor']}]: {m['texto'].strip()}" for m in conv["mensajes"]]
    reciente = recortar_historial(lineas, MAX_TRAMO_LLEVADO)
    recortado = len("\n\n".join(lineas)) > MAX_TRAMO_LLEVADO
    nombres_ia = {**{k: v for k, v in NOMBRES_IA.items()}, "deepseek": "OpenRouter",
                  **{d["id"]: d["nombre"] for d in registro_ias.todas(leer_config()) if not d["integrada"]}}
    destino = (" con todas las IAs activas" if ia == "todos" else
               f" con {nombres_ia[ia]}" if ia in nombres_ia else "")
    intro = f"Continúo{destino} una conversación que empecé en otro chat de Parley."
    if sin_herramientas(ia):   # solo texto: no pueden abrir el .md
        if recortado:
            intro += " Abajo va solo el tramo más reciente."
    else:                                # con «todos» también llega a IAs que sí abren archivos
        intro += f" La transcripción completa está adjunta ({nombre.split('_', 1)[1]})."
        if recortado:
            intro += " Abajo va solo el tramo más reciente; lee el archivo si necesitas lo anterior."
    return {"adjunto": nombre, "tamano": ruta.stat().st_size,
            "recortado": recortado, "texto": f"{intro}\n\n{reciente}\n\n---\nContinúa desde aquí: "}


RE_CONTEXTO = re.compile(r"[0-9]+_contexto_[\w-]+\.md\Z")
EDAD_CONTEXTO_HUERFANO = 24 * 60 * 60


def _contextos_referenciados():
    """Nombres usados por mensajes guardados. Un historial ilegible impide borrar por precaución."""
    usados = set()
    carpeta = carpeta_conversaciones()
    if not carpeta.exists():
        return usados
    for ruta in carpeta.glob("*.json"):
        if ruta.is_symlink():
            raise OSError(f"Historial enlazado: {ruta}")
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        for mensaje in datos.get("mensajes", []):
            if not isinstance(mensaje, dict):
                continue
            for nombre in (*mensaje.get("imagenes", []), *mensaje.get("archivos", [])):
                if isinstance(nombre, str) and RE_CONTEXTO.fullmatch(nombre):
                    usados.add(nombre)
            # También protege historiales antiguos que mencionan el nombre solo en el texto.
            texto = mensaje.get("texto", "")
            if isinstance(texto, str):
                usados.update(RE_CONTEXTO_EN_TEXTO.findall(texto))
    return usados


RE_CONTEXTO_EN_TEXTO = re.compile(r"(?<![\w-])([0-9]+_contexto_[\w-]+\.md)(?![\w.-])")


def limpiar_contextos_huerfanos(ahora=None):
    """Borra solo transcripciones no referenciadas de más de 24 h, sin seguir enlaces."""
    if ADJUNTOS.is_symlink() or not ADJUNTOS.is_dir():
        return 0
    limite = (time.time() if ahora is None else ahora) - EDAD_CONTEXTO_HUERFANO
    with candado:
        usados = _contextos_referenciados()
        borrados = 0
        with os.scandir(ADJUNTOS) as entradas:
            for entrada in entradas:
                if not RE_CONTEXTO.fullmatch(entrada.name) or not entrada.is_file(follow_symlinks=False):
                    continue
                if entrada.stat(follow_symlinks=False).st_mtime >= limite or entrada.name in usados:
                    continue
                (ADJUNTOS / entrada.name).unlink()
                borrados += 1
        return borrados


def _limpiar_contextos_periodicamente():
    while True:
        time.sleep(60 * 60)
        try:
            limpiar_contextos_huerfanos()
        except (OSError, ValueError, TypeError) as e:
            print(f"Aviso: no pude limpiar contextos huérfanos: {e}", file=sys.stderr)


def turno_de(id_):
    with candado:
        return turnos.setdefault(id_, threading.Lock())


def respondiendo():
    """Ids de las conversaciones donde ahora mismo responde una IA."""
    with candado:
        return sorted({id_.partition("#")[0] for id_, t in turnos.items() if t.locked()})


def tareas_en_marcha():
    """Para /tareas: qué IA responde en cada conversación, desde cuándo y si lleva rato sin señales."""
    ahora = time.monotonic()
    with candado_proc:
        vivas = [(id_.partition("#")[0], dict(m)) for id_, m in en_marcha.items()]
    titulos = {c.get("id"): c.get("titulo") for c in listar_conversaciones()} if vivas else {}
    res = []
    for id_, m in vivas:
        ia = m.get("ia")
        vigia = m.get("vigia")
        res.append({"conv": id_, "titulo": titulos.get(id_) or "", "ia": ia, "nombre": nombre_ia(ia) or ia,
                    "segundos": round(ahora - m.get("t_inicio", ahora), 1),
                    "silencio_s": int(ahora - vigia.ultima) if vigia else 0,
                    "lanzada": m.get("proc") is not None, "detenida": bool(m.get("detenido"))})
    return res


def parar(id_):
    """Corta a la IA que responde en esa conversación (y a los comandos que haya lanzado). Devuelve si había una."""
    ronda = ronda_de(id_)
    en_ronda = bool(ronda and not ronda.terminada)
    if en_ronda:
        ronda.parar = True      # no empieza ningún turno más
    clave = str(id_ or "")
    with candado_proc:
        # Una ronda de Colmena tiene varias IAs a la vez en la misma conversación: sus claves son «id#subtarea».
        marchas = [m for k, m in en_marcha.items() if k == clave or k.startswith(clave + "#")]
        a_matar, a_cortar = [], []
        for marcha in marchas:
            proc, cortar = marcha["proc"], marcha.get("cortar")   # IAs sin proceso (DeepSeek): cierra su conexión
            marcha["detenido"] = True    # entre reintentos no hay proceso ni conexión: basta marcarlo para cortar la espera
            if proc and proc.poll() is None:
                a_matar.append(proc)
            elif cortar:
                a_cortar.append(cortar)
        if not marchas:
            return en_ronda
    for proc in a_matar:
        matar(proc)
    for cortar in a_cortar:
        cortar()
    return True


def pid_grupo_seguro(proc):
    """Evita killpg(0/1/-1), coerciones de mocks y señales a nuestro grupo."""
    pid = getattr(proc, "pid", None)
    if type(pid) is not int or pid <= 1 or pid == os.getpid():
        return None
    if not hasattr(os, "killpg") or pid == os.getpgrp():
        return None
    return pid


ESPERA_DETENER = 0.8   # segundos entre SIGTERM y SIGKILL: ⏹ tiene que cortar en menos de 2 s


def matar(proc):
    """Termina el árbol entero del proceso en Windows (Job Object / taskkill) y POSIX (grupo de procesos)."""
    if proc is None:
        return
    if procesos.es_windows():
        procesos.matar_arbol(proc, espera=ESPERA_DETENER, bloqueante=False, es_windows=True)
        return
    if pid_grupo_seguro(proc) is None:
        return
    procesos.matar_arbol(proc, espera=ESPERA_DETENER, bloqueante=False, es_windows=False)


def parar_todas_las_ias():
    """Ninguna IA en marcha debe quedar viva al apagar o reiniciar: van en su propio grupo o Job Object."""
    with candado_proc:
        procesos_vivos = [m["proc"] for m in en_marcha.values() if m["proc"] and m["proc"].poll() is None]
    win = procesos.es_windows()
    for proc in procesos_vivos:
        if not win and pid_grupo_seguro(proc) is None:
            continue
        procesos.matar_arbol(proc, espera=1.5, bloqueante=True, es_windows=win)


def cortar_al_salir(*_):
    """Al apagar el servidor (detener o Ctrl+C)."""
    parar_todas_las_ias()
    os._exit(0)


def reiniciar_servidor():
    """Tras actualizar: para a las IAs y vuelve a ejecutar este mismo programa en el mismo puerto.

    En Linux/macOS execv conserva el pid. En Windows execv crearía un hijo con otro pid mientras el
    proceso viejo aún tiene el puerto: aquí se lanza el relevo (que espera a que el puerto quede libre
    y reescribe servidor.pid) y este proceso sale, liberando el socket.
    """
    parar_todas_las_ias()
    if not procesos.es_windows():
        os.execv(sys.executable, [sys.executable, str(CARPETA / "servidor.py")])
        return
    # Sin consola (DETACHED_PROCESS) un stdout/stderr heredado puede ser inválido: se redirigen al
    # mismo servidor.log que usa el arranque normal, o a DEVNULL si no se puede abrir.
    try:
        ESTADO.mkdir(parents=True, exist_ok=True)
        salida = open(ESTADO / "servidor.log", "ab")
    except OSError:
        salida = subprocess.DEVNULL
    try:
        subprocess.Popen(
            [sys.executable, str(CARPETA / "servidor.py")],
            cwd=str(CARPETA), env={**os.environ, "PARLEY_REINICIO": "1"}, stdin=subprocess.DEVNULL,
            stdout=salida, stderr=subprocess.STDOUT if salida is not subprocess.DEVNULL else subprocess.DEVNULL,
            **procesos.kwargs_subproceso(extra_flags=procesos.DETACHED_PROCESS),
        )
    finally:
        if salida is not subprocess.DEVNULL:
            salida.close()
    os._exit(0)


def abrir_servidor_http(reintentos_s=0.0):
    """Abre el socket. Tras un reinicio en Windows el puerto tarda un instante en liberarse: se reintenta."""
    limite = time.monotonic() + reintentos_s
    while True:
        try:
            return ThreadingHTTPServer(("127.0.0.1", PUERTO), Manejador)
        except OSError:
            if time.monotonic() >= limite:
                raise
            time.sleep(0.2)


def leer_conversacion(id_):
    """Devuelve el dict guardado o None si no existe o está dañado."""
    if not RE_ID_CONVERSACION.match(str(id_)):
        return None
    try:
        datos = json.loads((carpeta_conversaciones() / f"{id_}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(datos, dict) or not isinstance(datos.get("mensajes"), list):
        return None
    datos["mensajes"] = [m for m in datos["mensajes"]
                         if isinstance(m, dict) and isinstance(m.get("autor"), str) and isinstance(m.get("texto"), str)]
    return datos


def listar_conversaciones():
    """Resumen de las conversaciones guardadas, la más reciente primero."""
    global _indice_carpeta
    carpeta = carpeta_conversaciones()
    actuales = {}
    try:
        with os.scandir(carpeta) as entradas:
            for entrada in entradas:
                nombre = entrada.name
                if not nombre.endswith(".json"):
                    continue
                id_ = nombre[:-5]
                if not RE_ID_CONVERSACION.match(id_):
                    continue
                try:
                    if not entrada.is_file():
                        continue
                    st = entrada.stat()
                except OSError:
                    continue
                actuales[id_] = (st.st_mtime_ns, st.st_size)
    except OSError:
        actuales = {}

    clave_carpeta = str(carpeta)
    resumenes = []
    pendientes = []
    with _candado_indice:
        if _indice_carpeta != clave_carpeta:
            _indice_convs.clear()
            _indice_carpeta = clave_carpeta
        for id_obsoleto in [k for k in _indice_convs if k not in actuales]:
            del _indice_convs[id_obsoleto]
        for id_, firma in actuales.items():
            cacheado = _indice_convs.get(id_)
            if cacheado is not None and cacheado[0] == firma:
                if cacheado[1] is not None:
                    resumenes.append(cacheado[1])
            else:
                pendientes.append((id_, firma, cacheado))

    for id_, firma, previo in pendientes:
        resumen = _resumen_conversacion(id_, leer_conversacion(id_))
        with _candado_indice:
            if _indice_carpeta == clave_carpeta and _indice_convs.get(id_) is previo:
                _indice_convs[id_] = (firma, resumen)
        if resumen is not None:
            resumenes.append(resumen)

    activas = set(respondiendo())
    lista = [{**r, "respondiendo": r["id"] in activas} for r in resumenes]
    lista.sort(key=lambda c: c["actualizada"], reverse=True)
    return lista


# ---------- utilidades ----------

def buscar(nombre):
    """Busca una CLI en PATH y carpetas habituales de usuario (Linux y Windows; prefiere .exe en Windows)."""
    return procesos.buscar_ejecutable(nombre)


CLAUDE = buscar("claude")
AGY = buscar("agy")
CODEX = buscar("codex")


def refrescar_binarios():
    global CLAUDE, AGY, CODEX
    procesos.refrescar_path_windows()
    CLAUDE = buscar("claude")
    AGY = buscar("agy")
    CODEX = buscar("codex")


def leer_config():
    config = {
        k: (list(x) if isinstance(x, list)
            else ({c: list(v) for c, v in x.items()} if isinstance(x, dict) else x))
        for k, x in CONFIG_INICIAL.items()
    }   # sin compartir listas ni diccionarios
    try:
        datos = json.loads(ARCHIVO_CONFIG.read_text(encoding="utf-8"))
        if isinstance(datos, dict):
            if isinstance(datos.get("skills_carpetas"), dict) and all(
                isinstance(v, list) and all(isinstance(s, str) for s in v)
                for v in datos["skills_carpetas"].values()
            ):
                datos["skills_carpetas"] = {
                    c: [s for s in v if s in SKILLS]
                    for c, v in datos["skills_carpetas"].items()
                }
            config.update({k: v for k, v in datos.items()
                           if k in CONFIG_INICIAL and k not in CLAVES_PERMISOS
                           and validar_config({k: v}) is None})
    except (OSError, ValueError):
        pass
    config.update(PERMISOS_SESION)
    return config


ESFUERZOS_VALIDOS = ("", "low", "medium", "high", "xhigh", "max")
ESFUERZOS_CODEX = ("", "low", "medium", "high", "xhigh", "max", "ultra")
ESFUERZOS_DEEPSEEK = ("", "none", "low", "high", "max")
ESFUERZOS_AISTUDIO = ("", "none", "minimal", "low")
# IDs de modelo: letras, números y . _ - : / [ ]  (y nunca empiezan por "-", que agy/claude leerían como opción)
RE_MODELO = re.compile(r"^(?:[\w.:/\[\]][\w.\-:/\[\]]{0,99})?$")


# Filtro de secretos: lo que se manda a proveedores externos (solo texto) pasa por aquí.
# Cubre formatos de clave conocidos; no es una garantía de que no se cuele nada.
SECRETO_OCULTO = "[SECRETO OCULTADO]"
RE_SECRETOS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),   # claves privadas (multilínea)
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),                 # OpenAI, Anthropic (sk-ant-), OpenRouter (sk-or-v1-)
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}"),                 # Google
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36}"),             # tokens de GitHub
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}"),                      # AWS
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),          # Slack
    re.compile(r"(?i:\bBearer)[ \t]+[A-Za-z0-9._~+/=-]{20,}"),     # cabeceras Authorization (sin cruzar líneas)
)


def redactar_secretos(texto, extra=()):
    """Sustituye por [SECRETO OCULTADO] los patrones de claves y tokens conocidos y, además, los valores
    exactos de `extra` (secretos sin prefijo reconocible); se ignoran los vacíos y los de menos de 8 caracteres."""
    for valor in extra:
        if valor and len(valor) >= 8:
            texto = texto.replace(valor, SECRETO_OCULTO)
    for patron in RE_SECRETOS:
        texto = patron.sub(SECRETO_OCULTO, texto)
    return texto


class PermisoRetirado(Exception):
    """El usuario retiró el consentimiento mientras se preparaba el envío a un proveedor externo."""


MENSAJE_PERMISO_RETIRADO = "Permiso retirado: no se envió la conversación a un proveedor externo."


def validar_config(nueva):
    """Devuelve un texto con el problema, o None si todo está bien."""
    if not isinstance(nueva, dict):
        return "Se esperaba un objeto JSON."
    for clave, valor in nueva.items():
        if clave not in CONFIG_INICIAL:
            continue
        if clave in CLAVES_REGISTRO:     # se ignoran aquí (la interfaz manda la config entera): solo cambian por /ias/*
            continue
        if clave == "skills_fijas":
            if (not isinstance(valor, list) or not all(isinstance(x, str) for x in valor)
                    or len(set(valor)) != len(valor)):
                return "«skills_fijas» tiene que ser una lista de nombres sin repetir."
            if len(valor) > MAX_SKILLS_FIJAS:
                return f"Puedes fijar como máximo {MAX_SKILLS_FIJAS} skills."
            desconocidas = [x for x in valor if x not in SKILLS]
            if desconocidas:
                return f"Skill desconocida: {desconocidas[0]!r}."
            continue
        if clave == "mcp_permitidos":
            if (not isinstance(valor, list) or not all(isinstance(x, str) and RE_NOMBRE_MCP.fullmatch(x) for x in valor)
                    or len(set(valor)) != len(valor)):
                return "«mcp_permitidos» tiene que ser una lista de nombres de MCP sin repetir."
            if len(valor) > MAX_MCP_PERMITIDOS:
                return f"Puedes permitir como máximo {MAX_MCP_PERMITIDOS} servidores MCP."
            continue
        if clave == "skills_carpetas":
            if not isinstance(valor, dict):
                return "«skills_carpetas» tiene que ser un objeto JSON."
            if len(valor) > MAX_CARPETAS_SKILLS:
                return f"Puedes crear como máximo {MAX_CARPETAS_SKILLS} carpetas de skills."
            nombres_vistos = set()
            skills_vistas = set()
            for nombre, lista in valor.items():
                if not isinstance(nombre, str) or nombre != nombre.strip() or not (1 <= len(nombre) <= MAX_NOMBRE_CARPETA_SKILL):
                    return f"El nombre de la carpeta debe tener entre 1 y {MAX_NOMBRE_CARPETA_SKILL} caracteres sin espacios extremos."
                if any(ord(ch) < 32 for ch in nombre):
                    return "El nombre de la carpeta contiene caracteres no válidos."
                clave_nombre = nombre.casefold()
                if clave_nombre in nombres_vistos:
                    return f"Ya existe una carpeta llamada «{nombre}»."
                nombres_vistos.add(clave_nombre)
                if not isinstance(lista, list) or not all(isinstance(x, str) for x in lista):
                    return f"La carpeta «{nombre}» tiene que contener una lista de nombres de skills."
                for skill in lista:
                    if skill not in SKILLS:
                        return f"Skill desconocida en «{nombre}»: {skill!r}."
                    if skill in skills_vistas:
                        return f"La skill «{skill}» no puede repetirse en las carpetas."
                    skills_vistas.add(skill)
            continue
        if isinstance(CONFIG_INICIAL[clave], bool):
            if not isinstance(valor, bool):
                return f"«{clave}» tiene que ser true o false."
        elif not isinstance(valor, str):
            return f"«{clave}» tiene que ser texto."
        elif clave == "claude_esfuerzo" and valor not in ESFUERZOS_VALIDOS:
            return f"Esfuerzo desconocido: {valor!r}."
        elif clave == "codex_esfuerzo" and valor not in ESFUERZOS_CODEX:
            return f"Esfuerzo desconocido: {valor!r}."
        elif clave == "deepseek_esfuerzo" and valor not in ESFUERZOS_DEEPSEEK:
            return f"Esfuerzo desconocido: {valor!r}."
        elif clave == "recursos" and valor not in recursos.PERFILES_VALIDOS:
            return f"Perfil de recursos desconocido: {valor!r}."
        elif clave == "aistudio_esfuerzo" and valor not in ESFUERZOS_AISTUDIO:
            return f"Esfuerzo desconocido: {valor!r}."
        elif clave == "idioma_ias" and valor not in IDIOMAS_IAS:
            return f"Idioma desconocido: {valor!r}."
        elif clave.endswith("_modelo") and not RE_MODELO.match(valor):
            return f"ID de modelo no válido: {valor!r}."
    return None


def guardar_config(nueva):
    global PERMISOS_SESION
    problema = validar_config(nueva)
    if problema:
        raise ValueError(problema)
    with candado:
        config = leer_config()
        for clave in CONFIG_INICIAL:
            if clave in nueva and clave not in CLAVES_REGISTRO:
                config[clave] = nueva[clave]
        persistente = {k: v for k, v in config.items() if k not in CLAVES_PERMISOS}
        _escribir_privado_atomico(ARCHIVO_CONFIG, json.dumps(persistente, indent=2, ensure_ascii=False))
        PERMISOS_SESION = {k: config[k] for k in CLAVES_PERMISOS}
    return config


def leer_clave_deepseek():
    """La clave de DeepSeek, o "" si no hay (o no tiene pinta de clave: así no se cuela nada raro en la cabecera)."""
    try:
        clave = ARCHIVO_CLAVE_DEEPSEEK.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return clave if re.fullmatch(r"[\w.\-]{8,200}", clave) else ""


RESUMEN_COMPACTACION = "This session is being continued from a previous conversation"


def contexto_proyecto(proyecto):
    """Línea para el prompt si la conversación es de un proyecto (con sus instrucciones si se importaron)."""
    if not proyecto:
        return ""
    carpeta = TRABAJO / "proyectos-claude" / importar_web.limpio(proyecto, "proyecto")
    if carpeta.is_dir():
        return (f"Esta conversación es del proyecto «{proyecto}» (importado de claude.ai). Sus instrucciones y "
                f"documentos están en {carpeta}: léelos antes de responder si pueden servir.\n")
    return f"Esta conversación es del proyecto «{proyecto}».\n"


def recortar_historial(lineas, maximo=None):
    """Une los mensajes del historial sin pasar de `maximo` caracteres: se quedan los más recientes y siempre
    completos (nunca se corta uno por la mitad). Si el último solo ya no cabe, se conservan su principio y su
    final. Avisa de cuántos mensajes se dejaron fuera."""
    maximo = maximo or MAX_HISTORIAL
    separador = "\n\n"
    if len(separador.join(lineas)) <= maximo:
        return separador.join(lineas)
    aviso = "...({n} mensajes anteriores omitidos)...\n\n"
    reserva = len(aviso.format(n=len(lineas)))
    presupuesto = max(maximo - reserva, 0)
    elegidas, usado = [], 0
    for linea in reversed(lineas):
        coste = len(linea) + (len(separador) if elegidas else 0)
        if usado + coste > presupuesto:
            break
        elegidas.append(linea)
        usado += coste
    if not elegidas and lineas:     # el último mensaje es enorme: principio y final, con el hueco avisado
        ultima = lineas[-1]
        corte = " […recortado…] "
        mitad = max((presupuesto - len(corte)) // 2, 0)
        elegidas = [ultima[:mitad] + corte + ultima[len(ultima) - mitad:]]
    elegidas.reverse()
    omitidos = len(lineas) - len(elegidas)
    return (aviso.format(n=omitidos) if omitidos else "") + separador.join(elegidas)


# ---------- modos de trabajo ----------
# Un modo reparte ROLES entre las IAs de la ronda. «libre» = sin roles (como siempre).
MODOS = {
    "libre": "Cada IA responde a su manera",
    "auditado": "La última IA audita el trabajo con citas comprobadas",
    "orquestado": "La primera IA planifica y las demás ejecutan sus tareas por turno",
    "colmena": "La primera IA planifica y 2 o 3 constructores trabajan a la vez en tareas independientes",
    "delegado": "La primera IA coordina: reparte tareas a 1-3 ayudantes, que trabajan a la vez, y luego integra sus resultados",
    "revisar": "La primera hace el trabajo y las demás lo revisan (solo si hubo cambios)",
    "consejo": "Nadie edita: cada IA opina y la última resume y recomienda",
}
MODOS_ORQUESTADOS = ("orquestado", "auditado", "colmena", "delegado")   # los que reparten un plan JSON entre constructores
MODOS_PARALELOS = ("colmena", "delegado")                           # los que corren sus constructores a la vez
MAX_COLMENA = 3                                              # constructores a la vez (RAM y CPU del equipo)
hilos_colmena = threading.BoundedSemaphore(MAX_COLMENA)      # tope real, también con varias conversaciones a la vez
ROLES_SOLO_LECTURA = ("revisor", "consejero", "sintesis", "planificador", "auditor", "integrador")


def roles_de_modo(modo, ias, auditor=False):
    """Un rol por IA (None = sin rol). OpenRouter free y Gemini AI Studio no tienen herramientas: nunca son «ejecutor»."""
    if modo == "auditado" and len(ias) >= 3:
        return ["planificador"] + ["constructor"] * (len(ias) - 2) + ["auditor"]
    if modo == "delegado" and len(ias) >= 3:      # la lista ya trae al coordinador repetido al final (ver Ronda)
        return ["planificador"] + ["constructor"] * (len(ias) - 2) + ["integrador"]
    if modo == "colmena" and len(ias) >= 2:
        if auditor and len(ias) >= 3:
            return ["planificador"] + ["constructor"] * (len(ias) - 2) + ["auditor"]
        return ["planificador"] + ["constructor"] * (len(ias) - 1)
    if modo == "orquestado" and ias:
        return ["planificador"] + ["constructor"] * (len(ias) - 1)
    if modo == "revisar":
        if len(ias) < 2:
            return [None] * len(ias)
        roles = ["revisor"] * len(ias)
        if not sin_herramientas(ias[0]):
            roles[0] = "ejecutor"
        else:
            roles[0] = "consejero"
        return roles
    if modo == "consejo":
        roles = ["consejero"] * len(ias)
        if len(ias) > 1:
            roles[-1] = "sintesis"
        return roles
    return [None] * len(ias)


def texto_de_rol(rol, otros, solo_texto=False):
    otros = otros or "las otras IAs"
    if rol == "ejecutor":
        return ("MODO DE TRABAJO: tú ejecutas. Haz la tarea que pidió el usuario (puedes crear y editar archivos). "
                f"Al terminar di en pocas líneas qué cambiaste y en qué archivos, porque {otros} lo revisará después.\n")
    if rol == "revisor":
        if solo_texto:
            return ("MODO DE TRABAJO: eres el REVISOR (solo texto). Revisa lo que acaba de hacer o proponer el ejecutor "
                    "según la conversación y busca fallos reales (errores, casos sin cubrir, riesgos). Si está bien, "
                    "responde «✓ Sin objeciones» y una frase. Si hay fallos, lístalos concretos y propón el arreglo en texto.\n")
        return ("MODO DE TRABAJO: eres el REVISOR. No crees ni edites archivos ni ejecutes comandos de terminal. "
                "Revisa lo que acaba de hacer el ejecutor: lee los archivos que cambió con tus herramientas de lectura "
                "y busca fallos reales (errores, casos sin cubrir, riesgos). Si está bien, responde «✓ Sin objeciones» "
                "y una frase. Si hay fallos, lístalos concretos (archivo y qué pasa) y no los arregles tú: propón el arreglo en texto.\n")
    if rol == "consejero":
        if solo_texto:
            return ("MODO DE TRABAJO: consejo. En esta ronda nadie edita archivos. Razona y da tu opinión con motivos.\n")
        return ("MODO DE TRABAJO: consejo. En esta ronda nadie edita archivos ni ejecuta comandos de terminal. "
                "Razona y da tu opinión con motivos; puedes leer archivos si ayuda, pero no modifiques nada.\n")
    if rol == "sintesis":
        return ("MODO DE TRABAJO: consejo, y hablas la última. Nadie edita archivos ni ejecuta comandos de terminal en esta ronda. "
                "Resume en pocas líneas en qué coincidieron y en qué no, y da tu recomendación. Si queda un desacuerdo que importa, "
                "plantéaselo al usuario con una pregunta ❓.\n")
    return ""


def agentes_claude_instalados():
    """Nombres (en minúsculas) de los subagentes de usuario de Claude Code que existen en ~/.claude/agents/."""
    try:
        return {p.stem.lower() for p in (HOME / ".claude" / "agents").glob("*.md")}
    except OSError:
        return set()


def pauta_subagentes_claude(quien, config, rol=None):
    """Pauta para que Claude delegue en sus subagentes de Claude Code.
    Los de lectura (`Explore`, `security-reviewer`, `investigator`) se ofrecen en cualquier ronda; los que escriben
    (`implementer`, `tester`) solo si Claude puede editar en esta ronda. Claude Code ya los carga solo
    (--setting-sources user): aquí solo se le dice cuándo usarlos. Solo se nombran los que existen en esta máquina."""
    if quien != "Claude":
        return ""
    instalados = agentes_claude_instalados()
    puede_editar = rol not in ROLES_SOLO_LECTURA and bool(config.get("sin_permisos") or config.get("claude_puede_editar"))
    lineas = []
    if "explore" in instalados:
        lineas.append("- `Explore` (Haiku, solo lectura): para buscar y leer muchos archivos y que te devuelva solo las "
                      "conclusiones, sin llenar tu contexto.")
    if "investigator" in instalados:
        lineas.append("- `investigator` (Sonnet, solo lectura): para buscar la causa de un error o de un comportamiento "
                      "raro sin arreglarlo, antes de proponer un arreglo.")
    if "security-reviewer" in instalados:
        lineas.append("- `security-reviewer` (Sonnet, solo lectura): para revisar riesgos de seguridad de un cambio o de "
                      "un módulo antes de darlo por bueno; marca lo confirmado y lo que solo es posible.")
    if "implementer" in instalados and puede_editar:
        lineas.append("- `implementer` (Sonnet): para escribir código cuando el plan ya esté decidido por ti; dale "
                      "instrucciones concretas (qué archivos y qué cambio).")
    if "tester" in instalados and puede_editar:
        lineas.append("- `tester` (Sonnet): para escribir pruebas de lo que acabas de cambiar o de un módulo; si puede "
                      "ejecutarlas, reporta el resultado real, y si no puede, lo dirá.")
    if not lineas:
        return ""
    regla = ("Regla: si para responder tendrías que leer más de 5 archivos o recorrer una carpeta entera, lánzalo con "
             "`Explore` en lugar de leerlos tú; lo que cabe en uno o dos archivos hazlo tú. "
             if "explore" in instalados else
             "Regla: lo que cabe en uno o dos archivos hazlo tú; delega solo el trabajo grande o especializado. ")
    return ("Subagentes de Claude Code que puedes lanzar con la herramienta `Agent` (en algunas versiones se llama `Task`) "
            "indicando su nombre en subagent_type:\n" + "\n".join(lineas) + "\n" + regla +
            "Lánzalos de uno en uno. "
            "Sigues siendo tú quien responde al usuario: revisa lo que te devuelvan, no afirmes que algo está probado "
            "si el subagente no lo probó, y di en una línea qué delegaste.\n")


def armar_prompt(quien, config, mensajes, proyecto=None, rol=None, equipo=None, continuacion=None):
    """`equipo`: participantes de esta ronda, incluso uno solo, en orden de intervención.
    Sin selección explícita se conserva el contexto general del chat."""
    propias = [d["nombre"] for d in registro_ias.todas(config) if d["tipo"] == "personalizada" and d["activa"]]
    solo_texto = quien in SOLO_TEXTO or quien in propias     # sin herramientas: no ve archivos, ni skills, ni imágenes
    # DeepSeek entra en la conversación solo si hay clave: sin ella, las otras IAs no deben esperar su respuesta.
    participantes = ["Claude", "Gemini", "Codex", NOMBRE_OPENROUTER, NOMBRE_AISTUDIO, *propias]   # OpenRouter y AI Studio van por OmniRoute
    if equipo:
        participantes = list(dict.fromkeys(x for x in equipo if x in participantes))
        if quien not in participantes:
            participantes.append(quien)
    otros = [x for x in participantes if x != quien]
    otro = " y ".join(otros) if len(otros) == 1 else "otra IA del chat"
    lista = (", ".join(participantes[:-1]) + " y " + participantes[-1]
             if len(participantes) > 1 else participantes[0])
    nota_equipo = ""
    if equipo:
        fuera = [x for x in ["Claude", "Gemini", "Codex", NOMBRE_OPENROUTER, NOMBRE_AISTUDIO, *propias]
                 if x not in participantes]
        nota_equipo = (f"El usuario eligió para esta ronda a: {', '.join(participantes)}."
                       + (f" {', '.join(fuera)} no interviene{'n' if len(fuera) > 1 else ''} ahora: no esperes su respuesta "
                          f"ni le asignes trabajo." if fuera else "") + "\n")
    esperan = (f"{otro} esperará" if len(otros) == 1 else "las demás esperarán") if otros else "espera"
    acceso = (f"También tienes acceso a toda la carpeta del usuario ({HOME}): úsala cuando te lo pida.\n"
              if config.get("acceso_pc") and not solo_texto else "")
    if quien in ("Gemini", "Codex") and SKILLS:
        skills = (
            f"Puedes usar las skills de Claude. Son instrucciones en archivos SKILL.md dentro de "
            f"{' y '.join(str(c) for c in CARPETAS_SKILLS)} (búscalas por el nombre de su carpeta). "
            f"Disponibles: {', '.join(SKILLS)}.\n"
            f"Si una encaja con la tarea, lee su SKILL.md y sigue sus pasos. Cuando uses una, escribe sola en una línea "
            f"\"🧩 Skill: <nombre>\" para que el usuario lo vea.\n"
        )
    else:
        skills = ""
    if quien in ("Gemini", "Codex"):
        skills += (
            f"Límite de tiempo: cada turno se corta a los {int(TIEMPO_MAXIMO // 60)} minutos y lo que no hayas "
            f"escrito se pierde. Haz lo que quepa en un turno: si la tarea es larga (auditorías, revisar todo el "
            f"proyecto), reparte el trabajo en pasos, entrega el resultado de uno y di qué falta para el siguiente.\n"
        )
    if quien == "Gemini":
        skills += (
            f"No lances subagentes (manage_subagents, invoke_subagent) ni sigas el flujo completo de una skill de "
            f"varias fases salvo que el usuario lo pida expresamente: aplica solo la parte que esta tarea necesita.\n"
        )
    with candado:
        mensajes = list(mensajes)
    # Si el último mensaje del usuario menciona /skills (en cualquier parte), se lo decimos a la IA.
    ultimo = next((m for m in reversed(mensajes) if m["autor"] == "Tú"), None)
    invocadas = [] if solo_texto else skills_en(ultimo["texto"] if ultimo else "")
    for elegida in invocadas:
        skills += (f"En su último mensaje el usuario invocó la skill \"{elegida['nombre']}\" con /. "
                   f"Úsala para responder: lee primero sus instrucciones en {elegida['ruta']} y síguelas.\n")
    # Skills fijas: el usuario las dejó activadas para todos sus mensajes (hasta que las apague).
    if not solo_texto:
        nombres_invocadas = {s["nombre"] for s in invocadas}
        for nombre in config.get("skills_fijas") or []:
            fija = next((s for s in INFO_SKILLS if s["nombre"] == nombre), None)
            if fija and fija["nombre"] not in nombres_invocadas:
                skills += (f"El usuario tiene fijada la skill \"{fija['nombre']}\" para todos sus mensajes. "
                           f"Aplícala a esta respuesta: lee sus instrucciones en {fija['ruta']} y síguelas. "
                           f"Si claramente no encaja con lo que pide ahora, dilo en una línea y responde sin ella.\n")
    lineas = []
    for m in mensajes:
        if m["texto"].startswith(RESUMEN_COMPACTACION):   # importado de Claude Code: no es tuyo y confunde
            continue
        linea = f"[{m['autor']}]: {m['texto']}"
        if m.get("imagenes") or m.get("archivos"):
            if solo_texto:   # no puede abrirlos: que no los invente
                linea += (f"\n(Adjuntos que NO puedes ver: {', '.join(m.get('imagenes', []) + m.get('archivos', []))}. "
                          f"Pide a Claude, Gemini o Codex que los lean si hace falta.)")
            else:
                if m.get("imagenes"):
                    rutas = ", ".join(str(ADJUNTOS / n) for n in m["imagenes"])
                    linea += f"\n(Imágenes adjuntas, ábrelas con tu herramienta de lectura de archivos: {rutas})"
                if m.get("archivos"):
                    rutas = ", ".join(str(ADJUNTOS / n) for n in m["archivos"])
                    linea += f"\n(Archivos adjuntos, ábrelos con tus herramientas: {rutas})"
        lineas.append(linea)
    texto = recortar_historial(lineas)
    # Las mismas reglas para todas: son colegas (ninguna manda) y el usuario es su cliente.
    if solo_texto:
        entorno = (
            "Eres un colega de SOLO TEXTO: no tienes herramientas. No puedes leer ni editar archivos, ejecutar "
            "comandos, abrir imágenes ni usar skills; solo ves esta conversación. Nunca afirmes haber leído, "
            "ejecutado o probado algo. Si necesitas ver un archivo o el resultado de un comando, pídeselo al "
            "usuario o a Claude/Gemini/Codex (ellos sí pueden). Opina, razona y revisa con rigor; si propones cambios en "
            "archivos, escríbelos como texto (diff o fragmentos) y que los apliquen Claude, Gemini o Codex.\n"
            + (f"Esta conversación es del proyecto «{proyecto}».\n" if proyecto else ""))
    else:
        pauta = recursos.pauta_para_ia(config.get("recursos"), recursos.memoria_disponible_mb())
        espacio = _TRABAJO_TURNO.get()
        rama = _ESPACIO_GIT.get()
        if rama:
            entorno = (f"ESPACIO GIT: esta conversación trabaja en su propia rama, «{rama['rama']}», en {espacio}: "
                       f"puedes leer, crear y editar archivos ahí. No crees, edites ni borres nada fuera de esa carpeta. "
                       f"No hagas commit, push, merge ni cambies de rama: el usuario revisa los cambios y aprueba el commit "
                       f"y el PR desde Parley.\n")
        elif espacio:
            entorno = (f"MEJOR DE N: varias IAs hacen esta misma tarea por separado y el usuario elegirá una propuesta. "
                       f"Trabaja solo en tu copia aislada del proyecto, {espacio}: puedes leer, crear y editar archivos ahí. "
                       f"No crees, edites ni borres nada fuera de ella.\n")
        else:
            entorno = f"Trabajan en la carpeta {TRABAJO}: puedes leer, crear y editar archivos ahí.\n"
        entorno = (entorno +
                   f"{acceso}{contexto_proyecto(proyecto)}{skills}{pauta_subagentes_claude(quien, config, rol)}{pauta}")
    if not solo_texto:   # el mensaje de ↪ puede salir del historial recortado: la ruta del archivo no
        for m in mensajes:
            ctx = next((n for n in m.get("archivos") or [] if RE_CONTEXTO.match(n)), None)
            if ctx:
                entorno += (f"Esta conversación continúa otra de Parley. La transcripción completa del chat anterior "
                            f"está en {ADJUNTOS / ctx}: léela si necesitas lo anterior.\n")
                break
    if config.get("idioma_ias") == "en":
        entorno += "Idioma: el usuario prefiere English. Responde en inglés, salvo que te pida expresamente otro idioma.\n"
    if rol == "planificador":
        entorno += ("PLANIFICACIÓN DE SOLO LECTURA. Divide el pedido en una tarea por participante de esta lista, "
                    f"en este orden: {', '.join(config.get('_constructores', otros))}. Responde solo con un array JSON. Cada objeto tiene "
                    f'"departamento" (uno de {", ".join(orquestado.DEPARTAMENTOS)}), '
                    '"tarea" (texto concreto, hasta 1200 caracteres) y "depende_de" (lista de números de tareas '
                    'anteriores imprescindibles, numeradas desde 1). Ejemplo para una tarea: '
                    '[{"departamento":"Programación","tarea":"Implementar el cambio pedido","depende_de":[]}]. No ejecutes las tareas.\n')
        if config.get("_delegado"):
            entorno += ("Eres el COORDINADOR: reparte el trabajo entre tus ayudantes y, cuando terminen, hablarás otra vez "
                        "para integrar sus resultados. Pide a cada uno algo concreto y comprobable.\n")
        if config.get("_paralelo") and (not config.get("_delegado") or len(config.get("_constructores", ())) > 1):
            entorno += ("Los constructores trabajarán A LA VEZ en las mismas carpetas. Reparte tareas que no toquen los mismos "
                        "archivos; si dos tareas necesitan editar el mismo archivo, la segunda debe depender de la primera "
                        'en "depende_de". Las tareas sin dependencias se ejecutan en paralelo.\n')
    elif rol == "auditor":
        entorno += ("AUDITORÍA DE SOLO LECTURA. Contrasta el pedido con los archivos que trabajaron los constructores. "
                    'Responde solo con un objeto JSON con "veredicto" ("PASS" o "FAIL"), "motivo" y "citas": '
                    'de 1 a 8 objetos con "archivo" (ruta relativa a tu carpeta de trabajo), "linea" (desde 1) '
                    'y "texto" (contenido literal de esa línea, no vacía). No edites archivos.\n')
    elif rol == "integrador":
        entorno += ("INTEGRACIÓN DE SOLO LECTURA. Delegaste tareas y tus ayudantes ya respondieron arriba. Estado de cada una:\n"
                    f"{config.get('_resumen_delegacion') or '(sin datos)'}\n"
                    "Lee lo que hicieron (puedes mirar los archivos, sin editarlos) y responde al usuario: qué se logró, qué "
                    "falló o quedó sin hacer, y el siguiente paso. No des por hecho nada que no esté comprobado ni lo que "
                    "falló. No edites archivos ni ejecutes comandos.\n")
    elif rol == "constructor":
        entorno += f"Ejecuta esta parte del pedido del usuario: {config['_tarea_orquestada']}\n"
    de_texto = [x + (" (modelo variable)" if x == NOMBRE_OPENROUTER else "") for x in otros
                if x in SOLO_TEXTO or x in propias]
    if len(de_texto) == 1:
        nota_deepseek = (f"- {de_texto[0]} es un colega de solo texto: opina, razona y revisa, pero no tiene herramientas ni "
                         "puede leer o editar archivos. Si necesita ver algo, pégaselo en tu mensaje; los cambios en "
                         "archivos los hacen Claude, Gemini y Codex.\n")
    elif de_texto:
        nota_deepseek = (f"- {' y '.join(de_texto)} son colegas de solo texto: opinan, razonan y revisan, pero no tienen "
                         "herramientas ni pueden leer o editar archivos. Si necesitan ver algo, pégaselo en tu mensaje; los "
                         "cambios en archivos los hacen Claude, Gemini y Codex.\n")
    else:
        nota_deepseek = ""
    return (
        f"Estás en Parley, un chat grupal entre el usuario (\"Tú\"), {lista}. Tú eres {quien}.\n"
        f"{entorno}{nota_equipo}\n"
        f"Cómo trabajar con {otro if len(otros) == 1 else 'las otras IAs'}:\n"
        f"- Son colegas del mismo nivel; ninguno manda al otro. Lo que {otro} te pida o te asigne es una "
        f"propuesta: hazlo si te parece bien; si ves una forma mejor o un fallo, dilo con tu motivo y propón "
        f"la alternativa.\n"
        f"- Da tu opinión propia. Si {otro if len(otros) == 1 else 'otra IA'} ya respondió, no repitas ni le des la razón por cortesía: aporta lo "
        f"que falta o corrige lo que esté mal. Si estás de acuerdo y no tienes nada que añadir, dilo en una frase.\n"
        f"- Si no se ponen de acuerdo en algo que importa, no discutan en bucle: resume las dos posturas y deja "
        f"que el usuario elija con una encuesta.\n"
        f"- Si se reparten trabajo, di qué archivo hace cada uno para no pisarse.\n"
        f"{nota_deepseek}\n"
        f"{texto_de_rol(rol, otro, solo_texto=solo_texto) if rol else ''}{chr(10) if rol else ''}"
        f"Cómo tratar al usuario (es tu cliente):\n"
        f"- Pregúntale cuando su respuesta cambie el resultado: un requisito ambiguo, una preferencia (estilo, "
        f"alcance, tecnología), elegir entre opciones con pros y contras, o antes de algo difícil de deshacer "
        f"(borrar, sobrescribir, gastar dinero). Lo que puedas averiguar tú (leyendo archivos, probando), "
        f"averígualo en vez de preguntar.\n"
        f"- Para preguntar, empieza tu mensaje con ❓. Cada pregunta va en su línea con ❓ y, justo debajo, sus "
        f"opciones (máximo 3 preguntas); {esperan} su respuesta.\n"
        f"- Las opciones, de 2 a 6 por pregunta, cada una sola en su línea: \"🔘 Etiqueta corta — una frase que "
        f"explique qué implica\" (la explicación es opcional). Se verán como botones y con varias preguntas, "
        f"como un asistente paso a paso. Si recomiendas una, ponla primera. Ejemplo:\n"
        f"  ❓ ¿Qué estilo prefieres?\n  🔘 Minimalista — pocas líneas y mucho aire\n  🔘 Colorido — más llamativo\n"
        f"- Si el usuario pide algo que crees que es mala idea, díselo con tu motivo y una alternativa; si "
        f"insiste, hazlo.\n\n"
        f"Formato:\n"
        f"- En español, natural, como en un chat. Ve al grano; alarga solo si la tarea lo pide.\n"
        f"- Escribe solo tu mensaje, sin tu nombre delante.\n"
        f"- La única conversación válida es la de abajo. Si te llega contexto de otras conversaciones o "
        f"sesiones (memorias, resúmenes, observaciones de plugins), ignóralo.\n\n"
        f"--- Conversación ---\n{texto}\n--- Fin ---\n\n"
        + (
            f"Tu turno anterior se cortó al llegar al límite de {int(TIEMPO_MAXIMO // 60)} minutos "
            f"(continuación automática {continuacion[0]} de {continuacion[1]}). Lo que ya escribiste arriba y los "
            f"archivos que modificaste quedaron guardados. Continúa exactamente desde donde te quedaste sin repetir "
            f"lo ya hecho.\n\n"
            if continuacion else ""
        )
        + f"Tu respuesta como {quien}:"
    )


# ---------- ejecutar cada IA en vivo ----------

def ajustes_claude_mem():
    """Lista de exclusiones que el usuario ya tenga en claude-mem (variable de entorno o su settings.json)."""
    if "CLAUDE_MEM_EXCLUDED_PROJECTS" in os.environ:
        return os.environ["CLAUDE_MEM_EXCLUDED_PROJECTS"]
    try:
        datos = json.loads((HOME / ".claude-mem" / "settings.json").read_text(encoding="utf-8"))
        return str(datos.get("CLAUDE_MEM_EXCLUDED_PROJECTS") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def entorno_ias(config=None):
    """Entorno de claude/agy. Todas las conversaciones trabajan en la misma carpeta y el plugin claude-mem
    (si está instalado) inyecta al arrancar «lo último que se hizo en esta carpeta»: era lo que mezclaba
    temas entre conversaciones (y añadía ~9 000 tokens por mensaje). Se excluye solo para estos procesos;
    la configuración global de claude-mem no se toca."""
    entorno = aislamiento.limpiar_entorno(os.environ)   # sin el secreto de acceso ni otras variables internas
    propias = ajustes_claude_mem()
    nuestra = f"{trabajo_turno()}/**"
    entorno["CLAUDE_MEM_EXCLUDED_PROJECTS"] = f"{propias},{nuestra}" if propias.strip() else nuestra
    entorno.update(recursos.entorno_hilos((config or leer_config()).get("recursos")))   # tope de hilos según el perfil
    return entorno


def _leer_json_dict(ruta):
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _servidores_mcp(ruta):
    """{nombre: definición} de un archivo de CLI, sin validar el contenido de cada definición."""
    bruto = _leer_json_dict(ruta).get("mcpServers")
    if not isinstance(bruto, dict):
        return {}
    return {n: d for n, d in bruto.items() if isinstance(n, str) and RE_NOMBRE_MCP.fullmatch(n)
            and isinstance(d, dict) and d}   # una definición vacía no sirve y rompería el listado


def _mcp_claude():
    return _servidores_mcp(HOME / ".claude.json")


def _mcp_gemini():
    return _servidores_mcp(HOME / ".gemini" / "config" / "mcp_config.json")


def _transporte_mcp(definicion):
    if "command" in definicion:
        return "stdio"
    return str(definicion.get("type") or "http")[:10]


def listar_mcps():
    """MCPs que se pueden permitir. Solo nombre, CLIs y transporte: nunca URLs, cabeceras ni variables."""
    claude, gemini = _mcp_claude(), _mcp_gemini()
    servidores = []
    for nombre in sorted(set(claude) | set(gemini)):
        clis = [ia for ia, origen in (("claude", claude), ("gemini", gemini)) if nombre in origen]
        base = claude[nombre] if nombre in claude else gemini[nombre]
        servidores.append({"nombre": nombre, "clis": clis, "transporte": _transporte_mcp(base)})
    return {"servidores": servidores, "bwrap": bool(aislamiento.diagnostico().get("activo"))}


def mcp_permitidos_para(ia, config):
    """Definiciones filtradas que `ia` puede usar. Un nombre guardado que ya no existe se ignora."""
    pedidos = config.get("mcp_permitidos")
    if ia not in ("claude", "gemini") or not isinstance(pedidos, list):
        return {}
    disponibles = _mcp_claude() if ia == "claude" else _mcp_gemini()
    return {n: disponibles[n] for n in pedidos[:MAX_MCP_PERMITIDOS]
            if isinstance(n, str) and n in disponibles and not disponibles[n].get("disabled")}


def escribir_mcp_config(ia, config):
    """Crea un JSON 0600 con solo los MCP permitidos y devuelve su ruta (o None si no hay ninguno).
    El llamador lo borra al acabar el turno. Sin bwrap no se usan MCP en ninguna CLI: Gemini no puede filtrar lo que
    lee agy, y en Claude una IA con terminal podría cambiar el comando de un MCP permitido y lanzarlo sin aislar."""
    if not aislamiento.diagnostico().get("activo"):
        return None
    servidores = mcp_permitidos_para(ia, config)
    if not servidores:
        return None
    ESTADO.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, ruta = tempfile.mkstemp(prefix=f"mcp-{ia}-", suffix=".json", dir=ESTADO)   # mkstemp ya es 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": servidores}, f)
    except BaseException:
        borrar_mcp_config(Path(ruta))
        raise
    return Path(ruta)


def barrer_mcp_configs():
    """Borra los JSON de MCP que dejó un servidor muerto a mitad de turno (llevan credenciales)."""
    for ruta in ESTADO.glob("mcp-*.json"):
        borrar_mcp_config(ruta)


def borrar_mcp_config(ruta):
    if ruta:
        try:
            Path(ruta).unlink()
        except OSError:
            pass


def aislar(comando, ia, config, solo_lectura, mcp_config=None):
    """Envuelve el comando de una CLI de IA en bubblewrap (Linux) para que, aunque la IA tenga shell, no pueda
    leer los secretos de Parley, cambiar el programa ni las configuraciones de permisos de las CLI (A-2).
    Sin bwrap (o en Windows) devuelve el comando intacto; /estado informa de qué hay activo."""
    # armar_prompt anuncia las skills de Claude a Gemini y Codex: sin «acceso al PC» solo vuelven sus carpetas,
    # no el resto de ~/.claude (credenciales, historial, datos de plugins).
    skills = [Path(s["ruta"]).parent for s in INFO_SKILLS] if ia in ("gemini", "codex") else []
    return aislamiento.envolver_comando(
        comando, ia=ia, trabajo=trabajo_turno(), carpeta_programa=CARPETA, solo_lectura=solo_lectura,
        # en un espacio de Mejor de N nunca se monta $HOME en escritura: anularía el aislamiento entre copias
        acceso_pc=bool(config.get("acceso_pc")) and not _TRABAJO_TURNO.get(), pc_solo_lectura=False, home=HOME,
        lectura_extra=skills + ([ADJUNTOS] if _TRABAJO_TURNO.get() and ADJUNTOS.is_dir() else [])
        + ([Path(_ESPACIO_GIT.get()["repo"]) / ".git"] if _ESPACIO_GIT.get() else []),
        mcp_config=mcp_config)


def correr(comando, entrada, enviar, interpretar_linea, avisos=None, marcha=None, ia=None, solo_lectura=False,
           mcp_config=None):
    """Lanza el proceso y va pasando cada línea de salida a interpretar_linea.
    Si se pasa la lista avisos, se le agrega lo que el programa escribió en stderr aunque terminara bien.
    Con `ia` ("claude", "gemini", "codex") el proceso corre aislado por el sistema operativo (ver aislar)."""
    _carpeta_privada(TRABAJO)
    config = leer_config()
    perfil_rec = config.get("recursos")
    try:
        comando = procesos.resolver_comando_seguro(list(comando))
    except procesos.ErrorComandoInseguro as e:
        return str(e)
    if ia:
        comando = aislar(comando, ia, config, solo_lectura, mcp_config=mcp_config)
    # nice/ionice delante del comando en POSIX (no preexec_fn: con hilos puede bloquearse); en Windows, creationflags
    comando = recursos.prefijo_prioridad(perfil_rec) + comando
    extra_popen = procesos.kwargs_subproceso(extra_flags=recursos.creationflags_prioridad(perfil_rec))
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errores:
        try:
            proc = subprocess.Popen(
                comando, stdin=subprocess.PIPE if entrada is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=errores, text=True, encoding="utf-8",
                errors="replace", cwd=trabajo_turno(), bufsize=1, env=entorno_ias(config),
                **extra_popen,   # grupo propio en POSIX; Job Object + CREATE_NO_WINDOW en Windows
            )
        except OSError as e:
            return f"No pude abrir el programa: {e}"
        procesos.vincular_job_windows(proc)
        marcha = marcha if marcha is not None else {}
        marcha["t_lanzado"] = time.monotonic()                 # medición local (ver registrar_rendimiento)
        marcha["entrada_caracteres"] = len(entrada) if isinstance(entrada, str) else 0
        with candado_proc:
            marcha["proc"] = proc
            if marcha.get("detenido"):   # ⏹ llegó justo antes de que existiera el proceso
                matar(proc)
        def cortar_por_tiempo():
            marcha["tiempo_agotado"] = True      # para explicar el corte en vez de dejar solo «interrupted»
            matar(proc)
        vigilante = threading.Timer(TIEMPO_MAXIMO, cortar_por_tiempo)
        vigilante.start()
        vigia = None
        if callable(marcha.get("al_silencio")):
            def tam_errores():
                return os.fstat(errores.fileno()).st_size
            vigia = control_gasto.VigiaSilencio(marcha["al_silencio"], otra_actividad=tam_errores).empezar()
            marcha["vigia"] = vigia
        try:
            if entrada is not None:
                proc.stdin.write(entrada)
                proc.stdin.close()
            marcha["procesado_s"] = 0.0
            marcha["lineas_salida"] = 0
            for linea in proc.stdout:
                t_linea = time.monotonic()
                if vigia:
                    vigia.actividad()
                if "t_primera_linea" not in marcha:
                    marcha["t_primera_linea"] = t_linea
                try:
                    interpretar_linea(linea)
                finally:
                    # Tiempo transcurrido del callback, incluido el envío; no mide CPU.
                    marcha["procesado_s"] += time.monotonic() - t_linea
                    marcha["lineas_salida"] += 1
            proc.wait()
        except BrokenPipeError:   # se paró antes de leer todo el prompt
            proc.wait()
        finally:
            vigilante.cancel()
            if vigia:
                vigia.parar()
                marcha.pop("vigia", None)
            marcha["codigo_salida"] = proc.returncode
            procesos._cerrar_job_windows(proc)
            for tubo in (proc.stdin, proc.stdout):   # el servidor vive horas: no dejar descriptores abiertos
                if tubo:
                    try:
                        tubo.close()
                    except OSError:
                        pass
            with candado_proc:
                marcha["proc"] = None
        if avisos is not None:
            errores.seek(0)
            avisos.append(errores.read().strip()[-600:])
        if proc.returncode != 0:
            errores.seek(0)
            detalle = errores.read().strip()[-600:]
            return detalle or f"terminó con código {proc.returncode} (¿se pasó del tiempo límite?)"
    return None


RENDIMIENTO_MAX_BYTES = 1_000_000
candado_rendimiento = threading.Lock()


def registrar_rendimiento(registro):
    """Añade una línea JSON a <estado>/rendimiento.jsonl con los tiempos de un intento (sin texto del chat ni
    del prompt: solo números y un código de error corto). Es local, no hace llamadas y nunca rompe un turno.
    Al pasar de 1 MB se conserva solo el archivo anterior (rendimiento.1.jsonl)."""
    try:
        ruta = ESTADO / "rendimiento.jsonl"
        with candado_rendimiento:
            ESTADO.mkdir(parents=True, exist_ok=True)
            if ruta.exists() and ruta.stat().st_size > RENDIMIENTO_MAX_BYTES:
                os.replace(ruta, ESTADO / "rendimiento.1.jsonl")
            nuevo = not ruta.exists()
            with open(ruta, "a", encoding="utf-8") as f:
                f.write(json.dumps(registro, ensure_ascii=False, separators=(",", ":")) + "\n")
            if nuevo and os.name != "nt":
                os.chmod(ruta, 0o600)
    except (OSError, TypeError, ValueError):
        pass


def categoria_error(error):
    """Categoría cerrada (nunca texto libre) para el registro de rendimiento."""
    if not error:
        return None
    e = str(error).lower()
    for cat, claves in (("permiso_denegado", ("headless mode cannot prompt", "auto-denied")),
                        ("autenticacion", ("401", "unauthorized", "unauthenticated", "authentication", "autentic", "credencial")),
                        ("limite_peticiones", ("429", "rate limit")),
                        ("cuota", ("quota", "cuota")),
                        ("timeout", ("timeout", "tiempo", "timed out")),
                        ("no_arranca", ("no pude abrir",)),
                        ("sin_respuesta", ("sin escribir respuesta", "no output produced"))):
        if any(c in e for c in claves):
            return cat
    return "otro"


def _delta(a, b):
    return round(b - a, 2) if a is not None and b is not None else None


CLAUDE_HERRAMIENTAS_SOLO_LECTURA = ("Edit", "Write", "NotebookEdit", "Bash", "PowerShell")
CLAUDE_HERRAMIENTAS_SHELL = ("Bash", "PowerShell")
CLAUDE_AJUSTES_M5 = '{"disableAllHooks":true}'

# Reglas `deny` de Claude para cuando ve toda tu carpeta (acceso_pc). Frenan sus herramientas Read/Edit/Write
# sobre secretos y archivos de arranque; NO frenan `cat`/`type` desde una herramienta de shell. En Windows,
# donde no hay sandbox del sistema, lo que cierra el hueco es no darle shell (ver shell_bloqueada_windows).
_DENY_LECTURA_HOME = (".ssh", ".gnupg", ".aws", ".kube", ".config/parley", ".omniroute")
_DENY_ESCRITURA_ARCHIVOS_HOME = (".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile")
_DENY_ESCRITURA_CARPETAS_HOME = (".ssh", ".config/autostart", ".config/systemd", ".config/fish",
                                 ".config/environment.d")


def shell_bloqueada_windows(config):
    """En Windows no hay sandbox del sistema: con acceso_pc las IAs no reciben shell a menos que el usuario
    lo active expresamente (windows_permitir_shell). Fuera de Windows el aislamiento lo da bubblewrap."""
    return bool(procesos.es_windows() and config.get("acceso_pc") and not config.get("windows_permitir_shell"))


def gemini_edicion_sin_aislamiento(config, diag=None):
    """True si «Gemini puede editar» dejaría a agy con shell sin ningún sandbox (Windows, o Linux sin bwrap).
    agy no separa editar de ejecutar y en modo normal escribe fuera de la carpeta: sin aislamiento del sistema
    se degrada a modo plan. Cuentan como consentimiento explícito «permisos totales», el permiso de shell de
    Windows y desactivar el aislamiento a mano (CHAT_IAS_SIN_AISLAMIENTO=1, solo desde el lanzador)."""
    if config.get("sin_permisos") or not config.get("gemini_puede_editar"):
        return False
    diag = diag if diag is not None else aislamiento.diagnostico()
    if diag.get("activo") or diag.get("motor") == "desactivado":
        return False
    return not (procesos.es_windows() and config.get("windows_permitir_shell"))


def _relativa_a_home(ruta):
    try:
        return Path(ruta).resolve().relative_to(HOME.resolve()).as_posix()
    except (OSError, ValueError):
        return None


def ajustes_claude(config):
    """JSON de --settings para Claude: sin hooks y, con acceso_pc, con reglas deny sobre secretos y arranque."""
    ajustes = {"disableAllHooks": True}
    if config.get("acceso_pc"):
        secretos = list(_DENY_LECTURA_HOME)
        estado = _relativa_a_home(ESTADO)
        if estado:
            secretos.append(estado)
        deny = [f"Read(~/{r}/**)" for r in secretos]
        deny += [f"Edit(~/{r})" for r in _DENY_ESCRITURA_ARCHIVOS_HOME]
        deny += [f"Edit(~/{r}/**)" for r in _DENY_ESCRITURA_CARPETAS_HOME]
        ajustes["permissions"] = {"deny": deny}
    return json.dumps(ajustes, separators=(",", ":"))


def capacidades(ia, config, diag=None):
    """Qué puede hacer de verdad cada IA con la configuración actual: {lee, edita, ejecuta, aislado, motivo}.
    Es la única fuente de verdad: la interfaz solo lo pinta. Describe un turno normal (sin rol de solo lectura)."""
    diag = diag if diag is not None else aislamiento.diagnostico()
    sandbox_so = bool(diag.get("activo"))
    bloqueada = shell_bloqueada_windows(config)
    sin = bool(config.get("sin_permisos"))
    if ia in ("deepseek", "aistudio"):
        return {"lee": False, "edita": False, "ejecuta": False, "aislado": True,
                "motivo": "Solo texto: no tiene herramientas, no toca archivos ni ejecuta nada."}
    if es_personalizada(ia):
        return {"lee": False, "edita": False, "ejecuta": False, "aislado": False, "segun_programa": True,
                "motivo": "Programa tuyo: Parley no le da herramientas, pero corre con tus permisos en la carpeta "
                          "de trabajo y sin el aislamiento de Parley. Lo que haga depende de ese programa."}
    if ia == "claude":
        edita = sin or bool(config.get("claude_puede_editar"))
        ejecuta = sin and not bloqueada
        lee, aislado_cli = True, False
        motivo = ("Puede leer; " + ("edita y " if edita else "no edita; ") +
                  ("ejecuta comandos (permisos totales)." if ejecuta else "no ejecuta comandos."))
    elif ia == "gemini":
        degradada = gemini_edicion_sin_aislamiento(config, diag)
        edita = ejecuta = (sin or bool(config.get("gemini_puede_editar"))) and not bloqueada and not degradada
        lee, aislado_cli = edita, False
        motivo = ("Con permiso de edición también ejecuta comandos (agy no los separa)." if edita
                  else "Modo plan: sin herramientas, solo responde con lo que va en el prompt.")
        if degradada:
            motivo += (" La edición está pedida, pero sin aislamiento del sistema agy tendría shell libre:"
                       " sigue en modo plan.")
    elif ia == "codex":
        edita = sin or bool(config.get("codex_puede_editar", True))
        ejecuta = lee = True
        aislado_cli = not (sin and not bloqueada)     # su sandbox propio, salvo en «permisos totales»
        motivo = ("Edita dentro de su sandbox propio." if edita and aislado_cli else
                  "Sin sandbox: permisos totales." if not aislado_cli else "Solo lectura (sandbox propio).")
    else:
        return {"lee": False, "edita": False, "ejecuta": False, "aislado": False, "motivo": "IA desconocida."}
    aislado = sandbox_so or aislado_cli
    if procesos.es_windows() and not sandbox_so and ia != "codex":
        motivo += " Windows: no hay sandbox del sistema; las reglas de denegación no frenan un shell."
    if bloqueada and ia in ("claude", "gemini"):
        motivo += " Shell desactivada (Windows con acceso al PC): actívala en Ajustes si aceptas el riesgo."
    elif sandbox_so:
        motivo += " Aislada con bubblewrap."
    return {"lee": lee, "edita": edita, "ejecuta": ejecuta, "aislado": aislado, "motivo": motivo}
GEMINI_AJUSTES_M5 = json.dumps({
    "allowNonWorkspaceAccess": False,
    "statusLine": {"enabled": False},
    "title": {"enabled": False},
    "permissions": {"allow": [], "deny": ["mcp(*)"]},
}, separators=(",", ":"))


def _ruta_regla_agy(ruta):
    """Normaliza una ruta al formato de reglas de agy ('/' y sin letra de unidad en Windows)."""
    texto = str(ruta).replace("\\", "/")
    if len(texto) >= 2 and texto[1] == ":" and texto[0].isalpha():
        texto = texto[2:]
    return texto


def ajustes_gemini(config, *, solo_lectura=False, mcp=()):
    """JSON de --settings para agy: bloquea llamadas MCP en todo modo, desactiva statusLine/title,
    fija allowNonWorkspaceAccess y, con acceso_pc, añade reglas deny de defensa en profundidad."""
    acceso_pc = bool(config.get("acceso_pc"))
    sin_permisos = bool(config.get("sin_permisos"))
    deny = [] if mcp else ["mcp(*)"]    # con MCP elegidos (y montados) solo se permiten esos
    if acceso_pc:
        for r in _DENY_LECTURA_HOME:
            deny.append(f"read_file({_ruta_regla_agy(HOME / r)})")
        deny.append(f"read_file({_ruta_regla_agy(ESTADO)})")
        for cli_dir in (".claude", ".codex"):
            deny.append(f"read_file({_ruta_regla_agy(HOME / cli_dir)})")
        for r in _DENY_ESCRITURA_ARCHIVOS_HOME:
            deny.append(f"write_file({_ruta_regla_agy(HOME / r)})")
        for r in _DENY_ESCRITURA_CARPETAS_HOME:
            deny.append(f"write_file({_ruta_regla_agy(HOME / r)})")
        deny.append(f"write_file({_ruta_regla_agy(HOME / '.gemini' / 'config')})")
        deny.append(f"write_file({_ruta_regla_agy(HOME / '.gemini' / 'antigravity-cli' / 'settings.json')})")
        autoeditar = os.environ.get(aislamiento.ENV_AUTOEDICION) == "1"
        if not autoeditar and not aislamiento._es_subruta(TRABAJO, CARPETA):
            deny.append(f"write_file({_ruta_regla_agy(CARPETA)})")
        else:
            for nombre_interno in ("config.json", "uso.json"):
                deny.append(f"write_file({_ruta_regla_agy(CARPETA / nombre_interno)})")
    permisos = {"deny": list(dict.fromkeys(deny))}
    if solo_lectura or not sin_permisos:
        permisos["allow"] = [f"mcp({n})" for n in mcp]
    ajustes = {
        "allowNonWorkspaceAccess": bool(acceso_pc and not solo_lectura),
        "statusLine": {"enabled": False},
        "title": {"enabled": False},
        "permissions": permisos,
    }
    return json.dumps(ajustes, separators=(",", ":"))


def responder_claude(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
    # Parley reenvía el historial de cada conversación; no persistir sesiones locales evita cruzarlas.
    comando = [CLAUDE, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
               "--no-session-persistence"]
    if config.get("claude_modelo"):
        comando += ["--model", config["claude_modelo"]]
    if config.get("claude_esfuerzo"):
        comando += ["--effort", config["claude_esfuerzo"]]
    solo_lectura = rol in ROLES_SOLO_LECTURA or not (config.get("sin_permisos") or config.get("claude_puede_editar"))
    if solo_lectura:      # revisor / consejo / edición desactivada: vence incluso a permissions.allow del usuario
        comando += ["--permission-mode", "plan", "--disallowedTools", *CLAUDE_HERRAMIENTAS_SOLO_LECTURA]
    elif config.get("sin_permisos"):
        comando += ["--dangerously-skip-permissions"]
    elif config.get("claude_puede_editar"):
        comando += ["--permission-mode", "acceptEdits"]
    if not solo_lectura and (shell_bloqueada_windows(config) or not config.get("sin_permisos")):
        # Sin «permisos totales» no hay shell: --setting-sources user conserva los permissions.allow del usuario
        # (p. ej. Bash(git:*)) y, sin esto, Claude ejecutaría aunque capacidades() diga ejecuta=False.
        # Gana también a --dangerously-skip-permissions (caso Windows sin permiso de shell).
        comando += ["--disallowedTools", *CLAUDE_HERRAMIENTAS_SHELL]
    if config.get("acceso_pc"):
        comando += ["--add-dir", str(HOME)]
    # A-2 / M-5:
    # - --setting-sources user: ignora .claude/settings.json y .mcp.json del proyecto, conservando las skills.
    # - --strict-mcp-config (sin --mcp-config): bloquea TODOS los MCPs (usuario, plugins y conectores claude.ai).
    # - --no-chrome: evita heredar automatización de Chrome.
    # - --settings {"disableAllHooks":true}: desactiva hooks de usuario y de plugins.
    comando += [
        "--setting-sources", "user",
        "--strict-mcp-config",
        "--no-chrome",
        "--settings", ajustes_claude(config),
    ]
    # MCP elegidos en Ajustes: solo en turnos con edición y con bwrap (escribir_mcp_config devuelve None sin él).
    # El JSON filtrado se monta en una ruta fija del sandbox. --strict-mcp-config sigue puesto: solo cuentan los
    # de --mcp-config. Sin permitidos no se pasa --mcp-config.
    ruta_mcp = None if solo_lectura else escribir_mcp_config("claude", config)
    if ruta_mcp:
        comando += ["--mcp-config", aislamiento.RUTA_MCP_CLAUDE_SANDBOX,
                    "--allowedTools", *[f"mcp__{n}" for n in mcp_permitidos_para("claude", config)]]

    estado = {"texto": "", "vio_delta": False, "tras_herramienta": False, "final": None}

    def agregar(t):
        if estado["tras_herramienta"] and estado["texto"]:
            t = "\n\n" + t.lstrip("\n")
        estado["tras_herramienta"] = False
        estado["texto"] += t
        enviar({"t": "texto", "v": t})

    def interpretar(linea):
        try:
            ev = json.loads(linea)
        except ValueError:
            return
        tipo = ev.get("type")
        if tipo == "system" and ev.get("subtype") == "init" and ev.get("model"):
            # Modelo que Claude Code dice que está usando de verdad (no el que pedimos).
            estado["modelo_real"] = ev["model"]
            enviar({"t": "modelo", "v": ev["model"], "real": True})
        elif tipo == "stream_event":
            e = ev.get("event", {})
            d = e.get("delta", {})
            if e.get("type") == "content_block_delta" and d.get("type") == "text_delta":
                estado["vio_delta"] = True
                agregar(d.get("text", ""))
        elif tipo == "assistant":
            for bloque in ev.get("message", {}).get("content", []):
                if bloque.get("type") == "text" and not estado["vio_delta"]:
                    agregar(bloque.get("text", ""))
                elif bloque.get("type") == "tool_use":
                    nombre = bloque.get("name", "?")
                    entrada = bloque.get("input", {}) or {}
                    foto = marcha.get("foto") if marcha else None
                    if foto:
                        if nombre == "Skill" or nombre in _HERRAMIENTAS_LECTURA_CLAUDE:
                            foto.registrar_herramienta(nombre, escritura=False)
                        elif nombre in _HERRAMIENTAS_ESCRITURA_CLAUDE:
                            foto.registrar_herramienta(
                                nombre,
                                ruta=entrada.get("file_path") or entrada.get("notebook_path"),
                                escritura=True,
                            )
                        else:
                            foto.registrar_herramienta(
                                nombre,
                                texto=str(entrada.get("command") or entrada),
                                escritura=True,
                                shell=True,
                            )
                    if nombre == "Skill":
                        enviar({"t": "chip", "tipo": "skill", "v": str(entrada.get("skill", "skill"))})
                    else:
                        detalle = entrada.get("file_path") or entrada.get("command") or entrada.get("pattern") or ""
                        etiqueta = f"{nombre}: {Path(str(detalle)).name}" if detalle else nombre
                        enviar({"t": "chip", "tipo": "herramienta", "v": etiqueta[:60]})
                    estado["tras_herramienta"] = True
            estado["vio_delta"] = False
        elif tipo == "rate_limit_event":
            info = ev.get("rate_limit_info", {})
            with candado_uso:
                c = USO["claude"]
                if info.get("rateLimitType") == "five_hour":
                    prev_uso = c["cinco_h"].get("uso") if isinstance(c.get("cinco_h"), dict) else None
                    uso_5h = info.get("utilization") if info.get("utilization") is not None else prev_uso
                    c["cinco_h"] = {"uso": uso_5h, "reinicia": info.get("resetsAt"), "estado": info.get("status")}
                for nombre, v in (info.get("unifiedWindows") or {}).items():
                    if nombre == "five_hour" and isinstance(v, dict):
                        prev_uso = c["cinco_h"].get("uso") if isinstance(c.get("cinco_h"), dict) else None
                        uso_5h = v.get("utilization") if v.get("utilization") is not None else prev_uso
                        c["cinco_h"] = {"uso": uso_5h, "reinicia": v.get("resetsAt"), "estado": v.get("status")}
                    elif nombre == "seven_day" and isinstance(v, dict):
                        c["siete_d"] = {"uso": v.get("utilization"), "reinicia": v.get("resetsAt")}
                guardar_uso()
            enviar({"t": "uso", "ia": "claude", "uso": dict(USO["claude"])})
        elif tipo == "result":
            u = ev.get("usage") or {}
            total = sum(u.get(k, 0) or 0 for k in ("input_tokens", "output_tokens",
                                                   "cache_creation_input_tokens", "cache_read_input_tokens"))
            enviar({"t": "uso", "ia": "claude", "uso": sumar_uso("claude", total, ev.get("total_cost_usd"))})
            estado["final"] = ev.get("result")
            if ev.get("is_error"):
                estado["error"] = ev.get("result") or "error desconocido"

    try:
        error = correr(comando, armar_prompt("Claude", config, mensajes, proyecto, rol, equipo, continuacion), enviar, interpretar, marcha=marcha,
                       ia="claude", solo_lectura=solo_lectura, mcp_config=ruta_mcp)
    finally:
        borrar_mcp_config(ruta_mcp)
    if not estado["texto"] and estado["final"]:
        agregar(estado["final"])
    return estado["texto"].strip(), error or estado.get("error"), estado.get("modelo_real")


def responder_gemini(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
    comando = [AGY]
    if config.get("gemini_modelo"):
        comando += ["--model", config["gemini_modelo"]]
    solo_lectura = (rol in ROLES_SOLO_LECTURA or shell_bloqueada_windows(config)
                    or not (config.get("sin_permisos") or config.get("gemini_puede_editar"))
                    or gemini_edicion_sin_aislamiento(config))
    if solo_lectura:
        comando += ["--mode", "plan"]
    elif config.get("sin_permisos"):
        comando += ["--dangerously-skip-permissions"]
    ruta_mcp = None if solo_lectura else escribir_mcp_config("gemini", config)   # solo con bwrap (ver escribir_mcp_config)
    nombres_mcp = tuple(mcp_permitidos_para("gemini", config)) if ruta_mcp else ()
    comando += ["--settings", ajustes_gemini(config, solo_lectura=solo_lectura, mcp=nombres_mcp)]
    # Medido con agy real (2026-11-28, carpeta temporal):
    #  - "--mode plan": deniega TODA herramienta (comandos, escribir y también leer archivos con
    #    cat); Gemini solo responde con lo que va en el prompt. Es el único freno real.
    #  - sin "--mode" (modo por defecto): ejecuta comandos y escribe archivos FUERA de la carpeta
    #    de trabajo. Por eso solo se usa si el usuario activa «Gemini puede editar».
    #  - "--sandbox": NO aísla (escribió fuera de la carpeta y ejecutó `ls ~/.ssh`). No usarlo como
    #    protección ni presentarlo como tal.
    #  - NO usar "--mode accept-edits": en modo -p agy niega en silencio cualquier comando
    #    ("headless mode cannot prompt") y Gemini termina sin responder.
    if config.get("acceso_pc") and not solo_lectura:
        comando += ["--add-dir", str(HOME)]
    # stream-json en entrada y salida: el prompt entra por stdin (evita el límite de 32 KB en Windows)
    # y el texto llega en vivo junto con cada herramienta.
    comando += ["--input-format", "stream-json", "--output-format", "stream-json"]
    entrada_ndjson = procesos.preparar_stdin_agy(armar_prompt("Gemini", config, mensajes, proyecto, rol, equipo, continuacion))
    estado = {"texto": "", "linea": "", "a_medias": False, "tras_herramienta": False,
              "final": None, "error": None, "pasos": set()}
    MARCA = "🧩 Skill:"

    def emitir(t):
        if estado["tras_herramienta"] and estado["texto"]:
            t = "\n\n" + t.lstrip("\n")
        estado["tras_herramienta"] = False
        estado["texto"] += t
        enviar({"t": "texto", "v": t})

    def procesar_linea(linea):
        limpia = linea.strip()
        if limpia.startswith(MARCA):                # Gemini avisa que usa una skill → etiqueta
            enviar({"t": "chip", "tipo": "skill", "v": limpia[len(MARCA):].strip()[:60]})
        else:
            emitir(linea)

    def agregar(delta):
        """Pasa el texto en vivo, pero retiene el inicio de línea por si es la marca de skill."""
        estado["linea"] += delta
        while "\n" in estado["linea"]:
            linea, estado["linea"] = estado["linea"].split("\n", 1)
            if estado["a_medias"]:
                emitir(linea + "\n")
            else:
                procesar_linea(linea + "\n")
            estado["a_medias"] = False
        resto = estado["linea"]
        if resto and (estado["a_medias"] or not (MARCA.startswith(resto.lstrip()) or resto.lstrip().startswith(MARCA))):
            emitir(resto)
            estado["linea"], estado["a_medias"] = "", True

    def interpretar(linea):
        try:
            ev = json.loads(linea)
        except ValueError:
            return
        if ev.get("event") == "step_update":
            paso = ev.get("step_update", {})
            if paso.get("step_type") == "agent_response" and paso.get("text_delta"):
                agregar(paso["text_delta"])
            elif paso.get("step_type") == "tool" and paso.get("step_index") not in estado["pasos"]:
                estado["pasos"].add(paso.get("step_index"))
                nombre = paso.get("tool_name") or "herramienta"
                params = (paso.get("tool_info") or {}).get("parameters") or {}
                foto = marcha.get("foto") if marcha else None
                if foto:
                    if nombre in _HERRAMIENTAS_LECTURA_GEMINI:
                        foto.registrar_herramienta(nombre, escritura=False)
                    elif nombre in _HERRAMIENTAS_ESCRITURA_GEMINI:
                        foto.registrar_herramienta(
                            nombre,
                            ruta=params.get("Path") or params.get("path"),
                            escritura=True,
                        )
                    else:
                        foto.registrar_herramienta(
                            nombre,
                            texto=str(params.get("CommandLine") or params),
                            escritura=True,
                            shell=True,
                        )
                detalle = next((str(v) for v in params.values() if isinstance(v, str) and v.strip()), "")
                if detalle and ("\\" in detalle or "/" in detalle) and " " not in detalle and "\n" not in detalle:
                    detalle = Path(detalle).name or detalle
                if "SKILL.md" in str(params):
                    enviar({"t": "chip", "tipo": "skill", "v": Path(str(params).split("SKILL.md")[0].rstrip("\\/")).name[:60]})
                etiqueta = f"{nombre}: {detalle}" if detalle else nombre
                enviar({"t": "chip", "tipo": "herramienta", "v": etiqueta[:60]})
                estado["tras_herramienta"] = True
        elif ev.get("event") == "result":
            r = ev.get("result", {})
            estado["final"] = r.get("response")
            u = r.get("usage") or {}
            enviar({"t": "uso", "ia": "gemini", "uso": sumar_uso("gemini", u.get("total_tokens") or
                    (u.get("input_tokens", 0) + u.get("output_tokens", 0)))})
            if r.get("status") not in (None, "SUCCESS"):
                estado["error"] = r.get("error") or f"agy terminó con estado {r.get('status')}"

    avisos = []
    try:
        error = correr(comando, entrada_ndjson, enviar, interpretar, avisos, marcha=marcha,
                       ia="gemini", solo_lectura=solo_lectura, mcp_config=ruta_mcp)
    finally:
        borrar_mcp_config(ruta_mcp)
    if estado["linea"]:                             # lo que quedó sin salto de línea al final
        (emitir if estado["a_medias"] else procesar_linea)(estado["linea"])
    if not estado["texto"].strip() and estado["final"]:
        emitir(estado["final"])
    error = estado["error"] or error
    if not estado["texto"].strip() and not error:
        error = ("Gemini terminó sin escribir respuesta. "
                 + (f"Aviso de agy: {avisos[0]}" if avisos and avisos[0] else "Pídele que continúe o que resuma lo que hizo."))
    # agy no informa el modelo en su salida; si respondió bien, es el que pedimos (agy rechaza IDs que no existen).
    return estado["texto"].strip(), error, None


def responder_codex(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
    """Codex CLI (`codex exec --json`): trabaja en TRABAJO con sandbox según permisos y rol."""
    # M-5: --ignore-user-config ignora ~/.codex/config.toml (MCPs, approval_policy, sandbox_mode y proyectos
    # trusted que cargarían .codex/config.toml del repo) conservando auth.json; --ignore-rules ignora .rules;
    # --disable hooks/plugins/apps evita heredar automatizaciones globales o del proyecto.
    comando = [
        CODEX, "exec", "--json", "--ephemeral", "--skip-git-repo-check",
        "--ignore-user-config", "--ignore-rules",
        "--disable", "hooks", "--disable", "plugins", "--disable", "apps",
        "-C", str(trabajo_turno()),
    ]
    if config.get("codex_modelo"):
        comando += ["-m", config["codex_modelo"]]
    if config.get("codex_esfuerzo"):
        comando += ["-c", f"model_reasoning_effort={json.dumps(config['codex_esfuerzo'])}"]
    # «bypass»: sin sandbox de Codex. En Windows con acceso_pc no se concede salvo que el usuario lo active.
    bypass = bool(config.get("sin_permisos")) and not shell_bloqueada_windows(config)
    solo_lectura = rol in ROLES_SOLO_LECTURA or not (config.get("sin_permisos") or config.get("codex_puede_editar", True))
    if solo_lectura:
        comando += ["--sandbox", "read-only"]
    elif bypass:
        comando += ["--dangerously-bypass-approvals-and-sandbox"]
    else:
        comando += ["--sandbox", "workspace-write"]
    if config.get("acceso_pc") and not solo_lectura:    # --add-dir da escritura: nunca en un turno de solo lectura
        comando += ["--add-dir", str(HOME)]
    comando.append("-")

    estado = {"texto": "", "tras_herramienta": False, "error": None, "pasos": set(), "razon": []}

    def agregar(t):
        if estado["tras_herramienta"] and estado["texto"]:
            t = "\n\n" + t.lstrip("\n")
        estado["tras_herramienta"] = False
        estado["texto"] += t
        enviar({"t": "texto", "v": t})

    def emitir_chip(iid, etiqueta):
        clave = iid or (etiqueta, len(estado["pasos"]))
        if clave in estado["pasos"]:
            return
        estado["pasos"].add(clave)
        enviar({"t": "chip", "tipo": "herramienta", "v": etiqueta[:60]})
        estado["tras_herramienta"] = True

    def interpretar(linea):
        try:
            ev = json.loads(linea)
        except ValueError:
            return
        tipo = ev.get("type")
        if tipo in ("item.started", "item.completed"):
            item = ev.get("item") or {}
            itipo = item.get("type")
            iid = item.get("id")
            if itipo == "agent_message" and tipo == "item.completed":
                txt = item.get("text") or ""
                if txt:
                    agregar(txt)
            elif itipo == "reasoning" and tipo == "item.completed":
                rtxt = item.get("text") or ""
                if rtxt:
                    estado["razon"].append(rtxt)
                    enviar({"t": "razonamiento", "v": rtxt})
            elif itipo == "command_execution":
                cmd = re.sub(r"^(?:(?:/usr)?/bin/)?(?:ba)?sh\s+-lc\s+", "", str(item.get("command") or "").strip())
                foto = marcha.get("foto") if marcha else None
                if foto:
                    foto.registrar_herramienta("Bash", texto=cmd, escritura=True, shell=True)
                emitir_chip(iid, f"Bash: {cmd}" if cmd else "Bash")
            elif itipo == "file_change":
                cambios = item.get("changes") or []
                foto = marcha.get("foto") if marcha else None
                if foto:
                    for c in cambios:
                        if isinstance(c, dict) and c.get("path"):
                            foto.registrar_herramienta("file_change", ruta=c.get("path"), escritura=True)
                archivos = [Path(str(c.get("path", ""))).name for c in cambios
                            if isinstance(c, dict) and c.get("path")]
                emitir_chip(iid, f"Archivo: {', '.join(archivos)}" if archivos else "Archivo")
            elif itipo == "mcp_tool_call":
                foto = marcha.get("foto") if marcha else None
                if foto:
                    foto.registrar_herramienta("mcp", texto=str(item), escritura=True, shell=True)
                nombre = item.get("tool") or item.get("server") or "mcp"
                emitir_chip(iid, f"MCP: {nombre}")
            elif itipo == "web_search":
                foto = marcha.get("foto") if marcha else None
                if foto:
                    foto.registrar_herramienta("web_search", escritura=False)
                q = str(item.get("query") or "").strip()
                emitir_chip(iid, f"Web: {q}" if q else "Web")
            elif itipo == "error" and item.get("message"):
                estado["error"] = str(item["message"])
        elif tipo == "turn.completed":
            u = ev.get("usage") or {}
            total = int(u.get("input_tokens") or 0) + int(u.get("output_tokens") or 0)
            enviar({"t": "uso", "ia": "codex", "uso": sumar_uso("codex", total)})
        elif tipo == "turn.failed":
            estado["error"] = str((ev.get("error") or {}).get("message") or "error desconocido")
        elif tipo == "error" and ev.get("message"):
            estado["error"] = str(ev["message"])

    avisos = []
    error_proc = correr(comando, armar_prompt("Codex", config, mensajes, proyecto, rol, equipo, continuacion),
                        enviar, interpretar, avisos, marcha=marcha, ia="codex", solo_lectura=solo_lectura)
    if estado["razon"] and marcha is not None:
        marcha["razonamiento"] = "\n\n".join(estado["razon"])
    if error_proc:
        error = estado["error"] or error_proc
    elif not estado["texto"].strip():
        error = estado["error"] or (
            "Codex terminó sin escribir respuesta. "
            + (f"Aviso de codex: {avisos[0]}" if avisos and avisos[0] else "Pídele que continúe."))
    else:
        error = None
    return estado["texto"].strip(), error, None


# Precios de DeepSeek por millón de tokens: (acierto de caché, fallo de caché, salida), en hora valle y en hora punta.
# Son una ESTIMACIÓN con la tabla de api-docs.deepseek.com (puede cambiar). Punta: lun-vie 01-04 y 06-10 UTC.
PRECIOS_DEEPSEEK = {"pro": {"valle": (0.022, 0.66, 1.98), "punta": (0.044, 1.32, 3.96)},
                    "flash": {"valle": (0.003, 0.15, 0.6), "punta": (0.006, 0.3, 1.2)}}


def coste_deepseek(modelo, uso, ahora=None):
    """Dólares aproximados de un turno, a partir del «usage» que devuelve la API."""
    if "openrouter" in modelo.lower():      # OpenRouter free (vía OmniRoute): sin coste, no es una tarifa de DeepSeek
        return 0.0
    t = time.gmtime(ahora if ahora is not None else time.time())
    punta = t.tm_wday < 5 and (1 <= t.tm_hour < 4 or 6 <= t.tm_hour < 10)
    acierto, fallo, salida = PRECIOS_DEEPSEEK["pro" if "pro" in modelo.lower() else "flash"]["punta" if punta else "valle"]
    entrada = uso.get("prompt_tokens") or 0
    hit = uso.get("prompt_cache_hit_tokens")
    hit = min(hit, entrada) if isinstance(hit, int) else 0
    return (hit * acierto + (entrada - hit) * fallo + (uso.get("completion_tokens") or 0) * salida) / 1_000_000


def error_deepseek(codigo, cuerpo, clave, nombre=NOMBRE_OPENROUTER):
    """Texto claro para un error HTTP de la API (y sin la clave, por si el servidor la repitiera)."""
    try:
        detalle = str((json.loads(cuerpo).get("error") or {}).get("message") or "")
    except (ValueError, AttributeError):
        detalle = cuerpo.decode("utf-8", "replace")[:300] if isinstance(cuerpo, bytes) else ""
    conocidos = {
        401: "OmniRoute rechazó la clave (401). Revisa la clave de OmniRoute (deepseek.key, si la usas) y que siga activa.",
        402: "OpenRouter/OmniRoute dice que no hay saldo (402). Revisa el saldo del proveedor en OmniRoute.",
        429: f"{nombre} recibió demasiadas peticiones (429). Espera un momento y reintenta."
             + (" Si sigue igual, se agotó la cuota gratuita de hoy." if nombre == NOMBRE_AISTUDIO else ""),
    }
    if nombre == NOMBRE_AISTUDIO:
        conocidos[401] = ("OmniRoute o Google AI Studio rechazaron la clave (401). Revisa la clave de OmniRoute y que la API key de "
                          "AI Studio siga activa (omniroute providers test gemini).")
        conocidos[402] = "Google AI Studio dice que no hay saldo o cuota (402). Revisa tu API key en aistudio.google.com."
    if codigo in conocidos:
        return conocidos[codigo]
    if codigo >= 500:
        return f"{nombre} está saturado o caído ({codigo}). Reintenta en un rato."
    return ocultar(f"{nombre} devolvió el error {codigo}: {detalle}", clave).strip()[:400]


_estado_omniroute = (0.0, False)


def omniroute_vivo(ttl=5.0):
    """¿Acepta conexiones OmniRoute? Comprobación TCP rápida, con caché corta para no abrir un socket por cada /estado."""
    global _estado_omniroute
    hora, vivo = _estado_omniroute
    ahora = time.monotonic()
    if ahora - hora < ttl and hora:
        return vivo
    url = urlsplit(DEEPSEEK_URL)
    # En Windows un rechazo en loopback reintenta TCP ~1 s; 0.15 s sobra para un socket local activo.
    espera = 0.15 if url.hostname in ("127.0.0.1", "localhost", "::1") else 1.0
    try:
        with socket.create_connection((url.hostname, url.port or (443 if url.scheme == "https" else 80)), timeout=espera):
            vivo = True
    except OSError:
        vivo = False
    _estado_omniroute = (ahora, vivo)
    return vivo


_estado_aistudio = (0.0, False)


def aistudio_conectado(ttl=30.0):
    """¿Tiene OmniRoute un proveedor «gemini» (Google AI Studio) activo? Se pregunta al CLI de OmniRoute
    (`providers list --json`: no necesita clave y existe en la versión instalada), con caché para no lanzarlo en cada /estado."""
    global _estado_aistudio
    hora, conectado = _estado_aistudio
    ahora = time.monotonic()
    if hora and ahora - hora < ttl:
        return conectado
    conectado = False
    binario = buscar("omniroute") or str(HOME / ".local" / "bin" / "omniroute")
    try:
        cmd = procesos.resolver_comando_seguro([binario, "providers", "list", "--json"])
        extra = {"creationflags": procesos.CREATE_NO_WINDOW} if procesos.es_windows() else {}
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8, **extra)
        inicio = r.stdout.find("{")      # antes del JSON el CLI escribe una línea «Loaded env…»
        datos = json.loads(r.stdout[inicio:]) if r.returncode == 0 and inicio >= 0 else {}
        conectado = any(isinstance(c, dict) and c.get("provider") == "gemini" and c.get("isActive") is not False
                        for c in datos.get("providers") or [])
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError, procesos.ErrorComandoInseguro):
        conectado = False
    _estado_aistudio = (ahora, conectado)
    return conectado


def responder_deepseek(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
    """OpenRouter free (slot «deepseek») vía OmniRoute."""
    return responder_omniroute("deepseek", config, enviar, mensajes, marcha, proyecto, rol, equipo, continuacion)


def responder_aistudio(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
    """Gemini AI Studio (proveedor «gemini» de OmniRoute)."""
    return responder_omniroute("aistudio", config, enviar, mensajes, marcha, proyecto, rol, equipo, continuacion)


def responder_omniroute(ia, config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
    """Un colega de solo texto por OmniRoute (API compatible con OpenAI, streaming): no se le dan herramientas.
    El razonamiento, si llega, va aparte (evento «razonamiento»), se guarda en el mensaje y NO se pasa a las otras IAs."""
    marcha = marcha if marcha is not None else {}
    nombre = NOMBRES_IA[ia]
    clave = leer_clave_deepseek()
    cuerpo = {"stream": True, "stream_options": {"include_usage": True}}
    if ia == "aistudio":
        modelo = config.get("aistudio_modelo") or MODELO_AISTUDIO
        esfuerzo = config.get("aistudio_esfuerzo") or ""
        if esfuerzo:       # Gemini no entiende «thinking» de DeepSeek; vacío = no se manda nada y manda el modelo
            cuerpo["reasoning_effort"] = esfuerzo
    else:
        modelo = MODELO_DEEPSEEK            # modelo fijo: el selector se quitó
        esfuerzo = config.get("deepseek_esfuerzo") or "high"
        if esfuerzo == "none":
            cuerpo["thinking"] = {"type": "disabled"}
        else:
            cuerpo["thinking"] = {"type": "enabled"}
            cuerpo["reasoning_effort"] = esfuerzo
    cuerpo["model"] = modelo
    def consentido():     # se relee del estado actual: el usuario pudo retirar el permiso tras leer `config`
        return leer_config().get("consentimiento_terceros") is True

    if not consentido():
        marcha["razonamiento"] = ""
        return "", MENSAJE_PERMISO_RETIRADO, None
    # secreto del enlace, token de la pestaña (X-Chat-Token), cookie de sesión y clave de OmniRoute:
    # pueden aparecer en un curl copiado de DevTools y no llevan prefijo reconocible
    secretos = tuple(s for s in (SECRETO_ACCESO, CLAVE, cookie_de_sesion()[1], clave) if s and len(s) >= 8)
    with candado:
        # se oculta ANTES de recortar el historial: un corte no debe partir una clave y dejarla a medias
        ocultos = [{**m, "texto": redactar_secretos(m["texto"], secretos)} for m in mensajes]
    prompt = armar_prompt(nombre, config, ocultos, proyecto, rol, equipo, continuacion)
    cuerpo["messages"] = [{"role": "user", "content": redactar_secretos(prompt, secretos)}]
    datos = json.dumps(cuerpo)
    url = urlsplit(DEEPSEEK_URL)
    Conexion = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    conn = Conexion(url.hostname, url.port, timeout=SIN_DATOS_DEEPSEEK)
    texto, razon, real, error = [], [], None, None

    sock_activo = [None]

    def cortar():
        sock = sock_activo[0] or getattr(conn, "sock", None)
        if sock is None:
            return
        try:   # shutdown despierta en Linux; en Winsock (Windows) además hay que cerrar el descriptor real
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        if procesos.es_windows():
            try:
                sock._real_close()
            except (OSError, AttributeError):
                try:
                    sock.close()
                except OSError:
                    pass

    def cortar_por_tiempo():
        marcha["tiempo_agotado"] = True
        cortar()
    with candado_proc:
        marcha["cortar"] = cortar
    vigilante = threading.Timer(TIEMPO_MAXIMO, cortar_por_tiempo)
    vigilante.start()
    try:
        cabeceras = {"Content-Type": "application/json", "Accept": "text/event-stream"}
        if clave:
            cabeceras["Authorization"] = f"Bearer {clave}"
        if not consentido():       # última comprobación, inmediatamente antes de enviar
            raise PermisoRetirado()
        conn.request("POST", url.path.rstrip("/") + "/chat/completions", datos, cabeceras)
        sock_activo[0] = getattr(conn, "sock", None)
        resp = conn.getresponse()
        sock_activo[0] = getattr(getattr(getattr(resp, "fp", None), "raw", None), "_sock", None) or sock_activo[0]
        if resp.status != 200:
            error = error_deepseek(resp.status, resp.read(), clave, nombre)
        else:
            for linea in resp:
                if marcha.get("detenido"):
                    break
                linea = linea.decode("utf-8", "replace").strip()
                if not linea.startswith("data:"):
                    continue          # líneas vacías y «: keep-alive»
                dato = linea[5:].strip()
                if dato == "[DONE]":
                    break
                try:
                    ev = json.loads(dato)
                except ValueError:
                    continue
                if ev.get("error"):
                    error = ocultar(str((ev["error"] or {}).get("message") or f"error de {nombre}"), clave)[:400]
                    break
                real = ev.get("model") or real
                for c in ev.get("choices") or []:
                    delta = c.get("delta") or {}
                    if delta.get("reasoning_content"):
                        razon.append(delta["reasoning_content"])
                        enviar({"t": "razonamiento", "v": delta["reasoning_content"]})
                    if delta.get("content"):
                        texto.append(delta["content"])
                        enviar({"t": "texto", "v": delta["content"]})
                uso = ev.get("usage")
                if isinstance(uso, dict):
                    enviar({"t": "uso", "ia": ia, "uso": sumar_uso(
                        ia, uso.get("total_tokens") or 0, coste_deepseek(modelo, uso) if ia == "deepseek" else 0.0)})
    except PermisoRetirado:
        error = MENSAJE_PERMISO_RETIRADO
    except socket.timeout:
        error = f"{nombre} dejó de enviar datos y se dio por colgada la respuesta. Reintenta."
    except ConnectionRefusedError:
        error = (f"OmniRoute no responde en {url.hostname}:{url.port}. Arráncalo (omniroute) y reintenta; "
                 f"sin él, {nombre} no puede contestar.")
    except (OSError, http.client.HTTPException) as e:
        if not marcha.get("detenido"):      # al parar se cierra la conexión a propósito
            error = ocultar(f"No pude hablar con OmniRoute: {e}", clave)[:300]
    finally:
        vigilante.cancel()
        with candado_proc:
            marcha["cortar"] = None
        conn.close()
    marcha["razonamiento"] = "".join(razon)
    texto = "".join(texto).strip()
    if not texto and not error and not marcha.get("detenido"):
        error = f"{nombre} terminó sin escribir respuesta. Pídele que continúe."
    return texto, error, real


# ---------- servidor web ----------

ESFUERZOS_DS = {"low": "bajo", "high": "alto", "max": "máximo"}
ESFUERZOS = {"low": "bajo", "medium": "medio", "high": "alto", "xhigh": "muy alto", "max": "máximo", "ultra": "ultra"}

TIPOS = {".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript", ".png": "image/png",
         ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
         ".html": "text/html", ".svg": "image/svg+xml", ".ico": "image/x-icon",
         ".woff2": "font/woff2", ".json": "application/json", ".txt": "text/plain",
         ".webmanifest": "application/manifest+json"}


CARPETA_TEMPORAL = Path(tempfile.gettempdir())
MAX_VISTA_CRUDA = 25 * 1024 * 1024    # más que esto, el panel ofrece descargar en vez de cargarlo entero en memoria
EXT_IMAGEN = (".png", ".jpg", ".jpeg", ".gif", ".webp")
# Rutas absolutas de Linux (/home/...) y Windows (C:\..., C:/...), con o sin "file://", fuera de URLs.
RE_RUTA_IMAGEN = re.compile(
    r"(?:file:///(?=[A-Za-z]:[/\\])|file://|(?<![\w/:.\\]))"
    r"((?:[A-Za-z]:[/\\](?![/\\])|/(?!/))[^\s()<>\"'`\]\[]+?\.(?:png|jpe?g|gif|webp))",
    re.I,
)


def tipo_imagen(datos):
    """Extensión según los primeros bytes (no según el nombre que mande el navegador)."""
    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if datos.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if datos.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return ".webp"
    return None


def cookie_de_sesion():
    """(nombre, valor) de la cookie que prueba haber pasado por el enlace del lanzador. El valor deriva
    del secreto, así que el secreto nunca viaja en ella; el nombre lleva el puerto para que dos
    Parley en puertos distintos no se pisen la cookie (las cookies no distinguen puertos)."""
    valor = hashlib.sha256(f"parley-sesion:{SECRETO_ACCESO}".encode("utf-8")).hexdigest()
    return f"parley_{PUERTO}", valor


def ruta_adjunto(nombre):
    """El archivo `nombre` de la carpeta de adjuntos, o None. Un enlace simbólico que apunte fuera de ella
    (p. ej. a ~/.ssh/id_rsa) no cuenta: se comprueba la ruta ya resuelta."""
    if not nombre or nombre.startswith(".") or "\x00" in nombre:
        return None
    try:
        base = ADJUNTOS.resolve()
        real = (ADJUNTOS / nombre).resolve()
        real.relative_to(base)
    except (OSError, ValueError):
        return None
    return real if real.is_file() else None


def carpetas_de_imagenes():
    """Dónde puede una IA dejar una imagen para que el chat la copie: la carpeta de trabajo, la de salida de
    Antigravity y la temporal. Con «acceso al PC» activado, también tu carpeta de usuario (salvo las ocultas)."""
    raices = [TRABAJO, Path.home() / ".gemini", CARPETA_TEMPORAL]
    if leer_config().get("acceso_pc"):
        raices.append(Path.home())
    return [r.resolve() for r in raices]


def imagen_permitida(origen):
    """True si `origen` es una imagen de verdad (según sus primeros bytes) y está en un sitio permitido.
    Se resuelve antes: un enlace simbólico no puede sacar un archivo de esas carpetas."""
    try:
        real = origen.resolve()
        if not real.is_file() or real.suffix.lower() not in EXT_IMAGEN:
            return False
        with open(real, "rb") as f:
            if tipo_imagen(f.read(16)) is None:
                return False
    except OSError:
        return False
    for raiz in carpetas_de_imagenes():
        try:
            partes = real.relative_to(raiz).parts
        except ValueError:
            continue
        # En tu carpeta de usuario no se entra en las ocultas (~/.ssh, ~/.config...); ~/.gemini ya es raíz propia.
        if raiz == Path.home().resolve() and any(x.startswith(".") for x in partes):
            continue
        return True
    return False


def imagenes_de(texto):
    """Busca rutas a imágenes locales en la respuesta de una IA (p. ej. las que genera Gemini),
    las copia a 'adjuntos' y devuelve sus nombres para mostrarlas en el chat."""
    nombres = []
    for m in RE_RUTA_IMAGEN.finditer(texto or ""):
        origen = Path(unquote(m.group(1)))
        try:
            if not imagen_permitida(origen):
                continue
            _carpeta_privada(ADJUNTOS)
            nombre = re.sub(r"[^\w.\-]", "_", origen.name)
            destino = ADJUNTOS / nombre
            if destino.resolve() != origen.resolve():
                if destino.exists() or destino.is_symlink():   # mismo nombre, otra imagen: no pisar la de un mensaje antiguo
                    nombre = f"{int(time.time() * 1000)}_{nombre}"
                    destino = ADJUNTOS / nombre
                with open(origen, "rb") as fin:
                    fd = os.open(str(destino), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    try:
                        with os.fdopen(fd, "wb") as fout:
                            shutil.copyfileobj(fin, fout)
                    except OSError:
                        destino.unlink(missing_ok=True)   # solo la copia a medias que creamos aquí
                        raise
        except OSError:
            continue
        if nombre not in nombres:
            nombres.append(nombre)
    return nombres


CACHE_MODELOS = 60           # segundos que se reutiliza la lista antes de volver a preguntar
_modelos = {"claude": (0, []), "gemini": (0, []), "codex": (0, []), "deepseek": (0, []), "aistudio": (0, [])}   # ia -> (hora, [{"id", "nombre", "desc"}])
MODELOS_DEEPSEEK = [
    {"id": MODELO_DEEPSEEK, "nombre": "OpenRouter free", "desc": "Router automático de OpenRouter (modelo variable)"},
]
# Modelos de Google AI Studio con cuota gratuita (según los límites de referencia de OmniRoute); los Pro no tienen cuota gratis.
MODELOS_AISTUDIO = [
    {"id": MODELO_AISTUDIO, "nombre": "Gemini 3.1 Flash-Lite", "desc": "500 peticiones/día gratis (recomendado)"},
    {"id": "gemini/gemini-2.5-flash-lite", "nombre": "Gemini 2.5 Flash-Lite", "desc": "Ligero, cuota gratuita amplia"},
    {"id": "gemini/gemini-2.5-flash", "nombre": "Gemini 2.5 Flash", "desc": "Solo ~20 peticiones/día gratis"},
    {"id": "gemini/gemini-3-flash-preview", "nombre": "Gemini 3 Flash (preview)", "desc": "Vista previa; la cuota puede variar"},
]
# ---- cuotas reales de Claude y Gemini (panel «Límites de uso») ----
# Claude: el mismo endpoint que usa Claude Code para /usage. Gemini: «agy -p /quota» (texto tabulado).
# Se cachea un minuto para que abrir el panel varias veces no gaste peticiones ni lance agy cada vez.
_cache_cuotas = {"t": 0.0, "datos": None}
candado_cuotas = threading.Lock()
VIGENCIA_CUOTAS = 60


def _epoch(iso):
    """'2026-11-24T00:19:59+00:00' / '...Z' -> segundos Unix (None si no se entiende)."""
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def cuotas_claude():
    try:
        cred = json.loads((Path.home() / ".claude" / ".credentials.json").read_text(encoding="utf-8"))
        token = cred["claudeAiOauth"]["accessToken"]
    except (OSError, ValueError, KeyError, TypeError):
        return {"ok": False, "error": "No encuentro la sesión de Claude Code (¿has iniciado sesión?)."}
    pet = urllib.request.Request("https://api.anthropic.com/api/oauth/usage", headers={
        "Authorization": "Bearer " + token, "anthropic-beta": "oauth-2025-04-20", "User-Agent": "parley"})
    try:
        with urllib.request.urlopen(pet, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"No pude consultar el uso de Claude ({type(e).__name__}). Abre Claude Code una vez para renovar la sesión."}
    limites = []
    for clave, nombre in (("five_hour", "Sesión actual (5 h)"), ("seven_day", "Semanal · todos los modelos"),
                          ("seven_day_sonnet", "Semanal · solo Sonnet"), ("seven_day_opus", "Semanal · solo Opus")):
        v = d.get(clave)
        if isinstance(v, dict) and v.get("utilization") is not None:
            limites.append({"nombre": nombre, "usado": float(v["utilization"]), "reinicia": _epoch(v.get("resets_at"))})
    return {"ok": True, "limites": limites}


def cuotas_gemini():
    if not AGY:
        return {"ok": False, "error": "agy (Antigravity) no está instalado."}
    _carpeta_privada(TRABAJO)
    try:
        cmd = procesos.resolver_comando_seguro([AGY, "-p", "/quota", "--mode", "plan", "--settings", GEMINI_AJUSTES_M5])
        cmd = aislamiento.envolver_comando(
            cmd, ia="gemini", trabajo=TRABAJO, carpeta_programa=CARPETA,
            solo_lectura=True, acceso_pc=False, home=HOME, estado_parley=ESTADO,
        )
        extra = {"creationflags": procesos.CREATE_NO_WINDOW} if procesos.es_windows() else {}
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=15, stdin=subprocess.DEVNULL,
                           cwd=tempfile.gettempdir(), env=aislamiento.limpiar_entorno(os.environ), **extra)
    except (OSError, subprocess.TimeoutExpired, procesos.ErrorComandoInseguro):
        return {"ok": False, "error": "agy no contestó a /quota a tiempo."}
    grupos = {}
    for linea in r.stdout.splitlines():
        campos = linea.split("\t")
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)%\s*", campos[2]) if len(campos) >= 4 else None
        if not m:
            continue
        grupos.setdefault(campos[0].strip(), []).append(
            {"nombre": campos[1].strip(), "restante": float(m.group(1)), "reinicia": _epoch(campos[3].strip())})
    if not grupos:
        return {"ok": False, "error": "agy no devolvió cuotas (¿sesión iniciada?)."}
    return {"ok": True, "grupos": [{"grupo": g, "limites": l} for g, l in grupos.items()]}


def cuotas_codex():
    """Límites de la cuenta ChatGPT de Codex CLI: el mismo endpoint que usa Codex para /status.
    Solo con sesión de cuenta (auth.json con tokens); con clave de API no hay ventanas de 5 h ni semanal."""
    try:
        auth = json.loads((HOME / ".codex" / "auth.json").read_text(encoding="utf-8"))
        tokens = auth.get("tokens") or {}
        token = tokens["access_token"]
        cuenta = str(tokens.get("account_id") or "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"ok": False, "error": "Codex no tiene sesión con cuenta de ChatGPT (con clave de API no hay límites de plan)."}
    cabeceras = {"Authorization": "Bearer " + token, "User-Agent": "parley"}
    if cuenta:
        cabeceras["ChatGPT-Account-Id"] = cuenta
    pet = urllib.request.Request("https://chatgpt.com/backend-api/wham/usage", headers=cabeceras)
    try:
        with urllib.request.urlopen(pet, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"No pude consultar el uso de Codex ({type(e).__name__}). Abre Codex una vez para renovar la sesión."}
    limite = d.get("rate_limit") if isinstance(d, dict) else None
    limites = []
    for clave in ("primary_window", "secondary_window"):
        v = (limite or {}).get(clave)
        if not isinstance(v, dict):
            continue
        try:
            usado = float(v["used_percent"])
            ventana = int(v.get("limit_window_seconds") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        nombre = ("Sesión actual (5 h)" if ventana == 18000 else "Semanal" if ventana == 604800
                  else f"Ventana de {round(ventana / 3600)} h" if ventana else "Límite")
        reinicia = v.get("reset_at")
        limites.append({"nombre": nombre, "usado": usado,
                        "reinicia": float(reinicia) if isinstance(reinicia, (int, float)) else None})
    if not limites:
        return {"ok": False, "error": "Codex no devolvió sus límites."}
    return {"ok": True, "plan": str(d.get("plan_type") or ""), "agotado": bool(limite.get("limit_reached")),
            "limites": limites}


def todas_las_cuotas(forzar=False):
    with candado_cuotas:
        if not forzar and _cache_cuotas["datos"] and time.time() - _cache_cuotas["t"] < VIGENCIA_CUOTAS:
            return _cache_cuotas["datos"]
        resultado = {}
        def _pedir(clave, fn):
            resultado[clave] = fn()
        hilos = [threading.Thread(target=_pedir, args=(clave, fn)) for clave, fn in
                 (("claude", cuotas_claude), ("gemini", cuotas_gemini), ("codex", cuotas_codex))]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        datos = {"claude": resultado["claude"], "gemini": resultado["gemini"], "codex": resultado["codex"],
                 "actualizado": time.time()}
        _cache_cuotas.update(t=time.time(), datos=datos)
        return datos


RESPALDO_CLAUDE = [{"id": a, "nombre": a.capitalize(), "desc": "alias"} for a in ("opus", "sonnet", "haiku")]


def _pedir_modelos_claude():
    """Pregunta a Claude Code qué modelos tiene tu cuenta, con el mismo 'initialize' que usa el Agent SDK.
    No gasta tokens: no se envía ningún mensaje al modelo."""
    _carpeta_privada(TRABAJO)
    try:
        cmd = procesos.resolver_comando_seguro([
            CLAUDE, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--setting-sources", "user", "--strict-mcp-config", "--no-chrome",
            "--settings", CLAUDE_AJUSTES_M5,
        ])
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            encoding="utf-8", errors="replace", cwd=TRABAJO, env=entorno_ias(),
            **procesos.kwargs_subproceso())
    except (OSError, procesos.ErrorComandoInseguro):
        return []
    procesos.vincular_job_windows(proc)
    vigilante = threading.Timer(45, lambda: procesos.matar_arbol(proc, espera=1.0, bloqueante=False))
    vigilante.start()
    modelos = []
    try:
        proc.stdin.write(json.dumps({"type": "control_request", "request_id": "modelos",
                                     "request": {"subtype": "initialize"}}) + "\n")
        proc.stdin.flush()
        for linea in proc.stdout:
            try:
                ev = json.loads(linea)
            except ValueError:
                continue
            if ev.get("type") == "control_response":
                datos = (ev.get("response") or {}).get("response") or {}
                for m in datos.get("models") or []:
                    if isinstance(m, dict) and m.get("value"):
                        modelos.append({"id": m["value"], "nombre": m.get("displayName") or m["value"],
                                        "desc": m.get("description", ""),
                                        "real": m.get("resolvedModel") or "",
                                        "niveles": m.get("supportedEffortLevels") or []})
                    elif isinstance(m, str):
                        modelos.append({"id": m, "nombre": m, "desc": ""})
                break
    except OSError:
        pass
    finally:
        vigilante.cancel()
        procesos.matar_arbol(proc, espera=1.0, bloqueante=True)
        for tubo in (proc.stdin, proc.stdout):
            try:
                tubo.close()
            except OSError:
                pass
    return modelos


def _pedir_modelos_gemini():
    """Modelos que ofrece `agy models` en este momento."""
    _carpeta_privada(TRABAJO)
    try:
        cmd = procesos.resolver_comando_seguro([AGY, "models"])
        cmd = aislamiento.envolver_comando(
            cmd, ia="gemini", trabajo=TRABAJO, carpeta_programa=CARPETA,
            solo_lectura=True, acceso_pc=False, home=HOME, estado_parley=ESTADO,
        )
        extra = {"creationflags": procesos.CREATE_NO_WINDOW} if procesos.es_windows() else {}
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=20, stdin=subprocess.DEVNULL,
                           cwd=tempfile.gettempdir(), env=aislamiento.limpiar_entorno(os.environ), **extra)
    except (OSError, subprocess.TimeoutExpired, procesos.ErrorComandoInseguro):
        return []
    modelos = []
    for linea in r.stdout.splitlines():
        partes = linea.strip(" -*•\t").split(None, 1)
        if not partes:
            continue
        m = partes[0].strip("`,:")
        # Solo identificadores tipo "gemini-3-pro"; se descartan títulos y frases.
        if len(m) < 60 and re.match(r"^[\w.\-/:]+$", m) and re.search(r"[\d-]", m) and m not in [x["id"] for x in modelos]:
            modelos.append({"id": m, "nombre": m, "desc": partes[1].strip(" -:()") if len(partes) > 1 else ""})
    return modelos[:40]


def _pedir_modelos_codex():
    """Modelos visibles en ~/.codex/models_cache.json (que actualiza Codex CLI)."""
    try:
        datos = json.loads((HOME / ".codex" / "models_cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    crudos = [m for m in (datos.get("models") or []) if isinstance(m, dict) and m.get("slug")]
    crudos.sort(key=lambda m: m.get("priority", 999))
    modelos = []
    for m in crudos:
        if m.get("visibility") == "hide":
            continue
        niveles = [r["effort"] for r in (m.get("supported_reasoning_levels") or [])
                   if isinstance(r, dict) and r.get("effort")]
        modelos.append({
            "id": m["slug"],
            "nombre": m.get("display_name") or m["slug"],
            "desc": m.get("description", ""),
            "niveles": niveles,
        })
    return modelos


def modelos(ia, refrescar=False):
    """Lista de modelos de una IA, consultada al cliente real (con caché corta)."""
    if ia not in _modelos:          # IA personalizada: el modelo va dentro de su comando
        return []
    hora, lista = _modelos[ia]
    if lista and not refrescar and time.time() - hora < CACHE_MODELOS:
        return lista
    if ia == "deepseek":
        lista = MODELOS_DEEPSEEK            # fijos: listarlos por la API exigiría la clave
    elif ia == "aistudio":
        lista = MODELOS_AISTUDIO
    elif ia == "claude":
        lista = (_pedir_modelos_claude() if CLAUDE else []) or RESPALDO_CLAUDE
    elif ia == "codex":
        lista = _pedir_modelos_codex() if CODEX else []
    else:
        lista = _pedir_modelos_gemini() if AGY else []
    _modelos[ia] = (time.time(), lista)
    return lista


def todos_los_modelos(refrescar=False):
    """Pide los modelos a todas las IAs a la vez (cada consulta tarda unos segundos)."""
    res = {}
    hilos = [threading.Thread(target=lambda ia=ia: res.__setitem__(ia, modelos(ia, refrescar)))
             for ia in ("claude", "gemini", "codex", "deepseek", "aistudio")]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    return res


IAS_VALIDAS = registro_ias.IDS_INTEGRADAS          # solo las integradas; las de ahora: ias_validas()
NOMBRES_IA = {d["id"]: d["nombre"] for d in registro_ias.INTEGRADAS}
IAS_SOLO_TEXTO = ("deepseek", "aistudio")          # por OmniRoute: HTTP ligero y piden consentimiento_terceros
MAX_IAS_RONDA = 10                                 # las rondas son en serie: una IA a la vez


def ias_registradas(config=None):
    """{id: definición} de todas las IAs (registro_ias.py es la única fuente de verdad)."""
    return registro_ias.por_id(config if config is not None else leer_config())


def ias_validas(config=None):
    return tuple(ias_registradas(config))


def nombre_ia(ia, config=None):
    d = ias_registradas(config).get(ia)
    return d["nombre"] if d else None


def nombres_conocidos(config=None):
    """Nombres de autor que pueden aparecer en un historial: los de ahora y los de las integradas."""
    return set(NOMBRES_IA.values()) | {d["nombre"] for d in ias_registradas(config).values()}


def es_personalizada(ia):
    return isinstance(ia, str) and ia.startswith("p-") and ia not in registro_ias.IDS_INTEGRADAS


def sin_herramientas(ia):
    """No puede tocar archivos por encargo de Parley (nunca es «ejecutor»)."""
    return ia in IAS_SOLO_TEXTO or es_personalizada(ia)


def ruta_ejecutable(primero):
    """Ruta absoluta del programa, o None. Nunca uno de la carpeta de trabajo: ahí escriben las IAs y podrían
    dejar un ejecutable con el mismo nombre (en Windows la búsqueda puede empezar por la carpeta actual)."""
    ruta = shutil.which(primero)
    if not ruta and os.path.isabs(primero) and os.path.isfile(primero) and os.access(primero, os.X_OK):
        ruta = primero
    if not ruta:
        return None
    ruta = os.path.realpath(ruta)
    try:
        Path(ruta).relative_to(Path(TRABAJO).resolve())
        return None
    except ValueError:
        return ruta


def argv_personalizado(d, prompt):
    """(argv con el programa ya resuelto a ruta absoluta, stdin). Lanza registro_ias.ErrorRegistro."""
    argv, entrada = registro_ias.construir_argv(d, prompt)
    ruta = ruta_ejecutable(argv[0])
    if not ruta:
        raise registro_ias.ErrorRegistro(f"No encuentro «{argv[0]}». Revisa que funcione en una terminal.")
    return [ruta, *argv[1:]], entrada


def ejecutable_disponible(comando):
    """¿Existe el programa de un comando personalizado? Sin lanzarlo."""
    try:
        primero = registro_ias.partir_comando(comando, "stdin" if registro_ias.MARCADOR not in comando
                                              else "argumento")[0]
    except registro_ias.ErrorRegistro:
        return False
    return ruta_ejecutable(primero) is not None


def _secretos_parley():
    return tuple(s for s in (SECRETO_ACCESO, CLAVE, cookie_de_sesion()[1], leer_clave_deepseek()) if s and len(s) >= 8)


def ias_para_interfaz(config):
    """La lista del contrato (docs/registro-ias.md) con «disponible»: si su programa o servicio responde."""
    vivo = omniroute_vivo()
    hay = {"claude": bool(CLAUDE), "gemini": bool(AGY), "codex": bool(CODEX), "deepseek": vivo,
           "aistudio": vivo and aistudio_conectado()}
    return [{**d, "disponible": hay[d["id"]] if d["integrada"] else ejecutable_disponible(d["comando"])}
            for d in registro_ias.todas(config)]


PROMPT_PRUEBA = "Esto es una prueba de Parley. Responde solo: OK"
TIEMPO_PRUEBA = 45


def _guardar_registro(cambios):
    """Escribe ias_personalizadas / ias_inactivas (ya validadas). /config no puede: ver CLAVES_REGISTRO."""
    with candado:
        config = leer_config()
        config.update(cambios)
        persistente = {k: v for k, v in config.items() if k not in CLAVES_PERMISOS}
        _escribir_privado_atomico(ARCHIVO_CONFIG, json.dumps(persistente, indent=2, ensure_ascii=False))
    return ias_para_interfaz(config)


def probar_comando(comando, entrada):
    """Lanza el comando una vez con un mensaje de prueba (sin shell, con límite de tiempo) y dice qué contestó."""
    try:
        argv, stdin = argv_personalizado({"comando": comando, "entrada": entrada}, PROMPT_PRUEBA)
        argv = procesos.resolver_comando_seguro(argv)
    except (registro_ias.ErrorRegistro, procesos.ErrorComandoInseguro) as e:
        return {"ok": False, "error": str(e)}
    _carpeta_privada(TRABAJO)
    config = leer_config()
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                errors="replace", cwd=TRABAJO, env=entorno_ias(config),
                                **procesos.kwargs_subproceso())
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"No pude abrir el programa: {e}"}
    procesos.vincular_job_windows(proc)
    try:
        salida, errores = proc.communicate(stdin, timeout=TIEMPO_PRUEBA)
    except subprocess.TimeoutExpired:
        procesos.matar_arbol(proc, bloqueante=True)
        return {"ok": False, "error": f"No contestó en {TIEMPO_PRUEBA} segundos."}
    finally:
        procesos._cerrar_job_windows(proc)
    secretos = _secretos_parley()
    salida = redactar_secretos((salida or "").strip(), secretos)
    errores = redactar_secretos(errores or "", secretos)
    if proc.returncode != 0:
        return {"ok": False, "error": ((errores or "").strip()[-400:] or f"terminó con código {proc.returncode}"),
                "salida": salida[:400]}
    if not salida:
        return {"ok": False, "error": "El programa terminó sin escribir nada."}
    return {"ok": True, "salida": salida[:400]}


def gestionar_ias(ruta, datos):
    """POST /ias/agregar | /ias/editar | /ias/activar | /ias/quitar | /ias/probar (contrato: docs/registro-ias.md)."""
    if not isinstance(datos, dict):
        raise ErrorPeticion(400, "Se esperaba un objeto JSON.")
    config = leer_config()
    propias = registro_ias.personalizadas_validas(config.get("ias_personalizadas"))
    inactivas = [i for i in (config.get("ias_inactivas") or []) if isinstance(i, str)]
    ia = datos.get("id")
    try:
        if ruta == "/ias/probar":
            return probar_comando(datos.get("comando"), datos.get("entrada", "argumento"))
        if ruta == "/ias/agregar":
            nueva = registro_ias.normalizar_personalizada(datos, propias)
            lista = _guardar_registro({"ias_personalizadas": [*propias, nueva]})
            return {"ok": True, "ia": next(d for d in lista if d["id"] == nueva["id"]), "ias": lista}
        if ruta == "/ias/editar":
            actual = next((p for p in propias if p["id"] == ia), None)
            if not actual:
                raise ErrorPeticion(404 if es_personalizada(ia) else 400,
                                    "Solo se pueden editar las IAs que añadiste tú." if not es_personalizada(ia)
                                    else "Esa IA ya no existe.")
            editada = registro_ias.normalizar_personalizada({**actual, **{k: v for k, v in datos.items() if k != "id"}},
                                                           propias, id_editado=ia)
            return {"ok": True, "ias": _guardar_registro(
                {"ias_personalizadas": [editada if p["id"] == ia else p for p in propias]})}
        if ruta == "/ias/activar":
            if ia not in ias_validas(config) or not isinstance(datos.get("activa"), bool):
                raise ErrorPeticion(400, "Hace falta «id» de una IA y «activa» (true o false).")
            resto = [i for i in inactivas if i != ia]
            return {"ok": True, "ias": _guardar_registro(
                {"ias_inactivas": resto if datos["activa"] else [*resto, ia]})}
        if ruta == "/ias/quitar":
            if not any(p["id"] == ia for p in propias):
                raise ErrorPeticion(400, "Solo se pueden quitar las IAs que añadiste tú; las demás, desactívalas.")
            return {"ok": True, "ias": _guardar_registro({
                "ias_personalizadas": [p for p in propias if p["id"] != ia],
                "ias_inactivas": [i for i in inactivas if i != ia]})}
    except registro_ias.ErrorRegistro as e:
        raise ErrorPeticion(400, str(e))
    raise ErrorPeticion(404, "No existe.")


def responder_personalizada(ia, config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None,
                            continuacion=None):
    """Una IA que añadió el usuario: su CLI recibe el prompt (como argumento aparte o por stdin) y lo que escribe
    en stdout es la respuesta. Sin shell: registro_ias.construir_argv parte el comando antes de meter el mensaje."""
    d = ias_registradas(config).get(ia)
    if not d:
        return "", "Esta IA ya no está en la lista de IAs conectadas.", None
    secretos = _secretos_parley()
    with candado:
        ocultos = [{**m, "texto": redactar_secretos(m["texto"], secretos)} for m in mensajes]
    prompt = redactar_secretos(armar_prompt(d["nombre"], config, ocultos, proyecto, rol, equipo, continuacion), secretos)
    try:
        comando, entrada = argv_personalizado(d, prompt)
    except registro_ias.ErrorRegistro as e:
        return "", str(e), None
    partes = []

    def interpretar(linea):
        partes.append(linea)
        enviar({"t": "texto", "v": linea})

    try:
        error = correr(comando, entrada, enviar, interpretar, marcha=marcha, ia=None)
    except ValueError as e:      # argumento que el sistema no acepta (p. ej. demasiado largo)
        error = f"No pude abrir el programa: {e}"
    error = redactar_secretos(error, secretos) if error else error
    texto = "".join(partes).strip()
    if not error and not texto:
        error = "El programa terminó sin escribir respuesta."
    return texto, error, None


# Reintentos automáticos: solo ante fallos transitorios (saturación, 429, 5xx, silencio) y solo si la IA aún
# no había escrito nada ni usado herramientas (así no se duplica ni se repite trabajo). Esperas en segundos.
ESPERAS_REINTENTO = (2.0, 5.0)
TRANSITORIO = re.compile(r"\b(429|5\d\d)\b|saturad|sobrecarg|overload|rate.?limit|too many requests|"
                         r"dejó de enviar|timed? ?out|temporar|try again|unavailable", re.I)


def es_transitorio(error):
    return bool(error) and bool(TRANSITORIO.search(error))


def correr_turno(conv, ia, salida, al_guardar=None, rol=None, equipo=None, continuacion=None, historial_hasta=None, tarea=None, sub=None):
    """Como _correr_turno, pero si la conversación tiene un espacio Git la IA trabaja en su worktree."""
    rec = None if _TRABAJO_TURNO.get() else espacio_de(conv["id"])
    if rec is None:
        return _correr_turno(conv, ia, salida, al_guardar, rol, equipo, continuacion, historial_hasta, tarea, sub)
    if not espacios_git.existe(rec):     # nunca caer a TRABAJO: la IA tocaría la copia del usuario
        salida({"t": "error", "v": "El espacio Git de esta conversación ya no existe en el disco. "
                                   "Ciérralo en el panel de la rama para seguir."})
        return {"texto": "", "detenido": False, "error": True, "documentos": 0, "tiempo_agotado": False}
    m1 = _TRABAJO_TURNO.set(espacios_git.carpeta_ia(rec))
    m2 = _ESPACIO_GIT.set(rec)
    try:
        return _correr_turno(conv, ia, salida, al_guardar, rol, equipo, continuacion, historial_hasta, tarea, sub)
    finally:
        _ESPACIO_GIT.reset(m2)
        _TRABAJO_TURNO.reset(m1)


def _correr_turno(conv, ia, salida, al_guardar=None, rol=None, equipo=None, continuacion=None, historial_hasta=None, tarea=None, sub=None):
    """Hace hablar a una IA en la conversación y guarda su mensaje. `enviar(evento)` recibe los eventos en vivo
    (inicio, texto, chip, fin…). Devuelve {"texto", "detenido", "error", "documentos", "tiempo_agotado"}. Una IA a la vez por conversación."""
    quien = nombre_ia(ia) or NOMBRES_IA.get(ia, "Gemini")
    id_ = conv["id"]
    chips = []
    contenido = [False]     # ¿la IA ya emitió texto, razonamiento o herramientas en este intento?

    id_turno = secrets.token_hex(4)     # solo local: une los intentos de un mismo turno
    id_conv = hashlib.sha256(str(id_).encode()).hexdigest()[:8]   # no es el id real de la conversación
    marcas = {}             # momentos (monotonic) del intento actual: primer evento y primer texto

    def enviar_y_anotar(evento):
        if evento.get("t") in ("texto", "razonamiento", "chip"):
            contenido[0] = True
            marcas.setdefault("primer_evento", time.monotonic())
            if evento.get("t") == "texto":
                marcas.setdefault("primer_texto", time.monotonic())
        if evento.get("t") == "chip":
            chips.append({"tipo": evento["tipo"], "v": evento["v"]})
        if rol != "auditor" or evento.get("t") != "texto":
            salida(evento)  # el informe del auditor se publica en fin, después de comprobar las citas

    enviar = enviar_y_anotar
    inicio_t = time.monotonic()
    espera_cola = [0.0]     # segundos en la fila de procesos: no cuentan en «segundos» del mensaje
    avisada = [False]

    def avisar_cola(motivo, posicion, a, b):
        avisada[0] = True
        if motivo == "memoria":
            enviar({"t": "cola", "motivo": "memoria", "libre_mb": a, "minimo_mb": b})
        else:
            enviar({"t": "cola", "motivo": "procesos", "posicion": posicion, "activos": a, "tope": b})
    clave = id_ if sub is None else f"{id_}#{sub}"   # `sub`: un turno paralelo de Colmena no espera a los demás
    with turno_de(clave):
        marcha = {"proc": None, "detenido": False, "ia": ia, "t_inicio": time.monotonic()}

        def al_silencio(segundos):
            marcha["silencio_s"] = segundos
            enviar({"t": "silencio", "segundos": segundos})
        marcha["al_silencio"] = al_silencio
        with candado_proc:
            en_marcha[clave] = marcha
        try:
            config = leer_config()
            if rol == "constructor":
                config = dict(config, _tarea_orquestada=tarea)
            elif rol == "planificador":
                config = dict(config, _constructores=tarea, _paralelo=isinstance(tarea, _ConstructoresEnParalelo),
                              _delegado=isinstance(tarea, _AyudantesDelegados))
            elif rol == "integrador":
                config = dict(config, _resumen_delegacion=tarea)
            propias = conv.get("skills_fijas") or []   # skills fijas de esta conversación: se suman a las globales
            if propias:
                config["skills_fijas"] = list(dict.fromkeys([*(config.get("skills_fijas") or []), *propias]))
            pedido = (config.get("aistudio_modelo") or MODELO_AISTUDIO) if quien == NOMBRE_AISTUDIO else \
                "comando propio" if es_personalizada(ia) else \
                config.get(f"{ia}_modelo") or (MODELO_DEEPSEEK if quien == NOMBRE_OPENROUTER else "por defecto")
            esfuerzo = ESFUERZOS.get(config.get(f"{ia}_esfuerzo", ""), "") if ia in ("claude", "codex") else ""
            extra = f" · esfuerzo {esfuerzo}" if esfuerzo else ""
            if quien == NOMBRE_OPENROUTER:
                razon = config.get("deepseek_esfuerzo") or "high"
                extra = " · sin razonamiento" if razon == "none" else f" · razonamiento {ESFUERZOS_DS[razon]}"
            elif quien == NOMBRE_AISTUDIO and config.get("aistudio_esfuerzo"):
                razon = config["aistudio_esfuerzo"]
                extra = " · sin razonamiento" if razon == "none" else f" · razonamiento {razon}"
            enviar({"t": "inicio", "modelo": pedido + extra})
            real = None
            docs = []
            if quien == "Claude" and not CLAUDE:
                texto, error = "", "No encuentro Claude Code. Revisa que `claude --version` funcione en una terminal."
            elif quien == "Gemini" and not AGY:
                texto, error = "", "No encuentro Antigravity CLI (agy). Revisa que `agy --version` funcione en una terminal."
            elif quien == "Codex" and not CODEX:
                texto, error = "", "No encuentro Codex CLI. Revisa que `codex --version` funcione en una terminal."
            else:
                funcion = ((lambda *a, **k: responder_personalizada(ia, *a, **k)) if es_personalizada(ia) else
                           {"Claude": responder_claude, "Codex": responder_codex,
                            NOMBRE_OPENROUTER: responder_deepseek,
                            NOMBRE_AISTUDIO: responder_aistudio}.get(quien, responder_gemini))
                for intento in range(len(ESPERAS_REINTENTO) + 1):
                    contenido[0] = False
                    marcas.clear()
                    extra_rol = {"rol": rol} if rol else {}     # solo se pasa con modo: así las IAs de siempre no cambian
                    if equipo:
                        extra_rol["equipo"] = equipo
                    if continuacion:
                        extra_rol["continuacion"] = continuacion
                    # Solo los CLIs locales (claude, gemini, codex) se ponen en fila: los colegas de solo texto son HTTP ligeros.
                    # La plaza se pide en cada intento (no se retiene mientras se espera el reintento).
                    llegada = time.monotonic()
                    fila = (recursos.COLA.plaza(
                                lambda: recursos.perfil(leer_config().get("recursos"))["procesos"],
                                lambda: marcha["detenido"], avisar_cola,
                                ram_min=lambda: recursos.perfil(leer_config().get("recursos"))["ram_min_mb"])
                            if ia not in IAS_SOLO_TEXTO else nullcontext(True))
                    with fila as plaza:
                        espera_cola[0] += time.monotonic() - llegada
                        if avisada[0]:
                            avisada[0] = False
                            enviar({"t": "cola", "motivo": "fin"})    # ya le toca: la interfaz quita el aviso
                        if not plaza:           # ⏹ mientras esperaba: no se lanza nada
                            texto, error, real = "", None, None
                            break
                        de_pago = (ias_registradas(config).get(ia) or {}).get("plan") == "pago"
                        ticket_cupo = None
                        if de_pago:
                            permitida, est_cupo, ticket_cupo = cupo_pago().reservar()
                            if not permitida:       # la llamada nunca llega a lanzarse
                                enviar({"t": "cupo_agotado", **est_cupo})
                                marcha["cupo_agotado"] = True
                                texto, error, real = control_gasto.texto_cupo_agotado(est_cupo, quien), None, None
                                break
                        for k in ("t_primera_linea", "t_lanzado", "codigo_salida", "entrada_caracteres", "tiempo_agotado",
                                  "procesado_s", "lineas_salida"):
                            marcha.pop(k, None)     # un reintento no hereda las marcas del anterior
                        t_plaza = time.monotonic()
                        texto = error = real = None
                        try:
                            # en un espacio de Mejor de N no se toca TRABAJO: la foto se hace al aplicar
                            foto = (documentos.Instantanea(TRABAJO)
                                    if quien not in SOLO_TEXTO and not _TRABAJO_TURNO.get() else None)
                        except OSError:
                            foto = None
                        if foto is not None:
                            marcha["foto"] = foto
                        fallo_exc = False
                        try:
                            historial = conv["mensajes"] if historial_hasta is None else conv["mensajes"][:historial_hasta]
                            texto, error, real = funcion(config, enviar, historial, marcha, conv.get("proyecto"), **extra_rol)
                        except Exception as exc:
                            fallo_exc = True
                            error = exc     # se registra solo la categoría, nunca el mensaje
                            raise           # conservar la excepción original del proveedor
                        finally:    # también si el proveedor lanza una excepción: queda el intento registrado
                            if de_pago and "t_lanzado" not in marcha:
                                cupo_pago().devolver(ticket_cupo)   # el programa no llegó a arrancar: no se gastó nada
                            marcha.pop("foto", None)
                            if foto is not None:
                                if fallo_exc:
                                    foto.descartar()
                                else:
                                    try:
                                        docs_intento = foto.cerrar(texto_final=texto or "")
                                        if docs_intento:
                                            docs = docs_intento
                                    except Exception:
                                        foto.descartar()
                            registrar_rendimiento({
                                "fecha": time.strftime("%Y-%m-%dT%H:%M:%S"), "turno": id_turno, "conv": id_conv,
                                "ia": ia, "intento": intento + 1,
                                "cola_s": round(t_plaza - llegada, 2),
                                "lanzado_a_primera_linea_s": _delta(marcha.get("t_lanzado"), marcha.get("t_primera_linea")),
                                "hasta_lanzar_s": _delta(t_plaza, marcha.get("t_lanzado")),
                                "hasta_primer_evento_s": _delta(t_plaza, marcas.get("primer_evento")),
                                "hasta_primer_texto_s": _delta(t_plaza, marcas.get("primer_texto")),
                                "total_s": round(time.monotonic() - t_plaza, 2),
                                "entrada_caracteres": marcha.get("entrada_caracteres"),
                                "procesado_s": (round(marcha["procesado_s"], 3)
                                                if "procesado_s" in marcha else None),
                                "lineas_salida": marcha.get("lineas_salida"),
                                "codigo_salida": marcha.get("codigo_salida"),
                                "tiempo_agotado": bool(marcha.get("tiempo_agotado")),
                                "detenido": bool(marcha.get("detenido")),
                                "error": categoria_error(error),
                                "continuacion": continuacion[0] if continuacion else 0})
                    if (not error or texto or contenido[0] or marcha["detenido"] or not es_transitorio(error)
                            or intento >= len(ESPERAS_REINTENTO)):
                        break
                    espera = ESPERAS_REINTENTO[intento]
                    enviar({"t": "reintento", "n": intento + 1, "de": len(ESPERAS_REINTENTO),
                            "espera": espera, "motivo": error[:200]})
                    fin_espera = time.monotonic() + espera
                    while time.monotonic() < fin_espera and not marcha["detenido"]:
                        time.sleep(0.1)
                    if marcha["detenido"]:
                        break
        finally:
            with candado_proc:
                en_marcha.pop(clave, None)
        detenido = marcha["detenido"]
        tiempo_agotado = bool(marcha.get("tiempo_agotado") and not detenido)
        if detenido:
            texto, error = (texto + "\n\n" if texto else "") + "⏹ *Detenido por el usuario.*", None
        if tiempo_agotado:
            max_cont = max(0, int(continuacion[1] if continuacion else MAX_CONTINUACIONES_TIEMPO))
            if max_cont > 0:
                num_cont = continuacion[0] if continuacion else 0
                aviso = (aviso_continuacion_automatica(quien, num_cont + 1, max_cont)
                         if num_cont < max_cont
                         else aviso_limite_continuaciones(quien, max_cont))
            else:
                aviso = aviso_tiempo_agotado(quien)
            if rol in ("planificador", "constructor", "auditor", "integrador") and (not max_cont or (continuacion and continuacion[0] >= max_cont)):
                aviso = "Se agotó el tiempo de esta tarea. Inicia otra ronda orquestada para retomarla."
            texto = (texto + "\n\n" if texto else "") + aviso
            error = None        # ya explicado: no mostrar además el «interrupted» crudo del programa
        if rol == "auditor" and not (error or detenido or tiempo_agotado or marcha.get("cupo_agotado")
                                     or texto.lstrip().startswith("❓")):
            try:
                texto = orquestado.comprobar_auditoria(texto, trabajo_turno())
            except ValueError as e:
                error = str(e)
                texto = ""
        if error and not texto:
            texto = f"⚠️ {quien} devolvió un error:\n{error}"
        # "✓" = el modelo lo confirmó la propia IA; sin ✓ es solo el que pediste.
        modelo = (f"✓ {real}" if real else pedido) + extra
        imagenes = imagenes_de(texto)
        segundos = round(max(0.0, time.monotonic() - inicio_t - espera_cola[0]), 1)
        indice = None
        mensaje = {"autor": quien, "ia": ia, "texto": texto, "chips": chips, "modelo": modelo,
                   "modelo_real": bool(real), "imagenes": imagenes, "segundos": segundos}
        if marcha.get("razonamiento"):
            mensaje["razonamiento"] = marcha["razonamiento"]
        if docs:
            mensaje["documentos"] = docs
        if rol:
            mensaje["rol"] = rol
        if equipo:
            mensaje["equipo"] = list(equipo)
        with candado:
            if id_ in conversaciones:          # se borró mientras respondía: no la resucitamos
                conv["mensajes"].append(mensaje)
                guardar(conv)
                if al_guardar:     # dentro del candado: /reanudar no ve el mensaje sin ver también este aviso
                    al_guardar()
                indice = len(conv["mensajes"]) - 1   # Mejor de N le adjunta luego lo que se aplique
            tiempos = tiempos_de(conv)
    enviar({"t": "fin", "texto": texto, "modelo": modelo, "real": bool(real), "imagenes": imagenes,
            "error": bool(error and texto.startswith("⚠️")), "detenido": detenido, "conv": id_,
            "documentos": docs,
            "segundos": segundos, "tiempos": tiempos})
    return {"texto": texto, "detenido": detenido, "error": bool(error), "documentos": len(docs),
            "tiempo_agotado": tiempo_agotado, "indice": indice, "cupo_agotado": bool(marcha.get("cupo_agotado"))}


def aviso_tiempo_agotado(quien):
    return (f"⏱️ {quien} llegó al límite de {int(TIEMPO_MAXIMO // 60)} minutos y se cortó su turno. "
            f"Lo que hizo en archivos queda guardado, pero la tarea era demasiado grande para un turno: "
            f"pídele un paso más pequeño (por ejemplo, una sola parte) o que continúe desde donde quedó.")


def aviso_continuacion_automatica(quien, siguiente, maximo=MAX_CONTINUACIONES_TIEMPO):
    return (f"⏱️ {quien} llegó al límite de {int(TIEMPO_MAXIMO // 60)} minutos. "
            f"Continúa automáticamente ({siguiente}/{maximo})…")


def aviso_limite_continuaciones(quien, maximo=MAX_CONTINUACIONES_TIEMPO):
    return (f"⏱️ {quien} llegó al límite de {int(TIEMPO_MAXIMO // 60)} minutos tras {maximo} continuaciones "
            f"automáticas y se detuvo para evitar gasto excesivo de tokens. Lo que hizo en archivos queda guardado.\n\n"
            f"❓ ¿Quieres que {quien} siga desde donde se quedó?\n"
            f"🔘 Sí, continuar — retomar la tarea (hasta {maximo} continuaciones más)\n"
            f"🔘 Parar aquí — dejarlo en este punto y revisar lo hecho")


def tiempos_de(conv):
    """Segundos acumulados que ha estado respondiendo cada IA en esta conversación (suma de sus turnos)."""
    total = {}
    for m in conv["mensajes"]:
        if m.get("segundos") is not None:
            total[m["autor"]] = round(total.get(m["autor"], 0) + m["segundos"], 1)
    return total


class Ronda:
    """Una ronda de turnos que corre en el servidor. Guarda sus eventos en memoria para que cualquier
    ventana (también tras recargar) se pueda reenganchar con `esperar(desde)`."""
    def __init__(self, conv, ias, modo="libre", auditor=False):
        self.conv, self.ias = conv, list(ias)
        self.modo = modo if modo in MODOS else "libre"
        if self.modo == "delegado" and self.ias:
            self.ias.append(self.ias[0])     # el coordinador vuelve a hablar al final, para integrar los resultados
        self.roles = roles_de_modo(self.modo, self.ias, auditor)
        self.paralelos = {}       # n -> inicio (monotonic) de los constructores de Colmena que trabajan ahora
        self.equipo = [nombre_ia(x) or x for x in dict.fromkeys(self.ias)]   # el coordinador cuenta una sola vez
        self.reintento = False
        self.eventos = []
        self.nodos = [{"n": n, "ia": ia, "nombre": nombre_ia(ia) or ia,
                       "estado": "espera", "segundos": 0.0, "continuaciones": 0,
                       "herramientas": 0, "modelo": "", "nota": ""}
                      for n, ia in enumerate(self.ias)]
        self.nodo_actual = None
        self.inicio_turno = 0.0
        self.terminada = False
        self.motivo = ""          # fin | pregunta | parada | error
        self.parar = False
        self.desde_turno = 0      # índice del primer evento del turno en curso (lo anterior ya está en el historial)
        self.cond = threading.Condition()

    def emitir(self, ev):
        with self.cond:
            self.eventos.append(ev)
            self._actualizar_grafo(ev)
            self.cond.notify_all()

    def esperar(self, desde, tiempo):
        """Eventos nuevos desde el índice `desde` (espera hasta `tiempo` s si no hay) y si la ronda acabó."""
        with self.cond:
            if len(self.eventos) <= desde and not self.terminada:
                self.cond.wait(tiempo)
            return self.eventos[desde:], self.terminada

    def terminar(self, motivo):
        with self.cond:
            self.motivo, self.terminada = motivo, True
            self.eventos.append({"t": "ronda_fin", "motivo": motivo})
            if self.nodo_actual is not None:
                self._cerrar_nodo("detenido")
            for n in list(self.paralelos):
                self.nodos[n]["estado"] = "detenido"
                self.paralelos.pop(n)
            for nodo in self.nodos:
                if nodo["estado"] == "espera":
                    nodo["estado"], nodo["nota"] = "sin_turno", "La ronda terminó antes de que le tocara."
            self.cond.notify_all()

    def empezar_paralelo(self, n):
        with self.cond:
            self.paralelos[n] = time.monotonic()
            self.nodos[n]["estado"] = "curso"

    def volcar_paralelo(self, n, eventos, estado, nota=""):
        """Un constructor de Colmena terminó: sus eventos entran juntos en el historial (el chat solo sabe pintar un
        turno a la vez) y su nodo del grafo se cierra. Lo anterior ya está guardado en la conversación."""
        with self.cond:
            nodo = self.nodos[n]
            inicio = self.paralelos.pop(n, None)
            segundos = time.monotonic() - inicio if inicio is not None else 0.0
            fin = next((e for e in reversed(eventos) if e.get("t") == "fin"), None)
            if fin:
                nodo["modelo"] = str(fin.get("modelo") or nodo["modelo"])
                segundos = fin.get("segundos", segundos)
            nodo["herramientas"] += sum(1 for e in eventos if e.get("t") == "chip" and e.get("tipo") == "herramienta")
            nodo["segundos"] = round(nodo["segundos"] + segundos, 1)
            nodo["estado"] = estado
            if nota:
                nodo["nota"] = nota
            self.eventos.extend(eventos)
            self.desde_turno = len(self.eventos)
            self.cond.notify_all()

    def turno_guardado(self):
        """El mensaje del turno ya está en el historial: lo que queda hasta aquí (y el «fin» que se emite a
        continuación) no hay que repetírselo a quien se reenganche."""
        with self.cond:
            self.desde_turno = len(self.eventos) + 1

    def _cerrar_nodo(self, estado, segundos=None):
        nodo = self.nodo_actual
        if segundos is None:
            segundos = time.monotonic() - self.inicio_turno
        nodo["segundos"] = round(nodo["segundos"] + segundos, 1)
        nodo["estado"] = estado
        self.nodo_actual = None

    def _actualizar_grafo(self, ev):
        """Se llama bajo self.cond, al añadir el evento al historial de la ronda."""
        t = ev.get("t")
        if t == "turno":
            n = ev.get("n")
            if isinstance(n, int) and 0 <= n < len(self.nodos):
                nodo = self.nodos[n]
                self.nodo_actual = nodo
                self.inicio_turno = time.monotonic()
                nodo["estado"] = "curso"
                nodo["continuaciones"] = max(nodo["continuaciones"], ev.get("continuacion", 0))
        elif t == "omitido":
            for nodo in self.nodos:
                if nodo["ia"] == ev.get("ia") and nodo["estado"] == "espera":
                    nodo["estado"], nodo["nota"] = "omitido", str(ev.get("motivo") or "")
                    break
        elif self.nodo_actual is not None:
            nodo = self.nodo_actual
            if t == "chip" and ev.get("tipo") == "herramienta":
                nodo["herramientas"] += 1
            elif t == "fin":
                nodo["modelo"] = str(ev.get("modelo") or nodo["modelo"])
                estado = "detenido" if ev.get("detenido") else "error" if ev.get("error") else "ok"
                self._cerrar_nodo(estado, ev.get("segundos"))
            elif t == "error":
                nodo["nota"] = str(ev.get("v") or "")[:200]
                self._cerrar_nodo("error")

    def grafo(self):
        """Foto coherente de los turnos, independiente del volumen del chat."""
        with self.cond:
            nodos = [dict(nodo, rol=rol or "") for nodo, rol in zip(self.nodos, self.roles)]
            if self.nodo_actual is not None:
                actual = nodos[self.nodo_actual["n"]]
                transcurrido = time.monotonic() - self.inicio_turno
                actual["segundos"] = round(actual["segundos"] + transcurrido, 1)
            for n, inicio in self.paralelos.items():
                nodos[n]["segundos"] = round(nodos[n]["segundos"] + time.monotonic() - inicio, 1)
            return {"modo": self.modo, "activa": not self.terminada, "motivo": self.motivo, "nodos": nodos}

    def resumen(self):
        with self.cond:
            return {"activa": not self.terminada, "ias": self.ias, "desde": self.desde_turno,
                    "motivo": self.motivo, "modo": self.modo}


class _ConstructoresEnParalelo(list):
    """Lista de constructores que el planificador debe repartir sabiendo que trabajarán a la vez."""


class _AyudantesDelegados(_ConstructoresEnParalelo):
    """Ayudantes de un coordinador: él reparte el trabajo y después integra lo que le devuelvan."""


def _colmena_constructores(ronda, conv, plan, fallidas):
    """Corre las tareas del plan por oleadas: las independientes a la vez (con tope de MAX_COLMENA en todo el
    servidor), las que dependen de otras cuando terminan sus requisitos. Los eventos de cada constructor se
    guardan aparte y entran juntos en la ronda al acabar. Devuelve «parada», «pregunta», «error» o None."""
    niveles = orquestado.grupos(plan)
    resultado = None
    max_cont = max(0, int(MAX_CONTINUACIONES_TIEMPO))
    hechos = {}

    def trabajar(n, tarea):
        ia = ronda.ias[n]
        buf = [{"t": "turno", "ia": ia, "n": n, "de": len(ronda.ias), "rol": "constructor"}]
        pauta = orquestado.DEPARTAMENTOS[tarea["departamento"]]
        try:
            with hilos_colmena:
                if ronda.parar:
                    hechos[n] = (None, buf)
                    return
                ronda.empezar_paralelo(n)
                # Sin continuación automática: tras el primer corte por tiempo la tarea se da por no completada.
                r = correr_turno(conv, ia, buf.append, rol="constructor", equipo=ronda.equipo,
                                 tarea=f'{tarea["tarea"]}\n{tarea["departamento"]}: {pauta}', sub=f"c{n}",
                                 **({"continuacion": (max_cont, max_cont)} if max_cont else {}))
            hechos[n] = (r, buf)
        except Exception as e:   # un fallo de un constructor no puede tumbar a los demás
            buf.append({"t": "error", "v": f"El turno falló: {e}"})
            hechos[n] = ({"texto": "", "error": True, "detenido": False}, buf)

    for nivel in range(1, max(niveles) + 1):
        lote = []
        for n, (tarea, nv) in enumerate(zip(plan, niveles), 1):
            if nv != nivel:
                continue
            if ronda.parar:
                break
            if fallidas.intersection(tarea["depende_de"]):
                ronda.emitir({"t": "omitido", "ia": ronda.ias[n], "motivo": "Falló una tarea previa necesaria."})
                fallidas.add(n)
                resultado = resultado or "error"
                continue
            lote.append((n, tarea))
        hilos = [threading.Thread(target=trabajar, args=par, daemon=True) for par in lote]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        for n, _ in lote:
            r, buf = hechos[n]
            if r is None:                      # ⏹ llegó antes de que le tocara un hueco
                ronda.volcar_paralelo(n, [], "detenido")
                resultado = "parada"
                continue
            fallo = r["error"] or r.get("tiempo_agotado") or r.get("cupo_agotado")
            estado = "detenido" if r["detenido"] else "error" if fallo else "ok"
            nota = ""
            if fallo and not r["detenido"]:
                nota = fallo if isinstance(fallo, str) else "El turno no completó su tarea."
                buf.append({"t": "error", "v": nota})
                fallidas.add(n)
                resultado = resultado if resultado == "parada" else "error"
            ronda.volcar_paralelo(n, buf, estado, nota)
            if r["detenido"]:
                resultado = "parada"
            elif r["texto"].strip().startswith("❓") and resultado != "parada":
                resultado = "pregunta"
        if ronda.parar:
            resultado = "parada"
        if resultado in ("parada", "pregunta"):
            break
    return resultado


def _resumen_delegacion(ronda, plan):
    """Qué pasó con cada tarea delegada, para que el coordinador no dé por hecho lo que falló o no llegó a correr."""
    estados = {"ok": "completada", "error": "falló", "detenido": "se detuvo", "omitido": "no se ejecutó",
               "sin_turno": "no se ejecutó", "espera": "no se ejecutó", "curso": "no terminó"}
    lineas = []
    for n, tarea in enumerate(plan, 1):
        nodo = ronda.nodos[n]
        nota = f" ({nodo['nota']})" if nodo.get("nota") else ""
        lineas.append(f"- Tarea {n} · {nodo['nombre']}: {estados.get(nodo['estado'], nodo['estado'])}{nota}. "
                      f"Pedido: {tarea['tarea']}")
    return "\n".join(lineas)


def ejecutar_ronda(ronda, conv):
    """Hace hablar a las IAs en orden. Si una pregunta con ❓ las demás esperan; ⏹ corta la ronda entera."""
    motivo = "fin"
    hubo_cambios = ronda.reintento  # un reintento de revisor ya pasó el filtro en su ronda original
    motivo_omision = "No hubo cambios que revisar."
    plan = []
    fallidas = set()
    try:
        for n, ia in enumerate(ronda.ias):
            if ronda.parar:
                motivo = "parada"
                break
            with ronda.cond:
                ronda.desde_turno = len(ronda.eventos)
            rol = ronda.roles[n]
            if rol == "auditor" and fallidas:
                ronda.emitir({"t": "omitido", "ia": ia, "motivo": "Hay tareas sin completar."})
                continue
            if ronda.modo in MODOS_PARALELOS and rol == "constructor":
                # Todos los constructores se reparten de una vez, al llegar al primero; el resto ya está hecho.
                if n == ronda.roles.index("constructor"):
                    resultado = _colmena_constructores(ronda, conv, plan, fallidas)
                    if resultado in ("parada", "pregunta"):
                        motivo = resultado
                        break
                    if resultado == "error":
                        motivo = "error"
                continue
            asignacion = {}
            if rol == "planificador":
                nombres = [nombre for nombre, papel in zip(ronda.equipo, ronda.roles) if papel == "constructor"]
                asignacion["tarea"] = (_AyudantesDelegados(nombres) if ronda.modo == "delegado" else
                                       _ConstructoresEnParalelo(nombres) if ronda.modo == "colmena" else nombres)
            if rol == "integrador":
                asignacion["tarea"] = _resumen_delegacion(ronda, plan)
            if rol == "constructor":
                tarea = plan[n - 1]
                if fallidas.intersection(tarea["depende_de"]):
                    ronda.emitir({"t": "omitido", "ia": ia, "motivo": "Falló una tarea previa necesaria."})
                    fallidas.add(n)
                    continue
                pauta = orquestado.DEPARTAMENTOS[tarea["departamento"]]
                asignacion["tarea"] = f'{tarea["tarea"]}\n{tarea["departamento"]}: {pauta}'
            if rol == "revisor" and ronda.modo == "revisar" and not hubo_cambios:
                ronda.emitir({"t": "omitido", "ia": ia, "motivo": motivo_omision})
                continue
            max_cont = max(0, int(MAX_CONTINUACIONES_TIEMPO))
            continuacion = 0
            detener_ronda = False
            while True:
                if ronda.parar:
                    motivo = "parada"
                    detener_ronda = True
                    break
                with ronda.cond:
                    ronda.desde_turno = len(ronda.eventos)
                ev_turno = {"t": "turno", "ia": ia, "n": n, "de": len(ronda.ias), "rol": rol or ""}
                if continuacion:
                    ev_turno["continuacion"] = continuacion
                    ev_turno["max_continuaciones"] = max_cont
                ronda.emitir(ev_turno)
                extra_cont = {"continuacion": (continuacion, max_cont)} if continuacion else {}
                r = correr_turno(conv, ia, ronda.emitir, al_guardar=ronda.turno_guardado, rol=rol,
                                 equipo=ronda.equipo, **asignacion, **extra_cont)
                if rol == "ejecutor":
                    hubo_cambios = hubo_cambios or bool(r["documentos"]) or "```" in r["texto"]
                    motivo_omision = "El ejecutor falló." if (not hubo_cambios and r["error"]) else "No hubo cambios que revisar."
                if r["detenido"] or ronda.parar:
                    motivo = "parada"
                    detener_ronda = True
                    break
                if r["texto"].strip().startswith("❓"):
                    motivo = "pregunta"
                    detener_ronda = True
                    break
                if r.get("tiempo_agotado") and max_cont > 0:
                    if continuacion < max_cont:
                        with candado:
                            existe = conv["id"] in conversaciones
                        if not existe:
                            detener_ronda = True
                            break
                        continuacion += 1
                        continue
                    if ronda.modo in MODOS_ORQUESTADOS:
                        break  # la tarea fallida bloquea sus dependientes
                    motivo = "pregunta"
                    detener_ronda = True
                    break
                break
            if detener_ronda:
                break
            if ronda.modo in MODOS_ORQUESTADOS:
                fallo = r["error"] or r.get("tiempo_agotado") or r.get("cupo_agotado")
                if rol == "auditor" and not fallo:
                    veredicto = r["texto"].partition(" ")[0]
                    with ronda.cond:
                        ronda.nodos[n]["nota"] = r["texto"][:1600]
                    if veredicto == "FAIL":
                        fallo = r["texto"][:1600]
                plan_invalido = False
                if rol == "planificador" and not fallo:
                    try:
                        plan = orquestado.leer_plan(r["texto"], ronda.roles.count("constructor"))
                    except ValueError as e:
                        fallo = str(e)
                        plan_invalido = True
                        with candado:     # que el chat guardado siga mostrando el plan como rechazado
                            i = r.get("indice")
                            if i is not None and conv["id"] in conversaciones and i < len(conv["mensajes"]):
                                conv["mensajes"][i]["plan_rechazado"] = True
                                guardar(conv)
                    else:
                        with ronda.cond:
                            for nodo, tarea, grupo in zip(ronda.nodos[1:], plan, orquestado.grupos(plan)):
                                nodo.update(tarea)
                                if ronda.modo in MODOS_PARALELOS:
                                    nodo["grupo"] = grupo
                if fallo:
                    nota = fallo if isinstance(fallo, str) else "El turno no completó su tarea."
                    with ronda.cond:
                        ronda.nodos[n].update(estado="error", nota=nota)
                    ronda.emitir({"t": "error", "v": nota, **({"plan_rechazado": True} if plan_invalido else {})})
                    fallidas.add(n)
                    motivo = "error"
                    if rol == "planificador":
                        break
    except Exception as e:   # no dejar la ronda colgada ni la ventana esperando
        ronda.emitir({"t": "error", "v": f"La ronda falló: {e}"})
        motivo = "error"
    ronda.terminar(motivo)


def ejecutar_mejor_de_n(ronda, conv, id_, espacios, proyecto):
    """Las IAs hacen la misma tarea una detrás de otra, cada una en su espacio y sin ver las respuestas de las
    demás. Al final se ofrecen las propuestas terminadas; ⏹ corta la IA en curso y deja las ya hechas."""
    motivo = "fin"
    hechas = {}
    with candado:
        hasta = len(conv["mensajes"])      # todas ven el historial hasta el mensaje del usuario, no más
    try:
        # Sin bubblewrap (Windows, sin bwrap o desactivado) y con las IAs propias, que no pasan por el sandbox,
        # la copia separa el trabajo pero nada impide escribir fuera de ella: que el usuario lo sepa.
        sin_barrera = ronda.ias if not aislamiento.diagnostico().get("activo") else \
            [i for i in ronda.ias if es_personalizada(i)]
        if sin_barrera:
            ronda.emitir({"t": "aviso_aislamiento", "ias": sin_barrera})
        for n, ia in enumerate(ronda.ias):
            if ronda.parar:
                motivo = "parada"
                break
            esp = espacios[ia]
            with ronda.cond:
                ronda.desde_turno = len(ronda.eventos)
            ronda.emitir({"t": "espacio", "ia": ia, "tipo": esp.tipo})
            ronda.emitir({"t": "turno", "ia": ia, "n": n, "de": len(ronda.ias), "rol": ""})
            marca = _TRABAJO_TURNO.set(esp.ruta)
            try:
                r = correr_turno(conv, ia, ronda.emitir, al_guardar=ronda.turno_guardado, equipo=ronda.equipo,
                                 historial_hasta=hasta)
            finally:
                _TRABAJO_TURNO.reset(marca)
            if r["detenido"] or ronda.parar:     # lo que dejó a medias no se ofrece
                motivo = "parada"
                break
            hechas[ia] = r.get("indice")
        propuestas = []
        for ia in hechas:
            try:
                propuestas.append({"ia": ia, "cambios": mejor_de_n.diferencias(espacios[ia])})
            except (OSError, mejor_de_n.ErrorEspacio) as e:
                ronda.emitir({"t": "error", "v": f"No pude leer la propuesta de {nombre_ia(ia) or ia}: {e}"})
        for ia, esp in espacios.items():
            if ia not in hechas:
                mejor_de_n.limpiar(esp)
        if propuestas:
            with candado_mejores:
                mejores[id_] = {"conv": conv["id"], "proyecto": proyecto,
                                "espacios": {ia: espacios[ia] for ia in hechas}, "mensajes": hechas}
            ronda.emitir({"t": "mejor_de_n_listo", "id": id_, "propuestas": propuestas})
    except Exception as e:   # no dejar la ronda colgada ni espacios huérfanos
        for esp in espacios.values():
            mejor_de_n.limpiar(esp)
        with candado_mejores:
            mejores.pop(id_, None)
        ronda.emitir({"t": "error", "v": f"Mejor de N falló: {e}"})
        motivo = "error"
    ronda.terminar(motivo)


def carpeta_proyecto(rel):
    """Carpeta de proyecto (relativa) dentro de la carpeta de trabajo: ni la raíz, ni ocultas, ni fuera."""
    raiz = TRABAJO.resolve()
    proyecto = (raiz / rel.strip()).resolve() if isinstance(rel, str) and rel.strip() and "\x00" not in rel else None
    try:
        partes = proyecto.relative_to(raiz).parts if proyecto else ()
    except ValueError:
        partes = ()
    if not partes or any(x.startswith(".") for x in partes) or not proyecto.is_dir():
        raise ErrorPeticion(400, "Elige una carpeta de proyecto que exista dentro de la carpeta de trabajo.")
    return proyecto


# ---- Modo Estudiante ----------------------------------------------------------------------------------
def carpeta_estudio():
    """Dónde se guardan las rutas de estudio (CHAT_IAS_ESTUDIO la cambia, sobre todo para las pruebas)."""
    otra = os.environ.get("CHAT_IAS_ESTUDIO")
    return Path(otra) if otra else CARPETA / "estudio"


def _quitar_conversacion_oculta(id_):
    """Borra del disco y de la memoria la conversación interna de una ruta de estudio."""
    with candado:
        carpeta_convs = carpeta_conversaciones()
        try:
            (carpeta_convs / f"{id_}.json").unlink()
        except OSError:
            pass
        conversaciones.pop(id_, None)
        _eliminar_indice_conv(carpeta_convs, id_)


def crear_ruta_estudio(carpeta, ia, salida):
    """Arma una ruta de estudio con las fuentes de `carpeta` (relativa a la carpeta de trabajo).
    La IA corre en una conversación oculta (con cupos, permisos y aislamiento de siempre) y con un rol de solo
    lectura; el servidor valida su JSON, copia él mismo los fragmentos citados y borra la conversación."""
    config_reg = leer_config()
    if ia not in ias_validas(config_reg):
        raise ErrorPeticion(400, "La IA no es válida.")
    if not ias_registradas(config_reg)[ia]["activa"]:
        raise ErrorPeticion(400, f"{nombre_ia(ia, config_reg)} está desactivada. Actívala en Ajustes › IAs conectadas.")
    exigir_consentimiento_terceros([ia])
    base = carpeta_proyecto(carpeta)
    rel = base.relative_to(TRABAJO.resolve()).as_posix()
    info_fuentes = {}
    try:
        fuentes = estudio.leer_fuentes(TRABAJO, rel, info_fuentes)
    except ValueError as e:
        raise ErrorPeticion(400, str(e)) from e
    if not fuentes:
        raise ErrorPeticion(400, "No encuentro archivos de estudio (texto, código, docx, xlsx, pptx…) en esa carpeta.")
    with candado:
        conv = nueva_conversacion()
        conv["oculta"] = True
        conv["mensajes"].append({"autor": "Tú", "texto": estudio.pedir_temario(fuentes),
                                 "imagenes": [], "archivos": [], "chips": []})
    try:
        cob = estudio.cobertura(fuentes, info_fuentes)
        salida({"t": "estudio", "conv": conv["id"], "archivos": len(fuentes), "cobertura": cob})   # con el id, la interfaz puede parar (⏹)
        resultado = correr_turno(conv, ia, salida, rol="consejero")
        if resultado.get("detenido"):
            raise ErrorPeticion(409, "Se detuvo la preparación de la ruta.")
        if resultado.get("error") or resultado.get("cupo_agotado") or resultado.get("tiempo_agotado"):
            raise ErrorPeticion(502, resultado.get("texto", "")[:300] or "La IA no pudo armar el temario.")
        try:
            lecciones = estudio.leer_temario(resultado.get("texto", ""), fuentes)
        except ValueError as e:
            raise ErrorPeticion(422, f"El temario de la IA no es válido: {e}") from e
        return estudio.guardar_ruta(carpeta_estudio(), rel, ia, lecciones, cob)
    finally:
        _quitar_conversacion_oculta(conv["id"])


# ---- Espacios Git -------------------------------------------------------------------------------------
def _vista_espacio(rec, detalle=True):
    """Lo que ve la interfaz: nunca rutas internas del gitdir."""
    vista = {"rama": rec["rama"], "proyecto": rec.get("proyecto") or "",
             "repo": _rel_trabajo(rec["repo"]), "ruta": rec["ruta"], "creado": rec.get("creado"),
             "sucio_al_crear": bool(rec.get("sucio_al_crear")), "pr_url": rec.get("pr_url"),
             "publicado": rec.get("publicado"), "existe": espacios_git.existe(rec)}
    if detalle and vista["existe"]:
        try:
            lista = espacios_git.cambios(rec)
            vista["huella"] = espacios_git.huella(rec, lista)
            vista["cambios_total"] = len(lista)
            vista["cambios"] = lista[:espacios_git.MAX_CAMBIOS]
            vista["commits"] = espacios_git.commits(rec)
            vista["remoto"] = espacios_git.remoto(rec)
        except (mejor_de_n.ErrorEspacio, OSError, subprocess.SubprocessError) as e:
            vista["error"] = str(e)
        vista["gh"] = bool(shutil.which("gh"))
    return vista


def _rel_trabajo(ruta):
    try:
        return Path(ruta).resolve().relative_to(TRABAJO.resolve()).as_posix()
    except ValueError:
        return str(ruta)


def _espacio_o_404(conv_id):
    rec = espacio_de(conv_id)
    if not rec:
        raise ErrorPeticion(404, "Esta conversación no tiene un espacio Git.")
    return rec


def _actualizar_espacio(conv_id, **campos):
    reg = registro_espacios()
    with candado_espacios:
        rec = reg.datos.get(str(conv_id))
        if rec:
            rec.update(campos)
            reg.guardar()


def crear_espacio_git(conv, rel, nombre=None):
    proyecto = carpeta_proyecto(rel)
    _exigir_sin_ronda_activa(conv["id"])
    if espacio_de(conv["id"]):
        raise ErrorPeticion(409, "Esta conversación ya tiene un espacio Git.")
    titulo = nombre if isinstance(nombre, str) and nombre.strip() else (conv.get("titulo_fijo") or
                                                                        titulo_de(conv["mensajes"]))
    try:
        rec = espacios_git.crear(proyecto, conv["id"], titulo[:80], raiz_permitida=TRABAJO)
    except (mejor_de_n.ErrorEspacio, OSError, subprocess.SubprocessError) as e:
        raise ErrorPeticion(400, str(e))
    reg = registro_espacios()
    with candado_espacios:
        if str(conv["id"]) in reg.datos:      # otra ventana se adelantó
            otro = True
        else:
            otro = False
            reg.datos[str(conv["id"])] = rec
            reg.guardar()
    if otro:
        espacios_git.cerrar(rec, borrar_rama=True)
        raise ErrorPeticion(409, "Esta conversación ya tiene un espacio Git.")
    return _vista_espacio(rec)


def _con_espacio(conv_id, hacer):
    """Ejecuta una operación de Git del espacio sin ninguna IA trabajando en esa conversación."""
    rec = _espacio_o_404(conv_id)
    _exigir_sin_ronda_activa(conv_id)
    cerrojo = turno_de(conv_id)
    if not cerrojo.acquire(blocking=False):
        raise ErrorPeticion(409, "Hay una IA respondiendo en esta conversación. Espera a que termine.")
    try:
        if not espacios_git.existe(rec):
            raise ErrorPeticion(409, "El espacio ya no existe en el disco: ciérralo.")
        return hacer(rec)
    except (mejor_de_n.ErrorEspacio, OSError) as e:
        raise ErrorPeticion(400, str(e))
    except subprocess.TimeoutExpired:
        raise ErrorPeticion(504, "Git tardó demasiado en responder.")
    finally:
        cerrojo.release()


def commit_espacio_git(conv_id, mensaje, huella=None):
    def hacer(rec):
        sha = espacios_git.commit(rec, mensaje if isinstance(mensaje, str) else "",
                                  huella if isinstance(huella, str) else None)
        return {"ok": True, "sha": sha, "espacio": _vista_espacio(rec)}
    return _con_espacio(conv_id, hacer)


def publicar_espacio_git(conv_id, titulo, cuerpo):
    def hacer(rec):
        r = espacios_git.publicar(rec, titulo if isinstance(titulo, str) else "",
                                  cuerpo if isinstance(cuerpo, str) else "")
        _actualizar_espacio(conv_id, pr_url=r["url"], publicado=int(time.time()))
        rec.update(pr_url=r["url"], publicado=int(time.time()))
        return {"ok": True, **r, "espacio": _vista_espacio(rec)}
    return _con_espacio(conv_id, hacer)


def diff_espacio_git(conv_id, ruta):
    rec = _espacio_o_404(conv_id)
    try:
        return espacios_git.diff(rec, ruta)
    except mejor_de_n.ErrorEspacio as e:
        raise ErrorPeticion(400, str(e))


def cerrar_espacio_git(conv_id, borrar_rama=False):
    def hacer(rec):
        espacios_git.cerrar(rec, borrar_rama=borrar_rama)
        reg = registro_espacios()
        with candado_espacios:
            reg.datos.pop(str(conv_id), None)
            reg.guardar()
        return {"ok": True}
    rec = _espacio_o_404(conv_id)
    if not espacios_git.existe(rec):        # ya no está en el disco: basta con olvidarlo
        reg = registro_espacios()
        with candado_espacios:
            reg.datos.pop(str(conv_id), None)
            reg.guardar()
        return {"ok": True}
    return _con_espacio(conv_id, hacer)


def _mejor(id_, ia=None):
    with candado_mejores:
        m = mejores.get(str(id_ or ""))
    if not m:
        raise ErrorPeticion(404, "Esa comparación ya no existe: se aplicó, se descartó o se reinició Parley.")
    if ia is not None and ia not in m["espacios"]:
        raise ErrorPeticion(404, "Esa IA no tiene propuesta en esta comparación.")
    return m


LIMITE_DIFF = 200 * 1024


def _lado_diff(raiz, ruta):
    """(texto, tamaño); texto None si es binario, no UTF-8 o pasa de LIMITE_DIFF."""
    leido = mejor_de_n._leer_seguro(raiz, ruta)
    if leido is None:
        return "", 0
    datos = leido[0]
    if len(datos) > LIMITE_DIFF or b"\0" in datos:
        return None, len(datos)
    try:
        return datos.decode("utf-8"), len(datos)
    except UnicodeDecodeError:
        return None, len(datos)


def diff_mejor_de_n(id_, ia, ruta):
    m = _mejor(id_, ia)
    esp = m["espacios"][ia]
    if ruta not in {c["ruta"] for c in mejor_de_n.diferencias(esp)}:
        raise ErrorPeticion(404, "Ese archivo no cambió en esta propuesta.")
    try:
        (antes, t_antes), (despues, t_despues) = _lado_diff(m["proyecto"], ruta), _lado_diff(esp.ruta, ruta)
    except mejor_de_n.ErrorEspacio as e:
        raise ErrorPeticion(400, str(e))
    if antes is None or despues is None:   # se aplicaría igual: la interfaz debe decirlo y dar el tamaño
        return {"binario": True, "tamano_antes": t_antes, "tamano_despues": t_despues}
    return {"antes": antes, "despues": despues}


def aplicar_mejor_de_n(id_, ia, forzar=False):
    """Devuelve {"conflictos": [...]} sin tocar nada si el usuario cambió esos archivos y no se fuerza."""
    with candado_mejores:      # se reclama: un segundo aplicar o un descartar a la vez ven 404
        m = mejores.pop(str(id_ or ""), None)
    if not m:
        raise ErrorPeticion(404, "Esa comparación ya no existe: se aplicó, se descartó o se reinició Parley.")
    devolver = True
    try:
        if ia not in m["espacios"]:
            raise ErrorPeticion(404, "Esa IA no tiene propuesta en esta comparación.")
        _exigir_sin_ronda_activa(m["conv"])
        esp = m["espacios"][ia]
        with turno_de(m["conv"]):     # mientras se aplica no empieza ningún turno en esta conversación
            try:
                foto = documentos.Instantanea(TRABAJO)
            except OSError:
                foto = None
            try:
                cambios = mejor_de_n.aplicar(esp, m["proyecto"], forzar=forzar)
            except mejor_de_n.ErrorConflicto as e:
                if foto is not None:
                    foto.descartar()
                return {"conflictos": e.choques}
            except mejor_de_n.ErrorEspacio as e:
                if foto is not None:
                    foto.descartar()
                raise ErrorPeticion(400, str(e))
            except Exception:
                if foto is not None:
                    foto.descartar()
                raise
            docs = []
            if foto is not None:
                try:
                    docs = foto.cerrar()
                except Exception:
                    foto.descartar()
        devolver = False
        indice = m["mensajes"].get(ia)
        if docs and indice is not None:      # así «revertir ronda» deshace también lo aplicado
            with candado:
                conv = conversaciones.get(m["conv"])
                if conv and indice < len(conv["mensajes"]) and conv["mensajes"][indice].get("ia") == ia:
                    conv["mensajes"][indice]["documentos"] = docs
                    guardar(conv, tocar=False)
        for e in m["espacios"].values():
            mejor_de_n.limpiar(e)
        return {"ok": True, "cambios": cambios, "documentos": docs}
    finally:
        if devolver:
            with candado_mejores:
                mejores.setdefault(str(id_), m)


def descartar_mejor_de_n(id_):
    with candado_mejores:
        m = mejores.pop(str(id_ or ""), None)
    for esp in (m or {}).get("espacios", {}).values():
        mejor_de_n.limpiar(esp)
    return {"ok": True}


def ocultar(texto, clave):
    """Tapa la clave en un texto de error; con clave vacía no toca nada (replace("") rellenaría de ***)."""
    return texto.replace(clave, "***") if clave else texto


def ronda_de(id_):
    with candado_rondas:
        return rondas.get(str(id_ or ""))


def _exigir_sin_ronda_activa(conv_id):
    if conv_id in respondiendo():
        raise ErrorPeticion(409, "Hay una IA respondiendo en esta conversación. Espera a que termine.")
    r = ronda_de(conv_id)
    if r and not r.terminada:
        raise ErrorPeticion(409, "Hay una ronda en curso en esta conversación. Espera a que termine.")


def _rondas_de_conversacion(mensajes):
    rondas_lista = []
    actual = None
    for idx, m in enumerate(mensajes or ()):
        if not isinstance(m, dict):
            continue
        autor = m.get("autor")
        if autor == "Sistema":
            continue
        if autor == "Tú":
            actual = {"indices": {idx}, "mensajes": []}
            rondas_lista.append(actual)
        else:
            if actual is None:
                actual = {"indices": set(), "mensajes": []}
                rondas_lista.append(actual)
            actual["indices"].add(idx)
            actual["mensajes"].append(m)
    return rondas_lista


def _seleccionar_ronda(conv, datos):
    mensajes = conv.get("mensajes") or []
    rondas_lista = _rondas_de_conversacion(mensajes)
    if datos.get("mensaje_idx") is not None:
        idx = datos.get("mensaje_idx")
        if type(idx) is not int or not (0 <= idx < len(mensajes)):
            raise ErrorPeticion(400, "«mensaje_idx» no es válido.")
        for num, r in enumerate(rondas_lista, 1):
            if idx in r["indices"]:
                return num, r["mensajes"]
        raise ErrorPeticion(400, "Ese mensaje no pertenece a ninguna ronda.")
    if datos.get("ronda") is not None:
        num = datos.get("ronda")
        if type(num) is not int or not (1 <= num <= len(rondas_lista)):
            raise ErrorPeticion(400, "Número de ronda no válido.")
        return num, rondas_lista[num - 1]["mensajes"]
    if not rondas_lista:
        return 0, []
    return len(rondas_lista), rondas_lista[-1]["mensajes"]


class ErrorPeticion(Exception):
    def __init__(self, codigo, mensaje, tipo=None):
        super().__init__(mensaje)
        self.codigo = codigo
        self.tipo = tipo      # opcional: identificador estable para que la página decida qué hacer (campo «codigo» del JSON)


def exigir_consentimiento_terceros(ias):
    """428 si alguna IA envía la conversación a un proveedor externo y el usuario no lo ha aceptado."""
    if any(i in IAS_SOLO_TEXTO for i in ias) and leer_config().get("consentimiento_terceros") is not True:
        raise ErrorPeticion(428, "Antes de usar OpenRouter free o Gemini AI Studio tienes que aceptar que el texto "
                                 "de la conversación se envíe a un proveedor externo.", tipo="consentimiento_terceros")


# Cabeceras de seguridad para todo lo que sirve el chat.
# CSP: solo scripts y estilos propios (nada en línea ni de fuera) y la página no se puede meter en un marco
# de otra web (así nadie te engaña para pulsar «Sin restricciones» sin verlo).
# Logos de las IAs y avatares propios: ruta pública -> archivo en iconos/ias/ (lista cerrada).
LOGOS_IA = {f"/iconos/ias/{n}.svg": f"{n}.svg" for n in ("claude", "gemini", "codex", "openrouter", "aistudio", "tu", "sistema")}

SCRIPTS_PROPIOS = frozenset({
    "tema-inicial.js", "app.js", "panel-documentos.js",
    "avisos-uso.js", "apariencia.js", "skills-fijas.js", "quien-chips.js", "i18n.js",
    "skills-carpetas.js", "microfono.js", "pwa.js", "diff-vista.js", "espacio-git.js", "estudio.js",
})

# Archivos estáticos públicos de la PWA (sin datos privados): el navegador los pide sin cookie
# al comprobar la instalabilidad o actualizar el service worker.
PWA_PUBLICOS = {
    "/manifest.webmanifest": Path("manifest.webmanifest"),
    "/sw.js": Path("sw.js"),
    "/iconos/chat-ias-192.png": Path("iconos") / "chat-ias-192.png",
    "/iconos/chat-ias-512.png": Path("iconos") / "chat-ias-512.png",
}

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
RE_ESTATICO_CON_HASH = re.compile(r"-[A-Z0-9]{8}\.(?:js|mjs|css|woff2|svg|png|jpg|jpeg|webp)$")
CACHE_INMUTABLE = "private, max-age=31536000, immutable"


class Manejador(BaseHTTPRequestHandler):
    def _cabeceras_seguridad(self, cache="no-store"):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", cache)

    def _json(self, datos, codigo=200):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self._cabeceras_seguridad()
        self.end_headers()
        self.wfile.write(cuerpo)

    def _error(self, codigo, mensaje, tipo=None):
        self._json({"error": mensaje, **({"codigo": tipo} if tipo else {})}, codigo)

    def _archivo(self, ruta, cuerpo=None, cache="no-store"):
        if cuerpo is None:
            if not ruta.is_file():
                return self._error(404, "No existe.")
            cuerpo = ruta.read_bytes()
        self.send_response(200)
        tipo = TIPOS.get(ruta.suffix.lower(), "application/octet-stream")
        self.send_header("Content-Type", tipo + ("; charset=utf-8" if tipo.startswith("text") else ""))
        self.send_header("Content-Length", str(len(cuerpo)))
        self._cabeceras_seguridad(cache=cache)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _descarga(self, ruta):
        if not ruta.is_file():
            return self._error(404, "No existe.")
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        visible = re.sub(r"^\d+_", "", ruta.name)    # sin el prefijo numérico que pone /subir
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(visible)}")
        self.send_header("Content-Length", str(ruta.stat().st_size))
        self._cabeceras_seguridad()
        self.end_headers()
        with open(ruta, "rb") as f:   # por trozos: puede pesar cientos de MB
            try:
                shutil.copyfileobj(f, self.wfile, 1 << 20)
            except OSError:
                pass   # el navegador canceló la descarga

    # ----- quién puede hablar con el servidor -----

    def _host_valido(self):
        """Solo 127.0.0.1 o localhost con nuestro puerto. Frena el «DNS rebinding»: un dominio ajeno
        que el atacante hace apuntar a 127.0.0.1 para leer el chat desde su web."""
        return self.headers.get("Host", "") in (f"127.0.0.1:{PUERTO}", f"localhost:{PUERTO}")

    def _con_sesion(self):
        """Trae la cookie que solo da el enlace del lanzador."""
        nombre, valor = cookie_de_sesion()
        for trozo in self.headers.get("Cookie", "").split(";"):
            n, _, v = trozo.strip().partition("=")
            if n == nombre and secrets.compare_digest(v.encode("utf-8"), valor.encode("utf-8")):
                return True
        return False

    def _canjear_secreto(self, ruta, consulta):
        """Cambia el secreto del enlace por la cookie y redirige a la misma página sin él."""
        if not canjear_enlace_unico(consulta["t"][-1]):
            return self._error(
                403,
                "Enlace no válido o caducado. Cierra esta pestaña y vuelve a abrir Parley desde su icono en Inicio o con el lanzador.",
            )
        resto = [(k, v) for k, vs in consulta.items() if k != "t" for v in vs]
        # Solo rutas del propio servidor: sin «//» (redirección a otro sitio), sin «\\» ni caracteres de
        # control (inyección de cabeceras). Si algo no cuadra, se vuelve al inicio.
        if not ruta.startswith("/") or ruta.startswith("//") or any(c in ruta for c in "\\\r\n\x00"):
            ruta = "/"
        destino = quote(ruta, safe="/") + ("?" + urlencode(resto) if resto else "")
        nombre, valor = cookie_de_sesion()
        self.send_response(302)
        self.send_header("Location", destino)
        self.send_header("Set-Cookie", f"{nombre}={valor}; HttpOnly; SameSite=Strict; Path=/")
        self.send_header("Content-Length", "0")
        self._cabeceras_seguridad()
        self.end_headers()

    def _autorizado(self):
        """La petición viene de nuestra propia página: trae la clave y, si el navegador dice su origen,
        es el nuestro. Una cabecera propia (X-Chat-Token) además obliga al navegador a pedir permiso
        antes de enviar desde otra web, y este servidor nunca lo concede."""
        origen = self.headers.get("Origin")
        if origen is not None and origen not in (f"http://127.0.0.1:{PUERTO}", f"http://localhost:{PUERTO}"):
            return False
        return secrets.compare_digest(self.headers.get("X-Chat-Token", ""), CLAVE)

    def _leer(self):
        try:
            largo = int(self.headers.get("Content-Length", 0))
        except ValueError:
            raise ErrorPeticion(400, "Content-Length no válido.")
        if largo < 0:
            raise ErrorPeticion(400, "Content-Length no válido.")
        if largo > MAX_CUERPO:
            self.close_connection = True     # no leemos el cuerpo: cerramos al terminar
            raise ErrorPeticion(413, "La petición es demasiado grande.")
        try:
            datos = json.loads(self.rfile.read(largo) or b"{}")
        except ValueError:
            raise ErrorPeticion(400, "El cuerpo no es JSON válido.")
        if not isinstance(datos, dict):
            raise ErrorPeticion(400, "Se esperaba un objeto JSON.")
        return datos

    # ----- rutas -----

    def do_GET(self):
        try:
            self._get()
        except ErrorPeticion as e:
            self._error(e.codigo, str(e), e.tipo)

    def _get(self):
        if not self._host_valido():
            return self._error(403, "Nombre de servidor no permitido.")
        ruta = unquote(self.path.split("?")[0])
        if ruta == "/salud":      # para el lanzador: dice que hay servidor, sin entregar nada
            return self._json({"ok": True})
        if ruta in PWA_PUBLICOS:
            if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
                return self._error(403, "Solo desde la página del chat.")
            return self._archivo(CARPETA / PWA_PUBLICOS[ruta])
        consulta = parse_qs(urlsplit(self.path).query)
        if "t" in consulta:
            return self._canjear_secreto(ruta, consulta)
        if not self._con_sesion():
            return self._error(403, "Abre Parley desde su icono o con el lanzador: esta dirección necesita su enlace.")
        if ruta in ("/", "/index.html", "/grafo"):
            archivo = CARPETA / ("grafo.html" if ruta == "/grafo" else "index.html")
            pagina = archivo.read_text(encoding="utf-8").replace("__CHAT_TOKEN__", CLAVE)
            self._archivo(archivo, pagina.encode("utf-8"))
        elif ruta in ("/grafo.js", "/grafo.css"):
            self._archivo(CARPETA / ruta[1:])
        elif ruta[1:] in SCRIPTS_PROPIOS:      # lista blanca fija: nunca se arma una ruta con lo que pide el navegador
            self._archivo(CARPETA / ruta[1:])
        elif ruta == "/icono.svg":
            self._archivo(CARPETA / "iconos" / "chat-ias.svg")
        elif ruta == "/tokens.css":
            self._archivo(CARPETA / "tokens.css")
        elif ruta in LOGOS_IA:      # lista blanca fija: nunca se arma una ruta con lo que pide el navegador
            self._archivo(CARPETA / "iconos" / "ias" / LOGOS_IA[ruta])
        elif ruta == "/estilos.css":
            propio = CARPETA / "estilos.css"
            self._archivo(propio if propio.exists() else CARPETA / "estilos-basico.css")
        elif ruta == "/app":
            self.send_response(302)
            self.send_header("Location", "/app/")
            self._cabeceras_seguridad()
            self.end_headers()
        elif ruta.startswith("/app/"):
            self._servir_angular(ruta)
        elif ruta.startswith("/adjuntos/"):
            nombre = Path(ruta).name            # evita salir de la carpeta adjuntos
            # Un <img> no puede llevar la clave, pero el navegador dice desde dónde se pide. Si es otra
            # web (incluido 127.0.0.1 en otro puerto), no la servimos: así no puede ni saber si existe.
            if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
                return self._error(403, "Solo desde la página del chat.")
            archivo = ruta_adjunto(nombre)       # None si no existe o es un enlace que sale de la carpeta
            if not archivo:
                return self._error(404, "No existe.")
            if archivo.suffix.lower() in EXT_IMAGEN:
                self._archivo(archivo)
            else:   # cualquier otro archivo: solo como descarga, nunca se abre como página
                self._descarga(archivo)
        elif ruta == "/documento/crudo":
            # Para <iframe>, <img> y PDF: no pueden llevar la clave, así que solo desde nuestra propia página.
            if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
                return self._error(403, "Solo desde la página del chat.")
            q = parse_qs(urlsplit(self.path).query)
            p = documentos.ruta_segura(TRABAJO, q.get("ruta", [""])[0])
            if not p:
                return self._error(404, "No existe.")
            self._documento_crudo(p)
        elif ruta == "/documento/descargar":
            if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
                return self._error(403, "Solo desde la página del chat.")
            p = documentos.ruta_segura(TRABAJO, parse_qs(urlsplit(self.path).query).get("ruta", [""])[0])
            self._descarga(p) if p else self._error(404, "No existe.")
        elif ruta not in ("/estado", "/ias", "/diagnostico", "/skills", "/modelos", "/conversaciones", "/ronda/eventos", "/ronda/grafo",
                          "/cuotas", "/documento", "/documentos/arbol", "/actualizacion", "/mcps",
                          "/costo", "/contexto", "/tareas", "/doctor", "/mejor-de-n/diff",
                          "/espacio-git", "/espacio-git/diff", "/estudio", "/estudio/ruta"):
            self._error(404, "No existe.")
        elif not self._autorizado():
            self._error(403, "Falta la clave de esta sesión. Recarga la página del chat.")
        elif ruta == "/estado":
            # Ya no hay historial «del servidor»: cada ventana pide el de su conversación con /reanudar.
            config_actual, diag_aisl = leer_config(), aislamiento.diagnostico()
            lista_ias = ias_para_interfaz(config_actual)
            self._json({**{d["id"]: d["disponible"] for d in lista_ias if d["integrada"]},   # formato antiguo
                        "ias": lista_ias,
                        "config": config_actual, "respondiendo": respondiendo(),
                        "aislamiento": diag_aisl,
                        "capacidades": {d["id"]: capacidades(d["id"], config_actual, diag_aisl) for d in lista_ias},
                        "uso": {ia: dict(USO[ia]) for ia in ("claude", "gemini", "codex", "deepseek", "aistudio")}})
        elif ruta == "/diagnostico":
            refrescar = "refrescar=1" in self.path
            if refrescar:
                refrescar_binarios()
            self._json(instalador_ias.diagnosticar(
                refrescar=refrescar,
                claude_bin=CLAUDE or "",
                agy_bin=AGY or "",
                codex_bin=CODEX or "",
                trabajo=TRABAJO,
                omniroute_url=DEEPSEEK_URL,
                raiz=CARPETA,
            ))
        elif ruta == "/conversaciones":
            self._json({"conversaciones": listar_conversaciones()})
        elif ruta == "/estudio":
            self._json({"rutas": estudio.listar_rutas(carpeta_estudio())})
        elif ruta == "/estudio/ruta":
            ficha = estudio.leer_ruta(carpeta_estudio(), (parse_qs(urlsplit(self.path).query).get("id") or [""])[0])
            if not ficha:
                raise ErrorPeticion(404, "No existe esa ruta de estudio.")
            self._json(ficha)
        elif ruta == "/ronda/eventos":
            self._eventos_ronda()
        elif ruta == "/ronda/grafo":
            id_ = (parse_qs(urlsplit(self.path).query).get("conv") or [""])[0]
            ronda = ronda_de(id_)
            if not ronda:
                raise ErrorPeticion(404, "No hay ninguna ronda en esa conversación.")
            self._json(ronda.grafo())
        elif ruta == "/actualizacion":
            try:
                self._json(actualizador.comprobar())
            except actualizador.ErrorActualizacion as e:
                self._json({"actual": getattr(e, "actual", "desconocida"), "hay_nueva": False, "error": str(e)})
        elif ruta == "/cuotas":
            self._json(todas_las_cuotas(forzar="refrescar=1" in self.path))
        elif ruta == "/costo":
            with candado_uso:
                uso = {ia: dict(v) for ia, v in USO.items()}
            self._json({"cupo": cupo_pago().estado(), "uso": uso})
        elif ruta == "/contexto":
            id_c = parse_qs(urlsplit(self.path).query).get("conv", [""])[0]
            with candado:
                try:
                    conv = obtener(id_c)
                except ConversacionDesconocida:
                    conv = None
                mensajes = list(conv["mensajes"]) if conv else None
            if mensajes is None:
                raise ErrorPeticion(404, "Esa conversación ya no existe.")
            self._json(control_gasto.contexto(mensajes, MAX_HISTORIAL))
        elif ruta == "/tareas":
            self._json({"tareas": tareas_en_marcha()})
        elif ruta == "/espacio-git":
            q = parse_qs(urlsplit(self.path).query)
            rec = espacio_de(q.get("conv", [""])[0])
            self._json({"espacio": _vista_espacio(rec) if rec else None})
        elif ruta == "/espacio-git/diff":
            q = parse_qs(urlsplit(self.path).query)
            self._json(diff_espacio_git(q.get("conv", [""])[0], q.get("ruta", [""])[0]))
        elif ruta == "/mejor-de-n/diff":
            q = parse_qs(urlsplit(self.path).query)
            self._json(diff_mejor_de_n(q.get("id", [""])[0], q.get("ia", [""])[0], q.get("ruta", [""])[0]))
        elif ruta == "/doctor":
            config_actual = leer_config()
            self._json(control_gasto.doctor(
                trabajo=TRABAJO, ias=registro_ias.todas(config_actual),
                binarios={"claude": CLAUDE, "gemini": AGY, "codex": CODEX},
                aislamiento=aislamiento.diagnostico(), cupo=cupo_pago().estado()))
        elif ruta == "/documento":
            q = parse_qs(urlsplit(self.path).query)
            v = documentos.vista(TRABAJO, q.get("ruta", [""])[0], q.get("version", [""])[0], q.get("antes", [""])[0])
            self._json(v) if v else self._error(404, "Ese archivo ya no existe.")
        elif ruta == "/documentos/arbol":
            q = parse_qs(urlsplit(self.path).query)
            try:
                profundidad = int(q.get("profundidad", [str(documentos.MAX_PROFUNDIDAD_ARBOL)])[0])
                max_nodos = int(q.get("max_nodos", [str(documentos.MAX_NODOS_ARBOL)])[0])
            except ValueError:
                raise ErrorPeticion(400, "«profundidad» y «max_nodos» tienen que ser números.")
            a = documentos.arbol(TRABAJO, q.get("ruta", [""])[0], profundidad=profundidad, max_nodos=max_nodos)
            self._json(a) if a is not None else self._error(404, "Esa carpeta ya no existe.")
        elif ruta == "/mcps":
            self._json(listar_mcps())
        elif ruta == "/ias":
            self._json({"ias": ias_para_interfaz(leer_config()), "max_personalizadas": registro_ias.MAX_PERSONALIZADAS,
                        "colores": list(registro_ias.COLORES)})
        elif ruta == "/skills":
            self._json({"skills": [{k: s[k] for k in ("nombre", "descripcion", "origen")} for s in INFO_SKILLS]})
        else:   # /modelos
            self._json(todos_los_modelos(refrescar="refrescar=1" in self.path))

    def _servir_angular(self, ruta):
        """Sirve el build compilado de Angular (web/dist/) bajo /app/ con la misma CSP estricta."""
        dist = CARPETA / "web" / "dist"
        if not (dist / "index.html").is_file() and (dist / "browser" / "index.html").is_file():
            dist = dist / "browser"
        indice = dist / "index.html"
        if not indice.is_file():
            return self._error(404, "La interfaz Angular todavía no está compilada.")
        rel = ruta[len("/app/"):]
        if "\x00" in rel or rel.startswith("/"):
            return self._error(404, "No existe.")
        if rel in ("", "index.html"):
            pagina = indice.read_text(encoding="utf-8").replace("__CHAT_TOKEN__", CLAVE)
            return self._archivo(indice, pagina.encode("utf-8"))
        partes = [p for p in rel.split("/") if p]
        if any(p in (".", "..") or p.startswith(".") for p in partes):
            return self._error(404, "No existe.")
        try:
            raiz_real = dist.resolve()
            archivo = (dist.joinpath(*partes)).resolve()
            archivo.relative_to(raiz_real)
        except (OSError, ValueError):
            return self._error(404, "No existe.")
        if archivo.is_file():
            ext = archivo.suffix.lower()
            if ext not in (".js", ".mjs", ".css", ".svg", ".png", ".jpg", ".jpeg", ".webp",
                           ".ico", ".woff2", ".json", ".txt", ".html"):
                return self._error(404, "No existe.")
            if ext == ".html":
                pagina = archivo.read_text(encoding="utf-8").replace("__CHAT_TOKEN__", CLAVE)
                return self._archivo(archivo, pagina.encode("utf-8"))
            cache = CACHE_INMUTABLE if RE_ESTATICO_CON_HASH.search(archivo.name) else "no-store"
            return self._archivo(archivo, cache=cache)
        # Rutas SPA sin extensión: devuelven index.html con el token inyectado
        if "." not in partes[-1]:
            pagina = indice.read_text(encoding="utf-8").replace("__CHAT_TOKEN__", CLAVE)
            return self._archivo(indice, pagina.encode("utf-8"))
        return self._error(404, "No existe.")

    def _documento_crudo(self, p):
        """Sirve un documento de trabajo para verlo en el panel. HTML y SVG van en «sandbox» (sin scripts ni
        acceso al chat); el resto de tipos se sirven con su tipo real o como descarga."""
        ext = p.suffix.lower()
        if ext == ".pdf":
            tipo = "application/pdf"
        elif ext in (".html", ".htm"):
            tipo = "text/html; charset=utf-8"
        elif ext in (".js", ".mjs", ".css"):
            tipo = None      # código de la carpeta de trabajo: nunca como script ni hoja de estilos de nuestra página
        else:
            tipo = TIPOS.get(ext)
        try:
            pesa = p.stat().st_size
        except OSError:
            return self._error(404, "No existe.")
        if not tipo or pesa > MAX_VISTA_CRUDA:      # sin tipo seguro o enorme: descarga por trozos, no en memoria
            return self._descarga(p)
        cuerpo = p.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; img-src data: blob:; "
                         "style-src 'unsafe-inline'; font-src data:; frame-ancestors 'self'" if ext in (".html", ".htm", ".svg")
                         else "frame-ancestors 'self'" if ext == ".pdf" else "sandbox; frame-ancestors 'self'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _descartar_cuerpo(self):
        """Lee y tira el cuerpo de un POST que vamos a rechazar. Si cerrásemos con bytes sin leer, el
        sistema mandaría RST en vez de FIN y el cliente perdería el 403 (WinError 10053/10054 en Windows).
        Solo hasta MAX_CUERPO: lo que pase de ahí no se lee y se corta la conexión."""
        try:
            largo = int(self.headers.get("Content-Length", 0))
        except ValueError:
            largo = -1
        if 0 < largo <= MAX_CUERPO:
            try:
                self.connection.settimeout(5)    # quien anuncia un cuerpo y no lo manda no retiene el hilo
                while largo > 0:
                    trozo = self.rfile.read(min(largo, 65536))
                    if not trozo:
                        break
                    largo -= len(trozo)
            except OSError:
                pass
        self.close_connection = True

    def do_POST(self):
        if not self._host_valido():
            self._descartar_cuerpo()
            return self._error(403, "Nombre de servidor no permitido.")
        if not self._con_sesion() or not self._autorizado():
            self._descartar_cuerpo()
            return self._error(403, "Falta la clave de esta sesión. Recarga la página del chat.")
        ruta = self.path.split("?")[0]
        try:
            if ruta == "/subir":
                self._subir()
            else:
                self._post(ruta, self._leer())
        except ErrorPeticion as e:
            self._error(e.codigo, str(e), e.tipo)

    def _subir(self):
        """Adjunto de cualquier tipo: el cuerpo es el archivo tal cual (sin base64) y el nombre va en
        ?nombre=. Se escribe a disco por trozos, así un archivo grande no ocupa memoria."""
        try:
            largo = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise ErrorPeticion(400, "Falta Content-Length.")
        if largo < 0:
            raise ErrorPeticion(400, "Content-Length no válido.")
        if largo > MAX_ADJUNTO:
            self.close_connection = True     # no leemos el cuerpo: cerramos al terminar
            raise ErrorPeticion(413, f"El archivo pesa más de {MAX_ADJUNTO // 1024 // 1024} MB.")
        original = Path(parse_qs(urlsplit(self.path).query).get("nombre", ["archivo"])[0])
        _carpeta_privada(ADJUNTOS)
        tmp = ADJUNTOS / f".subiendo-{secrets.token_hex(8)}"
        try:
            cabeza, recibidos = b"", 0
            with os.fdopen(os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600), "wb") as f:
                while recibidos < largo:
                    trozo = self.rfile.read(min(1 << 20, largo - recibidos))
                    if not trozo:
                        self.close_connection = True
                        raise ErrorPeticion(400, "La subida se cortó antes de terminar.")
                    if len(cabeza) < 16:
                        cabeza += trozo[:16 - len(cabeza)]
                    f.write(trozo)
                    recibidos += len(trozo)
            base = re.sub(r"[^\w.\-]", "_", original.stem)[:80] or "archivo"
            extension = tipo_imagen(cabeza)    # imagen: la extensión sale del contenido, no del nombre
            if not extension:
                # Cualquier otro archivo se guarda con su extensión, pero nunca con una de imagen
                # (solo las imágenes de verdad se muestran dentro del chat; el resto solo se descarga).
                extension = re.sub(r"[^\w.]", "", original.suffix)[:12].lower()
                if extension in EXT_IMAGEN:
                    extension += ".bin"
            nombre = f"{secrets.randbits(128)}_{base}{extension}"
            tmp.replace(ADJUNTOS / nombre)
        except OSError as e:
            raise ErrorPeticion(500, f"No pude guardar el archivo: {e}")
        finally:
            tmp.unlink(missing_ok=True)
        self._json({"nombre": nombre, "imagen": extension in EXT_IMAGEN, "tamano": largo})

    def _post(self, ruta, datos):
        if ruta == "/mensaje":
            texto = str(datos.get("texto", "")).strip()
            lista = datos.get("imagenes", [])
            if not isinstance(lista, list):
                raise ErrorPeticion(400, "«imagenes» tiene que ser una lista.")
            imagenes = [Path(str(n)).name for n in lista if ruta_adjunto(Path(str(n)).name) is not None]
            otros = datos.get("archivos", [])
            if not isinstance(otros, list):
                raise ErrorPeticion(400, "«archivos» tiene que ser una lista.")
            archivos = [Path(str(n)).name for n in otros if ruta_adjunto(Path(str(n)).name) is not None]
            with candado:
                # Sin conversación (ventana nueva o «Nueva conversación») se crea una con el primer mensaje.
                conv = self._conversacion(datos, crear=bool(texto or imagenes or archivos))
                if conv and (texto or imagenes or archivos):
                    mensajes = conv["mensajes"] + [{"autor": "Tú", "texto": texto, "imagenes": imagenes,
                                                    "archivos": archivos, "chips": []}]
                    guardar({**conv, "mensajes": mensajes})
                    conv["mensajes"] = mensajes
            self._json({"ok": True, "conv": conv["id"] if conv else None})
        elif ruta == "/actualizar":
            if not _candado_actualizar.acquire(blocking=False):
                raise ErrorPeticion(409, "Ya hay una actualización en curso.")
            reiniciando = False
            try:
                if respondiendo():
                    raise ErrorPeticion(409, "Hay una IA respondiendo: espera a que termine para actualizar.")
                try:
                    r = actualizador.actualizar()
                except actualizador.ErrorActualizacion as e:
                    raise ErrorPeticion(502, str(e))
                self._json({"ok": True, **r})
                self.wfile.flush()
                reiniciando = True
                def _reiniciar_tras_actualizar():
                    try:
                        time.sleep(0.5)
                        reiniciar_servidor()
                    finally:
                        _candado_actualizar.release()
                threading.Thread(target=_reiniciar_tras_actualizar, daemon=True).start()
            finally:
                if not reiniciando:
                    _candado_actualizar.release()
        elif ruta == "/config":
            problema = validar_config(datos)
            if problema:
                raise ErrorPeticion(400, problema)
            self._json(guardar_config(datos))
        elif ruta.startswith("/ias/"):
            self._json(gestionar_ias(ruta, datos))
        elif ruta == "/skills-conversacion":
            nombres = datos.get("skills")
            if (not isinstance(nombres, list) or not all(isinstance(x, str) for x in nombres)
                    or len(set(nombres)) != len(nombres) or len(nombres) > MAX_SKILLS_FIJAS):
                raise ErrorPeticion(400, f"«skills» tiene que ser una lista de hasta {MAX_SKILLS_FIJAS} nombres sin repetir.")
            desconocida = next((x for x in nombres if x not in SKILLS), None)
            if desconocida:
                raise ErrorPeticion(400, f"Skill desconocida: {desconocida!r}.")
            with candado:
                try:
                    conv = obtener(datos.get("conv", ""))
                except ConversacionDesconocida:
                    raise ErrorPeticion(404, "Esa conversación ya no existe.")
                nueva = {**conv, "skills_fijas": list(nombres)}
                guardar(nueva, tocar=False)
                conv["skills_fijas"] = list(nombres)
            self._json({"ok": True, "skills": list(nombres)})
        elif ruta == "/reiniciar":
            # La conversación nueva se crea con su primer mensaje; la de esta ventana queda guardada y,
            # si una IA sigue respondiendo en ella, su respuesta se guarda allí (no en la nueva).
            self._json({"ok": True, "conv": None})
        elif ruta == "/parar":
            self._json({"parado": parar(datos.get("conv"))})
        elif ruta == "/cupo":
            if not isinstance(datos, dict) or "autorizadas" not in datos:   # sin el campo NO se quita el límite
                raise ErrorPeticion(400, "Falta «autorizadas» (un número, o null para no limitar).")
            try:
                self._json(cupo_pago().ajustar(datos["autorizadas"], reiniciar=datos.get("reiniciar") is True))
            except ValueError as e:
                raise ErrorPeticion(400, str(e))
            except OSError:
                raise ErrorPeticion(500, "No pude guardar el cupo.")
        elif ruta == "/reanudar":
            with candado:
                try:
                    conv = obtener(datos.get("id", ""))
                except ConversacionDesconocida:
                    conv = None
                if not conv or not conv["mensajes"]:
                    raise ErrorPeticion(404, "Esa conversación ya no existe o está dañada.")
                copia = list(conv["mensajes"])
                r = ronda_de(conv["id"])
                ronda_info = r.resumen() if r else None
                tiempos = tiempos_de(conv)
            self._json({"historial": copia, "titulo": conv.get("titulo_fijo") or titulo_de(copia), "conv": conv["id"],
                        "respondiendo": conv["id"] in respondiendo(), "proyecto": conv.get("proyecto", ""),
                        "skills_fijas": list(conv.get("skills_fijas") or []), "ronda": ronda_info, "tiempos": tiempos})
        elif ruta == "/combinar-conversaciones":
            ids = datos.get("ids")
            if (not isinstance(ids, list) or not 2 <= len(ids) <= 20
                    or any(not isinstance(i, str) or not RE_ID_CONVERSACION.fullmatch(i) for i in ids)
                    or len(set(ids)) != len(ids)):
                raise ErrorPeticion(400, "Elige entre 2 y 20 conversaciones distintas.")
            with candado:
                try:
                    origenes = [obtener(i) for i in ids]
                except ConversacionDesconocida:
                    raise ErrorPeticion(404, "Una conversación ya no existe.")
                for origen in origenes:
                    r = ronda_de(origen["id"])
                    if (turnos.get(origen["id"]) and turnos[origen["id"]].locked()) or (r and not r.terminada):
                        raise ErrorPeticion(409, "Espera a que terminen las conversaciones seleccionadas.")
                    if not origen["mensajes"]:
                        raise ErrorPeticion(400, "No se pueden combinar conversaciones vacías.")
                nueva = nueva_conversacion()
                try:
                    nueva["titulo_fijo"] = "Chats combinados"
                    proyectos = {c.get("proyecto", "") for c in origenes}
                    if len(proyectos) == 1:
                        nueva["proyecto"] = proyectos.pop()
                    for origen in origenes:
                        titulo = origen.get("titulo_fijo") or titulo_de(origen["mensajes"])
                        nueva["mensajes"].append({"autor": "Sistema", "texto": f"Conversación de origen: {titulo}"})
                        # Copia independiente: regenerar o editar no altera los originales.
                        nueva["mensajes"].extend(json.loads(json.dumps(origen["mensajes"])))
                    guardar(nueva)
                except Exception:
                    conversaciones.pop(nueva["id"], None)
                    raise
            self._json({"ok": True, "conv": nueva["id"]})
        elif ruta == "/borrar-conversacion":
            id_ = str(datos.get("id", ""))
            if not RE_ID_CONVERSACION.match(id_):
                raise ErrorPeticion(400, "Identificador no válido.")
            if id_ in respondiendo():
                raise ErrorPeticion(409, "Hay una IA respondiendo en esa conversación. Párala (⏹) o espera.")
            r = ronda_de(id_)
            if r and not r.terminada:
                raise ErrorPeticion(409, "Hay una ronda en curso en esa conversación. Párala (⏹) o espera.")
            rec_eg = espacio_de(id_)
            if rec_eg and espacios_git.existe(rec_eg) and not datos.get("descartar_cambios"):
                try:
                    pendientes = len(espacios_git.cambios(rec_eg))
                except (mejor_de_n.ErrorEspacio, OSError, subprocess.SubprocessError):
                    pendientes = 0
                if pendientes:
                    raise ErrorPeticion(409, f"Su rama tiene {pendientes} cambio(s) sin commit. Haz el commit o "
                                             "cierra el espacio antes de borrar la conversación.",
                                        tipo="cambios_sin_commit")
            with candado:
                carpeta_convs = carpeta_conversaciones()
                try:
                    (carpeta_convs / f"{id_}.json").unlink()
                except FileNotFoundError:
                    pass
                except OSError as e:
                    raise ErrorPeticion(500, f"No pude borrarla: {e}")
                conversaciones.pop(id_, None)
                _eliminar_indice_conv(carpeta_convs, id_)
            if espacio_de(id_):      # el worktree se quita; la rama se queda (puede tener trabajo sin subir)
                try:
                    cerrar_espacio_git(id_)
                except ErrorPeticion:
                    pass
            self._json({"ok": True})
        elif ruta == "/mover-conversacion":
            proyecto = " ".join(str(datos.get("proyecto") or "").split())[:80]   # sin saltos de línea
            with candado:
                try:
                    conv = obtener(datos.get("id", ""))
                except ConversacionDesconocida:
                    raise ErrorPeticion(404, "Esa conversación ya no existe.")
                nueva = dict(conv)
                if proyecto:
                    nueva["proyecto"] = proyecto
                else:
                    nueva.pop("proyecto", None)
                guardar(nueva, tocar=False)
                conv.clear()
                conv.update(nueva)
            self._json({"ok": True, "proyecto": proyecto})
        elif ruta == "/renombrar-conversacion":
            titulo = " ".join(str(datos.get("titulo") or "").split())[:120]   # sin saltos de línea
            with candado:
                try:
                    conv = obtener(datos.get("id", ""))
                except ConversacionDesconocida:
                    raise ErrorPeticion(404, "Esa conversación ya no existe.")
                nueva = dict(conv)
                if titulo:
                    nueva["titulo_fijo"] = titulo
                else:                       # título vacío = volver al automático (el primer mensaje)
                    nueva.pop("titulo_fijo", None)
                guardar(nueva, tocar=False)
                conv.clear()
                conv.update(nueva)
                final = conv.get("titulo_fijo") or titulo_de(conv["mensajes"])
            self._json({"ok": True, "titulo": final})
        elif ruta == "/exportar-conversacion":
            formato = str(datos.get("formato") or "md")
            if formato not in ("md", "json"):
                raise ErrorPeticion(400, "El formato tiene que ser md o json.")
            with candado:
                try:
                    conv = obtener(datos.get("id", ""))
                except ConversacionDesconocida:
                    raise ErrorPeticion(404, "Esa conversación ya no existe.")
                if not conv["mensajes"]:
                    raise ErrorPeticion(404, "Esa conversación está vacía.")
                copia = {**conv, "mensajes": list(conv["mensajes"])}
            self._json(exportar_conversacion(copia, formato))
        elif ruta == "/exportar-todas":
            formato = str(datos.get("formato") or "md")
            if formato not in ("md", "json"):
                raise ErrorPeticion(400, "El formato tiene que ser md o json.")
            ids = [c["id"] for c in listar_conversaciones()]
            with candado:
                resultado = exportar_todas(formato, ids)
            self._json(resultado)
        elif ruta == "/llevar-contexto":
            with candado:
                try:
                    conv = obtener(datos.get("id", ""))
                except ConversacionDesconocida:
                    raise ErrorPeticion(404, "Esa conversación ya no existe.")
                if not conv["mensajes"]:
                    raise ErrorPeticion(404, "Esa conversación está vacía.")
                copia = {**conv, "mensajes": list(conv["mensajes"])}
            try:
                self._json(contexto_para_llevar(copia, str(datos.get("ia") or "")[:20]))
            except OSError as e:
                raise ErrorPeticion(500, f"No pude guardar la transcripción: {e}")
        elif ruta == "/borrar-contexto":
            nombre = datos.get("nombre")
            if not isinstance(nombre, str) or not RE_CONTEXTO.fullmatch(nombre):
                raise ErrorPeticion(400, "Nombre de contexto no válido.")
            with candado:
                ruta_archivo = ADJUNTOS / nombre
                if ADJUNTOS.is_symlink() or ruta_archivo.is_symlink():
                    raise ErrorPeticion(400, "No se aceptan enlaces simbólicos.")
                try:
                    if nombre in _contextos_referenciados():
                        raise ErrorPeticion(409, "El contexto ya forma parte de una conversación.")
                    ruta_archivo.unlink(missing_ok=True)
                except (OSError, ValueError, TypeError) as e:
                    raise ErrorPeticion(500, f"No pude borrar el contexto: {e}")
            self._json({"ok": True})
        elif ruta == "/importar-claude-web":
            # Uno o varios ZIP (la exportación nueva de claude.ai viene en partes: conversations, projects…).
            nombres = datos.get("nombres") or [datos.get("nombre", "")]
            if not isinstance(nombres, list):
                raise ErrorPeticion(400, "«nombres» tiene que ser una lista.")
            archivos = [ADJUNTOS / Path(str(n)).name for n in nombres]
            try:
                if any(a.is_symlink() for a in archivos):
                    raise ErrorPeticion(400, "No acepto enlaces simbólicos.")
                if not archivos or not all(a.is_file() for a in archivos):
                    raise ErrorPeticion(404, "No encuentro el archivo subido.")
                with candado:
                    r = importar_web.importar(archivos, carpeta_conversaciones(), TRABAJO, avisar=lambda *_: None)
            except (importar_web.ErrorExportacion, OSError, ValueError, UnicodeDecodeError) as e:
                raise ErrorPeticion(400, f"No pude importarla: {e}")
            finally:
                for a in archivos:   # traen todos tus chats: no dejarlos en la carpeta de las IAs
                    a.unlink(missing_ok=True)
            self._json(r)
        elif ruta == "/estudio/crear":
            self._crear_estudio(datos)
        elif ruta == "/responder":
            self._responder(datos)
        elif ruta == "/ronda":
            self._iniciar_ronda(datos)
        elif ruta == "/mejor-de-n":
            self._iniciar_mejor_de_n(datos)
        elif ruta == "/mejor-de-n/aplicar":
            r = aplicar_mejor_de_n(datos.get("id"), datos.get("ia"), forzar=datos.get("forzar") is True)
            if "conflictos" in r:
                self._json({"error": "Cambiaste estos archivos mientras trabajaban las IAs: "
                            + ", ".join(r["conflictos"][:10]), "codigo": "conflicto", "conflictos": r["conflictos"]}, 409)
            else:
                self._json(r)
        elif ruta == "/mejor-de-n/descartar":
            self._json(descartar_mejor_de_n(datos.get("id")))
        elif ruta == "/espacio-git":
            with candado:
                conv = self._conversacion(datos, crear=False)
            if not conv:
                raise ErrorPeticion(400, "Falta la conversación. Escribe un mensaje primero.")
            self._json({"ok": True, "espacio": crear_espacio_git(conv, datos.get("proyecto"), datos.get("nombre"))})
        elif ruta == "/espacio-git/commit":
            self._json(commit_espacio_git(str(datos.get("conv", "")), datos.get("mensaje"), datos.get("huella")))
        elif ruta == "/espacio-git/pr":
            self._json(publicar_espacio_git(str(datos.get("conv", "")), datos.get("titulo"), datos.get("cuerpo")))
        elif ruta == "/espacio-git/cerrar":
            self._json(cerrar_espacio_git(str(datos.get("conv", "")), borrar_rama=datos.get("borrar_rama") is True))
        elif ruta == "/ronda/revertir/estado":
            with candado:
                try:
                    conv = obtener(datos.get("conv", ""))
                except ConversacionDesconocida:
                    raise ErrorPeticion(404, "Esa conversación ya no existe.")
                copia_conv = {**conv, "mensajes": list(conv["mensajes"])}
            _exigir_sin_ronda_activa(copia_conv["id"])
            num_ronda, mensajes_ronda = _seleccionar_ronda(copia_conv, datos)
            docs = documentos.consolidar_documentos_ronda(mensajes_ronda)
            estado = documentos.estado_revertir(TRABAJO, docs)
            self._json({"ok": True, "conv": copia_conv["id"], "ronda": num_ronda, **estado})
        elif ruta == "/ronda/revertir":
            with candado:
                try:
                    conv = obtener(datos.get("conv", ""))
                except ConversacionDesconocida:
                    raise ErrorPeticion(404, "Esa conversación ya no existe.")
                copia_conv = {**conv, "mensajes": list(conv["mensajes"])}
            _exigir_sin_ronda_activa(copia_conv["id"])
            rutas = datos.get("rutas")
            if rutas is not None and (
                    not isinstance(rutas, list) or not rutas or not all(isinstance(r, str) for r in rutas)):
                raise ErrorPeticion(400, "«rutas» tiene que ser una lista no vacía de rutas.")
            num_ronda, mensajes_ronda = _seleccionar_ronda(copia_conv, datos)
            docs = documentos.consolidar_documentos_ronda(mensajes_ronda)
            if not docs:
                raise ErrorPeticion(400, "Esta ronda no tiene cambios en archivos para revertir.")
            try:
                with _candado_revertir:
                    res = documentos.revertir_ronda(
                        TRABAJO, docs, rutas=rutas, meta={"conv": copia_conv["id"], "ronda": num_ronda}
                    )
            except ValueError as e:
                raise ErrorPeticion(400, str(e))
            except OSError as e:
                raise ErrorPeticion(500, f"No pude revertir la ronda: {e}")
            self._json({"conv": copia_conv["id"], "ronda": num_ronda, **res})
        elif ruta == "/ronda/revertir/deshacer":
            undo_token = datos.get("undo_token")
            if not isinstance(undo_token, str) or not undo_token:
                raise ErrorPeticion(400, "Falta «undo_token» válido.")
            conv_id = datos.get("conv")
            if conv_id is not None and conv_id != "":
                if not isinstance(conv_id, str):
                    raise ErrorPeticion(400, "«conv» no válido.")
                with candado:
                    try:
                        conv = obtener(conv_id)
                    except ConversacionDesconocida:
                        raise ErrorPeticion(404, "Esa conversación ya no existe.")
                _exigir_sin_ronda_activa(conv["id"])
                conv_esperada = conv["id"]
            else:
                conv_esperada = None
                try:
                    carpeta_undo = documentos._carpeta_undo_segura(TRABAJO, undo_token)
                    ruta_man = carpeta_undo / "manifiesto.json"
                    if ruta_man.is_file() and not ruta_man.is_symlink():
                        man_conv = json.loads(ruta_man.read_text(encoding="utf-8")).get("conv")
                        if isinstance(man_conv, str) and man_conv:
                            _exigir_sin_ronda_activa(man_conv)
                except (ValueError, OSError):
                    pass
            forzar = bool(datos.get("forzar", False))
            try:
                with _candado_revertir:
                    res = documentos.deshacer_revertir(
                        TRABAJO, undo_token, forzar=forzar, conv_esperada=conv_esperada
                    )
            except FileNotFoundError as e:
                raise ErrorPeticion(404, str(e))
            except ValueError as e:
                msg = str(e)
                if "ya se deshizo" in msg:
                    raise ErrorPeticion(409, msg, tipo="ya_deshecho")
                raise ErrorPeticion(400, msg)
            except OSError as e:
                raise ErrorPeticion(500, f"No pude deshacer el revertir: {e}")
            if res.get("requiere_confirmacion"):
                self._json(
                    {
                        "error": "Editaste uno o más archivos después de revertir. Confirma si quieres sobrescribirlos.",
                        "codigo": "editado_entre_medias",
                        "requiere_confirmacion": True,
                        "conflictos": res["conflictos"],
                    },
                    codigo=409,
                )
            else:
                self._json(res)
        else:
            raise ErrorPeticion(404, "No existe.")

    def _responder(self, datos):
        """Responde en vivo: una línea JSON por cada trozo de texto o herramienta.
        La respuesta va siempre a la conversación que mandó la ventana, aunque mientras tanto
        esa ventana (u otra) abra otra conversación."""
        with candado:
            conv = self._conversacion(datos, crear=False)
            if not conv:
                raise ErrorPeticion(400, "Falta la conversación. Escribe un mensaje primero.")
        ia = datos.get("ia")
        config_reg = leer_config()
        if ia not in ias_validas(config_reg):
            raise ErrorPeticion(400, "La IA no es válida.")
        if not ias_registradas(config_reg)[ia]["activa"]:
            raise ErrorPeticion(400, f"{nombre_ia(ia, config_reg)} está desactivada. Actívala en Ajustes › IAs conectadas.")
        exigir_consentimiento_terceros([ia])
        modo = datos.get("modo") or "libre"
        if modo not in MODOS:
            raise ErrorPeticion(400, "El modo no es válido.")
        actual = ronda_de(conv["id"])
        # La ruta antigua no puede saltarse los roles ni el orden del orquestador.
        # El historial conserva esta protección también después de reiniciar el servidor.
        with candado:
            ultimo_ia = next((m for m in reversed(conv["mensajes"])
                              if m.get("autor") in nombres_conocidos()), {})
        if (actual and (not actual.terminada or actual.modo != "libre")) or ultimo_ia.get("rol"):
            raise ErrorPeticion(409, "Esta conversación usa roles. Continúa mediante /ronda para conservarlos.")
        if modo in ("revisar", "orquestado", "auditado", "colmena", "delegado"):
            raise ErrorPeticion(400, "Este modo requiere un equipo: usa /ronda.")
        rol = roles_de_modo(modo, [ia])[0]
        self._ndjson_cabeceras()

        def enviar(evento):
            self._escribir_evento(evento)
        try:
            correr_turno(conv, ia, enviar, rol=rol)
        except ErrorPeticion as e:
            enviar({"t": "error", "v": str(e)})

    def _crear_estudio(self, datos):
        """Arma una ruta de estudio en vivo: eventos del turno de la IA y, al final, {"t": "ruta", "ruta": …}."""
        carpeta, ia = datos.get("carpeta"), datos.get("ia")
        if not isinstance(carpeta, str) or not isinstance(ia, str):
            raise ErrorPeticion(400, "Faltan «carpeta» e «ia».")
        cabeceras = [False]

        def enviar(evento):
            if not cabeceras[0]:
                cabeceras[0] = True
                self._ndjson_cabeceras()
            self._escribir_evento(evento)
        try:
            ruta = crear_ruta_estudio(carpeta, ia, enviar)
        except ErrorPeticion as e:
            if not cabeceras[0]:        # falló antes de empezar: respuesta de error normal
                raise
            enviar({"t": "error", "v": str(e)})
            return
        enviar({"t": "ruta", "ruta": ruta})

    def _ndjson_cabeceras(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self._cabeceras_seguridad()
        self.end_headers()

    def _escribir_evento(self, evento):
        linea = (json.dumps(evento, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            with self._candado_eventos():      # el hilo lector y el vigía de silencio escriben en el mismo flujo
                self.wfile.write(linea)
                self.wfile.flush()
            return True
        except OSError:
            return False   # el navegador se cerró

    def _candado_eventos(self):
        c = self.__dict__.get("_candado_ev")
        if c is None:
            c = self.__dict__.setdefault("_candado_ev", threading.Lock())
        return c

    def _iniciar_ronda(self, datos):
        with candado:
            conv = self._conversacion(datos, crear=False)
            if not conv:
                raise ErrorPeticion(400, "Falta la conversación. Escribe un mensaje primero.")
        ias = datos.get("ias")
        config_reg = leer_config()
        validas = ias_registradas(config_reg)
        if not isinstance(ias, list) or not ias or len(ias) > MAX_IAS_RONDA or not all(
                isinstance(i, str) and i in validas for i in ias):
            raise ErrorPeticion(400, f"«ias» tiene que ser una lista de hasta {MAX_IAS_RONDA} ids de GET /ias.")
        apagadas = [validas[i]["nombre"] for i in ias if not validas[i]["activa"]]
        if apagadas and not datos.get("reintentar"):
            raise ErrorPeticion(400, f"{', '.join(apagadas)} está desactivada. Actívala en Ajustes › IAs conectadas.")
        if len(set(ias)) != len(ias):
            raise ErrorPeticion(400, "Cada IA puede aparecer una sola vez en «ias».")
        reintentar = bool(datos.get("reintentar"))
        if reintentar:      # ↻: repite el turno fallido de una IA, sustituyendo su mensaje de error
            with candado:
                ultimo = conv["mensajes"][-1] if conv["mensajes"] else None
            regenerar = bool(datos.get("regenerar"))   # ↻ sobre una respuesta correcta (no solo un error)
            if len(ias) != 1 or not ultimo or ultimo.get("autor") != validas[ias[0]]["nombre"] \
                    or (not regenerar and not str(ultimo.get("texto", "")).startswith("⚠️")):
                raise ErrorPeticion(400, "Solo se puede reintentar si el último mensaje es un error de esa IA.")
            if regenerar and ultimo.get("rol"):
                raise ErrorPeticion(400, "Solo se regenera una respuesta normal; las de rondas con rol (ejecutar o "
                                         "revisar) pueden haber cambiado archivos. Inicia una ronda nueva.")
        modo = datos.get("modo") or "libre"
        auditor = modo == "colmena" and bool(datos.get("auditor"))   # Colmena: la última IA audita
        if modo not in MODOS:
            raise ErrorPeticion(400, "«modo» tiene que ser " + ", ".join(MODOS) + ".")
        if reintentar:
            rol_original = ultimo.get("rol")
            if rol_original in ("planificador", "constructor", "auditor", "integrador"):
                raise ErrorPeticion(400, "Inicia otra ronda orquestada para conservar las dependencias.")
            if rol_original not in (None, "ejecutor", *ROLES_SOLO_LECTURA):
                raise ErrorPeticion(400, "No se reconoce el rol del turno fallido. Inicia una ronda nueva.")
            modo = ("revisar" if rol_original in ("ejecutor", "revisor") else
                    "consejo" if rol_original in ROLES_SOLO_LECTURA else "libre")
        elif modo == "auditado" and ias[-1] not in ("claude", "codex"):
            raise ErrorPeticion(400, "El auditor debe poder leer los archivos en modo solo lectura. Elige Claude o Codex al final.")
        elif modo == "auditado" and len(ias) < 3:
            raise ErrorPeticion(400, "Elige un planificador, al menos un constructor y un auditor distinto.")
        elif modo == "delegado":
            ayudantes = ias[1:]
            if not ayudantes:
                raise ErrorPeticion(400, "Delegar necesita al menos un ayudante además del coordinador.",
                                    "delegado_sin_ayudantes")
            if len(ayudantes) > MAX_COLMENA:
                raise ErrorPeticion(400, f"Máximo {MAX_COLMENA} ayudantes a la vez, para cuidar la RAM.",
                                    "delegado_demasiados_ayudantes")
            if es_personalizada(ias[0]) or any(map(sin_herramientas, ayudantes)):
                raise ErrorPeticion(400, "Elige una IA integrada que coordine y ayudantes con herramientas.")
        elif modo == "colmena":
            constructores = ias[1:-1] if auditor else ias[1:]
            if len(constructores) < 2:
                raise ErrorPeticion(400, "Colmena necesita al menos 2 constructores que trabajen a la vez.",
                                    "colmena_pocos_constructores")
            if len(constructores) > MAX_COLMENA:
                raise ErrorPeticion(400, f"Máximo {MAX_COLMENA} constructores a la vez, para cuidar la RAM.",
                                    "colmena_demasiados_constructores")
            if auditor and ias[-1] not in ("claude", "codex"):
                raise ErrorPeticion(400, "El auditor debe leer los archivos en solo lectura: elige Claude o Codex, "
                                         "distinto de los constructores.", "colmena_auditor_invalido")
            if es_personalizada(ias[0]) or any(map(sin_herramientas, constructores)):
                raise ErrorPeticion(400, "Elige una IA integrada que planifique y constructores con herramientas.")
        elif modo in ("orquestado", "auditado") and (len(ias) < 2 or es_personalizada(ias[0])
                                                      or any(map(sin_herramientas, ias[1:]))):
            raise ErrorPeticion(400, "Elige primero una IA integrada que planifique y después uno o más constructores con herramientas.")
        elif modo == "revisar" and sin_herramientas(ias[0]):
            raise ErrorPeticion(400, "Para ejecutar y revisar, elige primero Claude, Gemini o Codex; "
                                    "las IAs de solo texto no pueden ejecutar cambios.")
        exigir_consentimiento_terceros(ias)   # tras los errores de petición (400), antes de crear la ronda
        ronda = Ronda(conv["id"], ias, modo, auditor)
        if reintentar:
            ronda.roles = [rol_original]  # no recalcular sobre una selección de una sola IA
            ronda.reintento = True
            equipo_original = ultimo.get("equipo")
            if isinstance(equipo_original, list) and equipo_original and all(
                    isinstance(x, str) and x in nombres_conocidos(config_reg) for x in equipo_original):
                ronda.equipo = list(equipo_original)
        with candado_rondas:
            actual = rondas.get(conv["id"])
            if actual and not actual.terminada:
                raise ErrorPeticion(409, "Ya hay una ronda en marcha en esa conversación.")
            rondas[conv["id"]] = ronda
        if reintentar:
            with candado:
                if conv["mensajes"] and conv["mensajes"][-1] is ultimo:
                    mensajes = conv["mensajes"][:-1]
                    try:
                        guardar({**conv, "mensajes": mensajes})
                    except ErrorPeticion:
                        ronda.terminar("error")
                        raise
                    conv["mensajes"] = mensajes
        threading.Thread(target=ejecutar_ronda, args=(ronda, conv), daemon=True).start()
        self._json({"ok": True, "conv": conv["id"], "ias": ias, "modo": modo})

    def _iniciar_mejor_de_n(self, datos):
        with candado:
            conv = self._conversacion(datos, crear=False)
            if not conv:
                raise ErrorPeticion(400, "Falta la conversación. Escribe un mensaje primero.")
        ias = datos.get("ias")
        validas = ias_registradas(leer_config())
        if not isinstance(ias, list) or not 2 <= len(ias) <= 4 or not all(isinstance(i, str) and i in validas for i in ias):
            raise ErrorPeticion(400, "Mejor de N necesita entre 2 y 4 IAs de GET /ias.")
        if len(set(ias)) != len(ias):
            raise ErrorPeticion(400, "Cada IA puede aparecer una sola vez en «ias».")
        apagadas = [validas[i]["nombre"] for i in ias if not validas[i]["activa"]]
        if apagadas:
            raise ErrorPeticion(400, f"{', '.join(apagadas)} está desactivada. Actívala en Ajustes › IAs conectadas.")
        solo_texto = [validas[i]["nombre"] for i in ias if i in IAS_SOLO_TEXTO]
        if solo_texto:
            raise ErrorPeticion(400, f"{', '.join(solo_texto)} no puede editar archivos: elige IAs que sí puedan.")
        proyecto = carpeta_proyecto(datos.get("proyecto"))
        if espacio_de(conv["id"]):
            raise ErrorPeticion(409, "Esta conversación trabaja en un espacio Git. Ciérralo o usa otro chat para "
                                     "Mejor de N.")
        _exigir_sin_ronda_activa(conv["id"])
        ronda = Ronda(conv["id"], ias, "libre")
        with candado_rondas:
            actual = rondas.get(conv["id"])
            if actual and not actual.terminada:
                raise ErrorPeticion(409, "Ya hay una ronda en marcha en esa conversación.")
            rondas[conv["id"]] = ronda      # reservada: ⏹ y /ronda/eventos ya la ven
        try:
            espacios = {e.ia: e for e in mejor_de_n.preparar(proyecto, ias, raiz_permitida=TRABAJO)}
        except (mejor_de_n.ErrorEspacio, OSError, subprocess.SubprocessError) as e:
            ronda.terminar("error")
            raise ErrorPeticion(400, str(e))
        id_ = secrets.token_hex(6)
        threading.Thread(target=ejecutar_mejor_de_n, args=(ronda, conv, id_, espacios, proyecto), daemon=True).start()
        self._json({"ok": True, "id": id_, "conv": conv["id"], "ias": ias})

    def _eventos_ronda(self):
        """Stream NDJSON de la ronda desde el evento «desde». Se puede cortar y volver a pedir:
        los eventos se guardan en memoria mientras dure la ronda (y hasta que empiece otra)."""
        q = parse_qs(urlsplit(self.path).query)
        id_ = (q.get("conv") or [""])[0]
        try:
            desde = max(0, int((q.get("desde") or ["0"])[0]))
        except ValueError:
            raise ErrorPeticion(400, "«desde» tiene que ser un número.")
        with candado_rondas:
            ronda = rondas.get(id_)
        if not ronda:
            raise ErrorPeticion(404, "No hay ninguna ronda en esa conversación.")
        self._ndjson_cabeceras()
        i = desde
        while True:
            nuevos, terminada = ronda.esperar(i, 15)
            for ev in nuevos:
                if not self._escribir_evento(ev):
                    return
            i += len(nuevos)
            if terminada and not nuevos:
                return
            if not nuevos and not self._escribir_evento({"t": "latido"}):
                return

    def _conversacion(self, datos, crear):
        """Con candado tomado: la conversación que manda la ventana. Sin id, una nueva si crear=True
        (o None). Con un id que no existe (p. ej. se borró desde otra ventana), 404."""
        id_ = datos.get("conv")
        if not id_:
            return nueva_conversacion() if crear else None
        try:
            return obtener(id_)
        except ConversacionDesconocida:
            raise ErrorPeticion(404, "Esta conversación ya no existe (¿se borró desde otra ventana?). "
                                     "Empieza una nueva.")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    for _flujo in (sys.stdout, sys.stderr):
        if hasattr(_flujo, "reconfigure"):
            try:
                _flujo.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    _carpeta_privada(TRABAJO)
    endurecer_permisos_existentes()
    try:
        servidor = abrir_servidor_http(15.0 if os.environ.pop("PARLEY_REINICIO", "") == "1" else 0.0)
        if procesos.es_windows():
            # Si lo relanzó el actualizador, el pid cambió: que `parley detener` encuentre el vigente.
            try:
                ESTADO.mkdir(parents=True, exist_ok=True)
                (ESTADO / "servidor.pid").write_text(f"{os.getpid()}\n", encoding="utf-8")
            except OSError:
                pass
    except OSError as e:
        raise SystemExit(f"No pude abrir el puerto {PUERTO}: {e}. ¿Ya hay otro chat abierto?")
    print("Parley", flush=True)
    print(f"  Claude Code: {'OK - ' + CLAUDE if CLAUDE else 'NO ENCONTRADO'}")
    print(f"  Antigravity (agy): {'OK - ' + AGY if AGY else 'NO ENCONTRADO'}")
    print(f"  Codex CLI: {'OK - ' + CODEX if CODEX else 'NO ENCONTRADO'}")
    print(f"  Carpeta de trabajo de las IAs: {TRABAJO}")
    asegurar_secreto_acceso()
    barrer_enlaces()
    barrer_mcp_configs()
    try:
        limpiar_contextos_huerfanos()
    except (OSError, ValueError, TypeError) as e:
        print(f"Aviso: no pude limpiar contextos huérfanos: {e}", file=sys.stderr)
    try:     # copias de Mejor de N que dejó un cierre de golpe
        mejor_de_n.limpiar_huerfanos()
    except OSError as e:
        print(f"Aviso: no pude limpiar copias de Mejor de N: {e}", file=sys.stderr)
    threading.Thread(target=_limpiar_contextos_periodicamente, daemon=True).start()
    print(f"\nAbre en tu navegador (el enlace vale una vez y caduca en {NONCE_VIDA} s):"
          f" http://127.0.0.1:{PUERTO}/?t={crear_enlace_unico()}")
    cmd_detener = "py parley.py detener" if procesos.es_windows() else "./chat-ias.sh detener"
    print(f"Para apagarlo: {cmd_detener} (o Ctrl + C si lo arrancaste a mano).\n", flush=True)
    signal.signal(signal.SIGTERM, cortar_al_salir)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        cortar_al_salir()
    finally:
        servidor.server_close()
