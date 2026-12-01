"""Diagnóstico local de dependencias, sesiones y entorno para Parley.

Comprueba Python, `claude`, `agy` (Antigravity), `codex` (opcional), OmniRoute
(opcional), la carpeta de trabajo y los accesos del menú sin ejecutar
instaladores, `sudo` ni gastar tokens.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import procesos

NAVEGADORES = (
    "brave-origin",
    "brave",
    "brave-browser",
    "chromium",
    "google-chrome-stable",
    "google-chrome",
    "vivaldi",
    "microsoft-edge-stable",
    "microsoft-edge",
    "firefox",
)

NAVEGADORES_WINDOWS = (
    ("Microsoft Edge", Path("Microsoft/Edge/Application/msedge.exe")),
    ("Google Chrome", Path("Google/Chrome/Application/chrome.exe")),
    ("Brave", Path("BraveSoftware/Brave-Browser/Application/brave.exe")),
    ("Mozilla Firefox", Path("Mozilla Firefox/firefox.exe")),
)

CACHE_TTL = 30.0
_cache_candado = threading.Lock()
_cache_resultado: tuple[float, tuple, dict] | None = None


def _es_windows() -> bool:
    return procesos.es_windows()


def buscar_binario(nombre: str, home: Path | None = None) -> str | None:
    """Busca un ejecutable en PATH y carpetas habituales del usuario (Linux y Windows)."""
    return procesos.buscar_ejecutable(nombre, home=home, es_windows=_es_windows())


def _ejecutar(cmd: list[str], timeout: float = 5.0) -> tuple[int | None, str, str]:
    """Ejecuta un comando corto de diagnóstico sin shell ni stdin."""
    win = _es_windows()
    try:
        cmd_seguro = procesos.resolver_comando_seguro(cmd, es_windows=win)
        extra = {"creationflags": procesos.CREATE_NO_WINDOW} if win and sys.platform == "win32" else {}
        r = subprocess.run(
            cmd_seguro,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            **extra,
        )
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except (OSError, subprocess.TimeoutExpired, procesos.ErrorComandoInseguro):
        return None, "", ""


def _extraer_version(texto: str) -> str:
    m = re.search(r"\d+\.\d+(?:\.\d+)?", texto or "")
    return m.group(0) if m else (texto.splitlines()[0][:40] if texto else "")


def _diagnosticar_python() -> dict:
    v = sys.version_info
    ver = f"{v.major}.{v.minor}.{v.micro}"
    ok = (v.major, v.minor) >= (3, 10)
    win = _es_windows()
    return {
        "id": "python",
        "titulo": "Python 3",
        "categoria": "esencial",
        "esencial": True,
        "estado": "ok" if ok else "aviso",
        "version": ver,
        "ruta": sys.executable,
        "autenticado": None,
        "resumen": f"Listo · Python {ver}" if ok else f"Versión antigua ({ver})",
        "detalle": (
            "El servidor local de Parley funciona con la biblioteca estándar de Python, sin dependencias externas."
            if ok
            else "Se recomienda Python 3.10 o superior para ejecutar Parley con normalidad."
        ),
        "pasos_guia": [] if ok else [
            {
                "titulo": "Actualiza Python 3",
                "descripcion": (
                    "Instala Python 3.12+ desde python.org o Microsoft Store (marca «Add python.exe to PATH»)."
                    if win
                    else "Instala Python 3.10+ desde el gestor de paquetes de tu distribución Linux."
                ),
                "comando": "winget install --id Python.Python.3.12 -e" if win else "python3 --version",
            }
        ],
    }


def _paso_powershell() -> dict:
    return {
        "titulo": "Abre una ventana de PowerShell",
        "descripcion": "Pulsa la tecla Windows, escribe «PowerShell» y pulsa Enter. Se abre una ventana azul o negra: ahí se pegan los comandos de abajo (clic derecho = pegar).",
        "comando": "",
    }


def _diagnosticar_claude(claude_bin: str | None) -> dict:
    win = _es_windows()
    guia_instalar = (
        {
            "titulo": "Instala Claude Code en Windows",
            "descripcion": "Usa el instalador oficial de Anthropic vía winget (binario nativo, sin administrador). Al terminar, cierra y vuelve a abrir PowerShell y pulsa «Volver a comprobar».",
            "comando": "winget install --id Anthropic.ClaudeCode -e",
        }
        if win
        else {
            "titulo": "Instala Claude Code desde el instalador oficial",
            "descripcion": "Descarga el instalador oficial desde docs.anthropic.com o instálalo con el paquete nativo de tu usuario.",
            "comando": "npm install -g @anthropic-ai/claude-code --prefix ~/.local",
        }
    )
    guia_login = {
        "titulo": "Inicia sesión con tu cuenta de Claude",
        "descripcion": "Abre el acceso web en tu navegador y vincula tu suscripción (Pro/Max) o cuenta.",
        "comando": "claude auth login",
    }
    if not claude_bin:
        pasos = [guia_instalar, guia_login]
        if win:
            guia_git = {
                "titulo": "Instala Git for Windows (requisito de Claude Code)",
                "descripcion": "Claude Code necesita Git Bash en Windows. Al terminar, cierra y vuelve a abrir PowerShell antes del siguiente paso.",
                "comando": "winget install --id Git.Git -e",
            }
            falta_git = not buscar_binario("git")
            pasos = [_paso_powershell()] + ([guia_git] if falta_git else []) + [guia_instalar, guia_login]
        return {
            "id": "claude",
            "titulo": "Claude Code",
            "categoria": "esencial",
            "esencial": True,
            "estado": "error",
            "version": "",
            "ruta": "",
            "autenticado": False,
            "resumen": "No encontrado",
            "detalle": (
                "Falta el ejecutable `claude.exe` en tu PATH."
                if win
                else "Falta el ejecutable `claude` en el PATH o en ~/.local/bin."
            ),
            "pasos_guia": pasos,
        }

    rc_ver, out_ver, _ = _ejecutar([claude_bin, "--version"], timeout=5.0)
    version = _extraer_version(out_ver) if rc_ver == 0 else ""

    rc_auth, out_auth, err_auth = _ejecutar([claude_bin, "auth", "status"], timeout=5.0)
    autenticado = False
    metodo = ""
    plan = ""
    if out_auth:
        try:
            datos = json.loads(out_auth)
            if isinstance(datos, dict):
                autenticado = bool(datos.get("loggedIn"))
                metodo = str(datos.get("authMethod") or "")
                plan = str(datos.get("planTier") or datos.get("subscriptionType") or "")
        except ValueError:
            pass
    elif rc_auth == 0 and "logged" in (out_auth + err_auth).lower():
        autenticado = True

    if autenticado:
        extras = [p for p in (f"v{version}" if version else "", "sesión iniciada", f"plan {plan}" if plan else metodo) if p]
        return {
            "id": "claude",
            "titulo": "Claude Code",
            "categoria": "esencial",
            "esencial": True,
            "estado": "ok",
            "version": version,
            "ruta": claude_bin,
            "autenticado": True,
            "resumen": " · ".join(extras),
            "detalle": "Instalado y con sesión activa. Listo para responder y editar en la carpeta de trabajo.",
            "pasos_guia": [guia_login],
        }

    return {
        "id": "claude",
        "titulo": "Claude Code",
        "categoria": "esencial",
        "esencial": True,
        "estado": "aviso",
        "version": version,
        "ruta": claude_bin,
        "autenticado": False,
        "resumen": f"Instalado{f' (v{version})' if version else ''} · falta iniciar sesión",
        "detalle": "Claude Code está instalado, pero todavía no tiene una sesión iniciada en este equipo.",
        "pasos_guia": [guia_login],
    }


def _tiene_credencial_agy(home: Path) -> bool:
    rutas = [home / ".config" / "antigravity" / "credential-user-scope"]
    if _es_windows():
        for var in ("APPDATA", "LOCALAPPDATA"):
            base = os.environ.get(var)
            if base:
                rutas.append(Path(base) / "antigravity" / "credential-user-scope")
    for cred in rutas:
        try:
            if cred.is_file() and cred.stat().st_size > 0:
                return True
        except OSError:
            continue
    return False


def _diagnosticar_gemini(agy_bin: str | None, home: Path) -> dict:
    win = _es_windows()
    guia_instalar = (
        {
            "titulo": "Instala Antigravity (agy) en Windows",
            "descripcion": "Ejecuta el instalador oficial de Google Antigravity CLI en PowerShell (deja `agy.exe` en `%LOCALAPPDATA%\\agy\\bin`). Al terminar, cierra y vuelve a abrir PowerShell y pulsa «Volver a comprobar».",
            "comando": "irm https://antigravity.google/cli/install.ps1 | iex",
        }
        if win
        else {
            "titulo": "Descarga e instala Antigravity (agy)",
            "descripcion": "Instala la CLI oficial de Antigravity desde su web oficial en ~/.local/bin o en tu PATH y pulsa «Volver a comprobar».",
            "comando": "",
        }
    )
    guia_login = {
        "titulo": "Inicia sesión en Antigravity",
        "descripcion": "Abre `agy` una vez en una terminal para completar el inicio de sesión con tu cuenta de Google.",
        "comando": "agy",
    }
    if not agy_bin:
        pasos = ([_paso_powershell()] if win else []) + [guia_instalar, guia_login]
        return {
            "id": "gemini",
            "titulo": "Gemini (Antigravity)",
            "categoria": "esencial",
            "esencial": True,
            "estado": "error",
            "version": "",
            "ruta": "",
            "autenticado": False,
            "resumen": "No encontrado",
            "detalle": (
                "Falta el ejecutable `agy.exe` en tu PATH."
                if win
                else "Falta el ejecutable `agy` en el PATH o en ~/.local/bin."
            ),
            "pasos_guia": pasos,
        }

    rc_ver, out_ver, _ = _ejecutar([agy_bin, "--version"], timeout=5.0)
    version = _extraer_version(out_ver) if rc_ver == 0 else ""

    rc_mod, out_mod, err_mod = _ejecutar([agy_bin, "models"], timeout=8.0)
    modelos = [
        ln for ln in out_mod.splitlines()
        if re.match(r"^\s*gemini-[\w.\-]+", ln)
    ]
    tiene_cred = _tiene_credencial_agy(home)
    salida_baja = f"{out_mod}\n{err_mod}".lower()
    pide_login = any(k in salida_baja for k in ("login", "auth", "sign in", "unauthorized", "credential"))

    if rc_mod == 0 and modelos:
        return {
            "id": "gemini",
            "titulo": "Gemini (Antigravity)",
            "categoria": "esencial",
            "esencial": True,
            "estado": "ok",
            "version": version,
            "ruta": agy_bin,
            "autenticado": True,
            "resumen": f"v{version} · sesión activa ({len(modelos)} modelos)" if version else f"Sesión activa ({len(modelos)} modelos)",
            "detalle": "Antigravity está instalado y responde con modelos disponibles.",
            "pasos_guia": [guia_login],
        }

    if not tiene_cred or pide_login:
        return {
            "id": "gemini",
            "titulo": "Gemini (Antigravity)",
            "categoria": "esencial",
            "esencial": True,
            "estado": "aviso",
            "version": version,
            "ruta": agy_bin,
            "autenticado": False,
            "resumen": f"Instalado{f' (v{version})' if version else ''} · falta iniciar sesión",
            "detalle": "Antigravity está instalado, pero no se detectó una sesión válida.",
            "pasos_guia": [guia_login],
        }

    return {
        "id": "gemini",
        "titulo": "Gemini (Antigravity)",
        "categoria": "esencial",
        "esencial": True,
        "estado": "aviso",
        "version": version,
        "ruta": agy_bin,
        "autenticado": False,
        "resumen": f"Instalado{f' (v{version})' if version else ''} · no respondió al listar modelos",
        "detalle": "Hay credenciales locales, pero `agy models` no devolvió modelos. Verifica tu conexión o vuelve a iniciar sesión.",
        "pasos_guia": [
            {
                "titulo": "Comprueba `agy models` en terminal",
                "descripcion": "Si devuelve un error de sesión o red, sigue las instrucciones que muestre.",
                "comando": "agy models",
            },
            guia_login,
        ],
    }


def _diagnosticar_codex(codex_bin: str | None) -> dict:
    win = _es_windows()
    guia_instalar = {
        "titulo": "Instala Codex CLI (opcional)",
        "descripcion": (
            "Instala Codex CLI con npm. Al terminar, cierra y vuelve a abrir PowerShell y pulsa «Volver a comprobar»."
            if win
            else "Solo hace falta si quieres sumar Codex (OpenAI) como participante con herramientas."
        ),
        "comando": "npm install -g @openai/codex" if win else "npm install -g @openai/codex --prefix ~/.local",
    }
    guia_login = {
        "titulo": "Inicia sesión en Codex",
        "descripcion": "Vincula tu cuenta de ChatGPT (Plus/Pro) o una API key de OpenAI.",
        "comando": "codex login",
    }
    if not codex_bin:
        pasos = [guia_instalar, guia_login]
        if win:
            guia_node = {
                "titulo": "Instala Node.js (necesario para Codex)",
                "descripcion": "Codex usa npm (incluido con Node.js). Al terminar, cierra y vuelve a abrir PowerShell antes de pegar el siguiente comando.",
                "comando": "winget install --id OpenJS.NodeJS.LTS -e",
            }
            falta_npm = not buscar_binario("npm")
            pasos = [_paso_powershell()] + ([guia_node] if falta_npm else []) + [guia_instalar, guia_login]
        return {
            "id": "codex",
            "titulo": "Codex (OpenAI)",
            "categoria": "opcional",
            "esencial": False,
            "estado": "opcional",
            "version": "",
            "ruta": "",
            "autenticado": False,
            "resumen": "No instalado (opcional)",
            "detalle": "Es opcional: Parley funciona con Claude y Gemini aunque Codex no esté instalado. Si lo instalas, puede leer y editar en la carpeta de trabajo.",
            "pasos_guia": pasos,
        }

    rc_ver, out_ver, _ = _ejecutar([codex_bin, "--version"], timeout=5.0)
    version = _extraer_version(out_ver) if rc_ver == 0 else ""

    rc_auth, out_auth, err_auth = _ejecutar([codex_bin, "login", "status"], timeout=5.0)
    salida_baja = f"{out_auth}\n{err_auth}".lower()
    autenticado = rc_auth == 0 and "logged in" in salida_baja and "not logged in" not in salida_baja

    if autenticado:
        metodo = (
            "sesión ChatGPT"
            if "chatgpt" in salida_baja
            else ("API key" if "api key" in salida_baja else "sesión iniciada")
        )
        extras = [p for p in (f"v{version}" if version else "", metodo) if p]
        return {
            "id": "codex",
            "titulo": "Codex (OpenAI)",
            "categoria": "opcional",
            "esencial": False,
            "estado": "ok",
            "version": version,
            "ruta": codex_bin,
            "autenticado": True,
            "resumen": " · ".join(extras),
            "detalle": "Instalado y con sesión activa. Listo para responder y editar en la carpeta de trabajo.",
            "pasos_guia": [guia_login],
        }

    return {
        "id": "codex",
        "titulo": "Codex (OpenAI)",
        "categoria": "opcional",
        "esencial": False,
        "estado": "aviso",
        "version": version,
        "ruta": codex_bin,
        "autenticado": False,
        "resumen": f"Instalado{f' (v{version})' if version else ''} · falta iniciar sesión",
        "detalle": "Codex CLI está instalado, pero todavía no tiene una sesión iniciada en este equipo.",
        "pasos_guia": [guia_login],
    }


def _omniroute_activo(omniroute_url: str) -> bool:
    url = urlsplit(omniroute_url)
    host = url.hostname or "127.0.0.1"
    puerto = url.port or (443 if url.scheme == "https" else 80)
    try:
        with socket.create_connection((host, puerto), timeout=0.8):
            return True
    except OSError:
        return False


def _diagnosticar_omniroute(omniroute_url: str, home: Path) -> dict:
    win = _es_windows()
    activo = _omniroute_activo(omniroute_url)
    binario = buscar_binario("omniroute", home=home)
    rutas_clave = [home / ".config" / "parley" / "deepseek.key"]
    if win and os.environ.get("APPDATA"):
        rutas_clave.insert(0, Path(os.environ["APPDATA"]) / "Parley" / "deepseek.key")
    clave_ok = any(p.is_file() for p in rutas_clave)
    pasos = [
        {
            "titulo": "Instala OmniRoute (opcional)",
            "descripcion": "Solo hace falta si quieres sumar OpenRouter free como participante de solo texto.",
            "comando": (
                "npm install -g omniroute --include=optional"
                if win
                else "npm install -g omniroute --include=optional --prefix ~/.local"
            ),
        },
        {
            "titulo": "Arranca el servicio local",
            "descripcion": "Expone el puerto local 20128 en segundo plano.",
            "comando": "omniroute serve --daemon --no-open",
        },
    ]
    if activo:
        resumen = "Activo en 127.0.0.1:20128"
        if clave_ok:
            resumen += " · clave local detectada"
        return {
            "id": "omniroute",
            "titulo": "OpenRouter free (OmniRoute)",
            "categoria": "opcional",
            "esencial": False,
            "estado": "ok",
            "version": "",
            "ruta": binario or "",
            "autenticado": None,
            "resumen": resumen,
            "detalle": "Opcional y listo: OpenRouter free puede participar como colega de solo texto.",
            "pasos_guia": pasos,
        }

    return {
        "id": "omniroute",
        "titulo": "OpenRouter free (OmniRoute)",
        "categoria": "opcional",
        "esencial": False,
        "estado": "opcional",
        "version": "",
        "ruta": binario or "",
        "autenticado": None,
        "resumen": "Instalado, pero detenido (opcional)" if binario else "No activo (opcional)",
        "detalle": "Es opcional: Parley funciona con Claude y Gemini aunque OmniRoute esté apagado. Solo añade una tercera IA de solo texto.",
        "pasos_guia": [pasos[1]] if binario else pasos,
    }


def _diagnosticar_trabajo(trabajo: Path) -> dict:
    win = _es_windows()
    existe = trabajo.is_dir()
    escribible = existe and os.access(trabajo, os.W_OK | os.X_OK)
    if existe and escribible:
        return {
            "id": "trabajo",
            "titulo": "Carpeta de trabajo",
            "categoria": "entorno",
            "esencial": True,
            "estado": "ok",
            "version": "",
            "ruta": str(trabajo),
            "autenticado": None,
            "resumen": f"Lista · {trabajo}",
            "detalle": "Las IAs crean y editan archivos aquí, separadas del código del programa.",
            "pasos_guia": [],
        }
    cmd_crear = (
        f'New-Item -ItemType Directory -Force -Path "{trabajo}"'
        if win
        else f"mkdir -p {shlex.quote(str(trabajo))}"
    )
    return {
        "id": "trabajo",
        "titulo": "Carpeta de trabajo",
        "categoria": "entorno",
        "esencial": True,
        "estado": "error",
        "version": "",
        "ruta": str(trabajo),
        "autenticado": None,
        "resumen": "Sin permisos de escritura" if existe else "Carpeta no creada",
        "detalle": f"Parley necesita escribir en {trabajo} para guardar adjuntos y archivos del proyecto.",
        "pasos_guia": [
            {
                "titulo": "Crea la carpeta con permisos de usuario",
                "descripcion": "Asegura que la carpeta exista y te pertenezca.",
                "comando": cmd_crear,
            }
        ],
    }


def _navegador_windows() -> str:
    raices = [
        Path(p)
        for p in (
            os.environ.get("ProgramFiles(x86)"),
            os.environ.get("ProgramFiles"),
            os.environ.get("LOCALAPPDATA"),
        )
        if p
    ]
    for nombre, rel in NAVEGADORES_WINDOWS:
        for base in raices:
            if (base / rel).is_file():
                return nombre
    return ""


def _diagnosticar_menu(home: Path, raiz: Path) -> dict:
    if _es_windows():
        appdata = os.environ.get("APPDATA")
        menu_dir = (
            Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Parley"
            if appdata
            else home / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Parley"
        )
        iniciar = menu_dir / "Parley.lnk"
        detener = menu_dir / "Detener Parley.lnk"
        accesos_ok = iniciar.is_file() and detener.is_file()
        navegador = _navegador_windows()
        cmd_instalar = f'powershell -ExecutionPolicy Bypass -File "{raiz / "instalar.ps1"}"'
        if accesos_ok:
            nav_txt = f"navegador {navegador}" if navegador else "usa navegador predeterminado"
            return {
                "id": "menu",
                "titulo": "Accesos y navegador",
                "categoria": "entorno",
                "esencial": False,
                "estado": "ok",
                "version": "",
                "ruta": str(menu_dir),
                "autenticado": None,
                "resumen": f"Accesos instalados · {nav_txt}",
                "detalle": "«Parley» y «Detener Parley» están en tu menú Inicio de Windows.",
                "pasos_guia": [
                    {
                        "titulo": "Reinstalar accesos si mueves la carpeta",
                        "descripcion": "Actualiza los accesos del menú Inicio ejecutando instalar.ps1.",
                        "comando": cmd_instalar,
                    }
                ],
            }
        return {
            "id": "menu",
            "titulo": "Accesos y navegador",
            "categoria": "entorno",
            "esencial": False,
            "estado": "aviso",
            "version": "",
            "ruta": str(menu_dir),
            "autenticado": None,
            "resumen": f"Faltan accesos del menú Inicio · {navegador or 'navegador predeterminado'}",
            "detalle": "Puedes abrir Parley con `python parley.py iniciar` o crear los accesos en el menú Inicio.",
            "pasos_guia": [
                {
                    "titulo": "Crea los accesos en el menú Inicio",
                    "descripcion": "Ejecuta el instalador PowerShell incluido en la carpeta de Parley.",
                    "comando": cmd_instalar,
                }
            ],
        }

    apps = home / ".local" / "share" / "applications"
    iniciar = apps / "chat-ias-iniciar.desktop"
    detener = apps / "chat-ias-detener.desktop"
    accesos_ok = False
    try:
        accesos_ok = (
            iniciar.is_file()
            and detener.is_file()
            and "X-Chat-IAs=1" in iniciar.read_text(encoding="utf-8", errors="replace")
            and "X-Chat-IAs=1" in detener.read_text(encoding="utf-8", errors="replace")
        )
    except OSError:
        accesos_ok = False

    navegador = next((n for n in NAVEGADORES if shutil.which(n)), "")
    cmd_instalar = f"cd {shlex.quote(str(raiz))} && ./instalar.sh"
    if accesos_ok:
        nav_txt = f"navegador {navegador}" if navegador else "usa navegador predeterminado"
        return {
            "id": "menu",
            "titulo": "Accesos y navegador",
            "categoria": "entorno",
            "esencial": False,
            "estado": "ok",
            "version": "",
            "ruta": str(apps),
            "autenticado": None,
            "resumen": f"Accesos instalados · {nav_txt}",
            "detalle": "«Parley» y «Detener Parley» están en tu menú de aplicaciones.",
            "pasos_guia": [
                {
                    "titulo": "Reinstalar accesos si mueves la carpeta",
                    "descripcion": "Actualiza los archivos .desktop si cambias Parley de ubicación.",
                    "comando": cmd_instalar,
                }
            ],
        }
    return {
        "id": "menu",
        "titulo": "Accesos y navegador",
        "categoria": "entorno",
        "esencial": False,
        "estado": "aviso",
        "version": "",
        "ruta": str(apps),
        "autenticado": None,
        "resumen": f"Faltan accesos del menú · {navegador or 'sin navegador detectado'}",
        "detalle": "Puedes abrir Parley igualmente desde terminal, o añadir «Parley» y «Detener Parley» al menú.",
        "pasos_guia": [
            {
                "titulo": "Crea los accesos en el menú de aplicaciones",
                "descripcion": "Ejecuta el script incluido en la carpeta de Parley.",
                "comando": cmd_instalar,
            }
        ],
    }


def _leer_version_parley(raiz: Path) -> str:
    try:
        return (raiz / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def diagnosticar(
    *,
    refrescar: bool = False,
    claude_bin: str | None = None,
    agy_bin: str | None = None,
    codex_bin: str | None = None,
    trabajo: Path | None = None,
    home: Path | None = None,
    omniroute_url: str = "http://127.0.0.1:20128/v1",
    raiz: Path | None = None,
) -> dict:
    """Ejecuta el diagnóstico completo del entorno de Parley (con caché corta)."""
    global _cache_resultado
    home_p = home or Path.home()
    raiz_p = raiz or Path(__file__).resolve().parent
    trabajo_p = trabajo or Path(os.environ.get("CHAT_IAS_TRABAJO") or home_p / "proyectos" / "chat-ias-trabajo")
    if refrescar:
        procesos.refrescar_path_windows()
    claude_p = claude_bin if claude_bin is not None else buscar_binario("claude", home=home_p)
    agy_p = agy_bin if agy_bin is not None else buscar_binario("agy", home=home_p)
    codex_p = codex_bin if codex_bin is not None else buscar_binario("codex", home=home_p)

    clave_cache = (claude_p or "", agy_p or "", codex_p or "", str(trabajo_p), str(home_p), omniroute_url, str(raiz_p))
    ahora = time.monotonic()
    if not refrescar:
        with _cache_candado:
            if _cache_resultado is not None:
                hora, clave, datos = _cache_resultado
                if clave == clave_cache and ahora - hora < CACHE_TTL:
                    return datos

    resultados: dict[str, dict] = {}
    resultados["python"] = _diagnosticar_python()
    resultados["trabajo"] = _diagnosticar_trabajo(trabajo_p)
    resultados["menu"] = _diagnosticar_menu(home_p, raiz_p)

    hilos = [
        threading.Thread(target=lambda: resultados.__setitem__("claude", _diagnosticar_claude(claude_p))),
        threading.Thread(target=lambda: resultados.__setitem__("gemini", _diagnosticar_gemini(agy_p, home_p))),
        threading.Thread(target=lambda: resultados.__setitem__("codex", _diagnosticar_codex(codex_p))),
        threading.Thread(target=lambda: resultados.__setitem__("omniroute", _diagnosticar_omniroute(omniroute_url, home_p))),
    ]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    orden = ("python", "claude", "gemini", "codex", "omniroute", "trabajo", "menu")
    comprobaciones = [resultados[k] for k in orden]
    conteo = {"ok": 0, "aviso": 0, "error": 0, "opcional": 0}
    for c in comprobaciones:
        est = c["estado"]
        conteo[est] = conteo.get(est, 0) + 1

    todo_esencial_ok = all(c["estado"] == "ok" for c in comprobaciones if c["esencial"])
    ias_ok = sum(1 for k in ("claude", "gemini", "codex") if resultados[k]["estado"] == "ok")
    listo_para_chatear = (
        resultados["python"]["estado"] == "ok"
        and resultados["trabajo"]["estado"] == "ok"
        and ias_ok >= 1
    )

    datos = {
        "version_parley": _leer_version_parley(raiz_p),
        "todo_esencial_ok": todo_esencial_ok,
        "listo_para_chatear": listo_para_chatear,
        "resumen": conteo,
        "comprobado_en": int(time.time()),
        "comprobaciones": comprobaciones,
    }
    with _cache_candado:
        _cache_resultado = (time.monotonic(), clave_cache, datos)
    return datos
