"""Registro único de IAs de Parley: las integradas y las que añade el usuario (cualquier CLI).

Es la única fuente de verdad sobre qué IAs existen. El servidor, la interfaz, los estilos y los textos
leen de aquí (vía GET /ias y /estado) en vez de tener las IAs escritas a mano.

Contrato de cada IA (ver docs/registro-ias.md):
    id          texto estable [a-z0-9-]: no cambia al renombrar. Las integradas conservan sus ids históricos
                ("deepseek" es OpenRouter free) para no romper historiales ni config.json.
    nombre      nombre visible (editable en las personalizadas).
    inicial     letra del monograma (.ia-mono).
    color       "c1"…"c10" → la interfaz lo pinta como var(--ia-<color>).
    plan        "pago" | "gratuita" (etiqueta neutra, sin jerarquía).
    metrica     "cuota" | "tokens" | "sin_datos" (forma del anillo de la pantalla 06).
    tipo        "cli" (claude/gemini/codex) | "omniroute" (solo texto, HTTP) | "personalizada" (CLI del usuario).
    solo_texto  no recibe herramientas ni archivos en el prompt.
    integrada   viene con Parley (no se puede quitar ni renombrar; sí desactivar).
    comando     lo que se ve en la interfaz; en las personalizadas, la plantilla que se ejecuta.
    entrada     solo personalizadas: "argumento" ({prompt} como argumento aparte) | "stdin".
    activa      aparece en «Quién responde».

Seguridad del comando personalizado: la plantilla se parte en argumentos ANTES de sustituir {prompt}, el proceso se
lanza sin shell y {prompt} solo puede ser un argumento entero. Se rechazan shells e intérpretes con -c/-e delante de
{prompt}, que volverían a convertir el mensaje en código.
"""
from __future__ import annotations

import re
import shlex
import unicodedata
from pathlib import PurePath

MARCADOR = "{prompt}"
COLORES = tuple(f"c{i}" for i in range(1, 11))
PLANES = ("pago", "gratuita")
METRICAS = ("cuota", "tokens", "sin_datos")
ENTRADAS = ("argumento", "stdin")
MAX_PERSONALIZADAS = 10
MAX_NOMBRE = 40
MAX_COMANDO = 500
RE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,23}")
NOMBRES_RESERVADOS = {"tú", "tu", "sistema", "todos", "parley"}

INTEGRADAS = (
    {"id": "claude", "nombre": "Claude", "inicial": "C", "color": "c1", "plan": "pago", "metrica": "cuota",
     "tipo": "cli", "comando": "claude"},
    {"id": "gemini", "nombre": "Gemini", "inicial": "G", "color": "c2", "plan": "gratuita", "metrica": "tokens",
     "tipo": "cli", "comando": "agy"},
    {"id": "codex", "nombre": "Codex", "inicial": "X", "color": "c3", "plan": "pago", "metrica": "cuota",
     "tipo": "cli", "comando": "codex"},
    {"id": "deepseek", "nombre": "OpenRouter free", "inicial": "O", "color": "c4", "plan": "gratuita",
     "metrica": "tokens", "tipo": "omniroute", "comando": "omniroute"},
    {"id": "aistudio", "nombre": "Gemini AI Studio", "inicial": "A", "color": "c5", "plan": "gratuita",
     "metrica": "tokens", "tipo": "omniroute", "comando": "omniroute"},
)
IDS_INTEGRADAS = tuple(d["id"] for d in INTEGRADAS)

# Lanzar uno de estos con {prompt} como argumento convertiría el mensaje del chat en código.
_SHELLS = {"sh", "bash", "zsh", "fish", "dash", "ksh", "mksh", "csh", "tcsh", "ash", "busybox", "cmd", "powershell",
           "pwsh", "env", "xargs", "eval", "exec", "sudo", "doas", "su", "nohup", "setsid", "time", "nice", "timeout",
           "script", "ssh", "wsl"}
# Intérpretes y lanzadores: interpretan o lanzan lo que reciben. Solo se admiten si lo PRIMERO que reciben es un
# argumento fijo (un script, un paquete, un subcomando), nunca una opción (-c, -e, -m, -r…), «-» ni {prompt}; y
# nunca a secas leyendo stdin (`python3` sin script ejecutaría el mensaje). Es una lista de bloqueo amplia, no
# perfecta: la pantalla avisa de que el comando es del usuario y corre con sus permisos.
_INTERPRETES = re.compile(
    r"(python|pypy|ipython|py|node|nodejs|deno|bun|perl|ruby|irb|php|lua|luajit|tclsh|wish|osascript|awk|gawk|mawk|"
    r"nawk|sed|gsed|r|rscript|julia|java|jshell|groovy|scala|kotlin|ghci|runghc|guile|racket|sbcl|clisp|erl|elixir|"
    r"iex|xdg-open|open|start|wscript|cscript|mshta|rundll32|regsvr32|msiexec)[\d.\-]*", re.I)
# Lanzadores con subcomando que a su vez lanza un programa («uv run X», «docker run X», «npm exec X»):
# los DOS primeros argumentos tienen que ser fijos.
_LANZADORES = re.compile(
    r"(npx|npm|pnpm|yarn|uvx|uv|pipx|pip|poetry|cargo|go|make|cmake|docker|podman|git|find|watch|tmux|screen|"
    r"parallel|strace|ltrace|gdb|unshare|nsenter|systemd-run|chroot|flatpak|snap|bwrap|firejail)[\d.\-]*", re.I)


class ErrorRegistro(ValueError):
    """Dato no válido para el registro: el mensaje se muestra tal cual al usuario."""


def _ejecutable_base(ruta: str) -> str:
    nombre = PurePath(ruta.replace("\\", "/")).name.lower()
    return nombre[:-4] if nombre.endswith((".exe", ".cmd", ".bat", ".com", ".ps1")) else nombre


def partir_comando(comando: str, entrada: str) -> list[str]:
    """Valida la plantilla y la devuelve partida en argumentos (aún con {prompt}). Lanza ErrorRegistro."""
    if not isinstance(comando, str) or not comando.strip():
        raise ErrorRegistro("Escribe el comando que abre la IA.")
    if len(comando) > MAX_COMANDO or any(ord(c) < 32 for c in comando):
        raise ErrorRegistro(f"El comando no puede pasar de {MAX_COMANDO} caracteres ni llevar saltos de línea.")
    if entrada not in ENTRADAS:
        raise ErrorRegistro("Elige cómo recibe el mensaje: como argumento o por entrada estándar.")
    try:
        partes = shlex.split(comando, posix=True)
    except ValueError:
        raise ErrorRegistro("El comando tiene comillas sin cerrar.") from None
    if not partes:
        raise ErrorRegistro("Escribe el comando que abre la IA.")
    if MARCADOR in partes[0]:
        raise ErrorRegistro("El programa tiene que ir primero; {prompt} va después, como argumento.")
    usos = [i for i, p in enumerate(partes) if MARCADOR in p]
    if any(partes[i] != MARCADOR for i in usos):
        raise ErrorRegistro("{prompt} tiene que ir solo, como argumento aparte (no pegado a otro texto).")
    if entrada == "argumento" and len(usos) != 1:
        raise ErrorRegistro("Pon {prompt} una vez en el comando, donde va el mensaje.")
    if entrada == "stdin" and usos:
        raise ErrorRegistro("Con entrada estándar el comando no lleva {prompt}: el mensaje se le envía aparte.")
    base = _ejecutable_base(partes[0])
    if base in _SHELLS:
        raise ErrorRegistro(f"Por seguridad no se admite «{base}» como programa: lanza la IA directamente.")
    fijos = 2 if _LANZADORES.fullmatch(base) else 1 if _INTERPRETES.fullmatch(base) else 0
    for arg in (partes[1:fijos + 1] + [""] * fijos)[:fijos]:
        if not arg or arg == MARCADOR or arg.startswith("-") or arg.startswith("/") and len(arg) <= 3:
            raise ErrorRegistro(f"Con «{base}» pon primero el script o el subcomando fijo de la IA "
                                f"(p. ej. «{base} mi_ia.py {{prompt}}»): así el mensaje nunca se ejecuta como código.")
    return partes


def construir_argv(ia: dict, prompt: str) -> tuple[list[str], str | None]:
    """(argv, texto_para_stdin). El prompt nunca pasa por un shell ni se reparte en varios argumentos."""
    partes = partir_comando(ia.get("comando", ""), ia.get("entrada", ""))
    prompt = prompt.replace("\x00", "")          # un NUL no cabe en un argumento y rompería el lanzamiento
    if ia["entrada"] == "stdin":
        return partes, prompt
    return [prompt if p == MARCADOR else p for p in partes], None


def _limpiar_nombre(nombre) -> str:
    if not isinstance(nombre, str):
        raise ErrorRegistro("Escribe un nombre para la IA.")
    nombre = " ".join(unicodedata.normalize("NFC", nombre).split())
    if not 1 <= len(nombre) <= MAX_NOMBRE:
        raise ErrorRegistro(f"El nombre tiene que tener entre 1 y {MAX_NOMBRE} caracteres.")
    if any(unicodedata.category(c).startswith("C") for c in nombre) or any(c in nombre for c in "[]<>"):
        raise ErrorRegistro("El nombre tiene caracteres no válidos.")
    return nombre


def _inicial(nombre: str) -> str:
    return next((c.upper() for c in nombre if c.isalnum()), "?")


def _id_desde(nombre: str, usados: set[str]) -> str:
    base = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:18] or "ia"
    candidato, n = f"p-{base}"[:24], 2
    while candidato in usados:
        candidato, n = f"p-{base}"[:20] + f"-{n}", n + 1
    return candidato


def normalizar_personalizada(datos, existentes: list[dict], id_editado: str | None = None) -> dict:
    """Valida una IA personalizada nueva (o editada si `id_editado`) y la devuelve lista para guardar."""
    if not isinstance(datos, dict):
        raise ErrorRegistro("Se esperaba un objeto JSON.")
    otras = [p for p in existentes if p.get("id") != id_editado]
    if id_editado is None and len(existentes) >= MAX_PERSONALIZADAS:
        raise ErrorRegistro(f"Puedes añadir como máximo {MAX_PERSONALIZADAS} IAs propias.")
    nombre = _limpiar_nombre(datos.get("nombre"))
    ocupados = {d["nombre"].casefold() for d in INTEGRADAS} | {p["nombre"].casefold() for p in otras}
    if nombre.casefold() in ocupados or nombre.casefold() in NOMBRES_RESERVADOS:
        raise ErrorRegistro(f"Ya hay una IA llamada «{nombre}» (o es un nombre reservado).")
    entrada = datos.get("entrada", "argumento")
    comando = datos.get("comando")
    partir_comando(comando, entrada)
    plan = datos.get("plan", "gratuita")
    if plan not in PLANES:
        raise ErrorRegistro("El plan tiene que ser «pago» o «gratuita».")
    color = datos.get("color")
    usados_color = {d["color"] for d in INTEGRADAS} | {p.get("color") for p in otras}
    if color is None:
        color = next((c for c in COLORES if c not in usados_color), COLORES[len(otras) % len(COLORES)])
    elif color not in COLORES:
        raise ErrorRegistro("El color tiene que ser uno de c1…c10.")
    id_ = id_editado or _id_desde(nombre, set(IDS_INTEGRADAS) | {p.get("id") for p in existentes})
    return {"id": id_, "nombre": nombre, "color": color, "plan": plan, "comando": comando.strip(), "entrada": entrada}


def personalizadas_validas(lista) -> list[dict]:
    """Lo guardado en config.json, filtrado: una entrada corrupta o editada a mano no llega a ejecutarse."""
    if not isinstance(lista, list):
        return []
    buenas: list[dict] = []
    for p in lista[:MAX_PERSONALIZADAS]:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not RE_ID.fullmatch(p["id"]) \
                or not p["id"].startswith("p-") or any(b["id"] == p["id"] for b in buenas):
            continue
        try:
            buenas.append(normalizar_personalizada(p, buenas, id_editado=p["id"]))
        except ErrorRegistro:
            continue
    return buenas


def todas(config: dict) -> list[dict]:
    """Todas las IAs (integradas primero, en su orden) con los campos del contrato."""
    inactivas = set(config.get("ias_inactivas") or [])
    res = [{**d, "inicial": d["inicial"], "solo_texto": d["tipo"] == "omniroute", "integrada": True,
            "entrada": None, "activa": d["id"] not in inactivas} for d in INTEGRADAS]
    for p in personalizadas_validas(config.get("ias_personalizadas")):
        res.append({**p, "inicial": _inicial(p["nombre"]), "metrica": "sin_datos", "tipo": "personalizada",
                    "solo_texto": True, "integrada": False, "activa": p["id"] not in inactivas})
    return res


def por_id(config: dict) -> dict[str, dict]:
    return {d["id"]: d for d in todas(config)}
