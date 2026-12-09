#!/usr/bin/env python3
"""Lanzador multiplataforma de Parley (Linux y Windows 11).

Uso:
  python parley.py iniciar       Arranca el servidor en segundo plano (si no estaba) y abre el navegador
  python parley.py detener       Apaga el servidor y cualquier IA que estuviera respondiendo
  python parley.py estado        Indica si Parley está en marcha
  python parley.py diagnostico   Comprueba Python, CLIs, sesiones y accesos sin gastar tokens

Variables de entorno (compatibles con chat-ias.sh):
  CHAT_IAS_PUERTO, CHAT_IAS_ESTADO, CHAT_IAS_TRABAJO,
  CHAT_IAS_NAVEGADOR, CHAT_IAS_SIN_AVISOS, CHAT_IAS_CONVERSACIONES.
"""

from __future__ import annotations

import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import instalador_ias  # noqa: E402
import procesos  # noqa: E402

NAVEGADORES_APP = (
    "brave-origin",
    "brave",
    "brave-browser",
    "chromium",
    "google-chrome-stable",
    "google-chrome",
    "chrome",
    "vivaldi",
    "microsoft-edge-stable",
    "microsoft-edge",
    "msedge",
)

NAVEGADORES_LINUX = NAVEGADORES_APP + ("firefox", "xdg-open")

NAVEGADORES_WINDOWS_RUTAS = (
    Path("BraveSoftware/Brave-Browser/Application/brave.exe"),
    Path("Google/Chrome/Application/chrome.exe"),
    Path("Microsoft/Edge/Application/msedge.exe"),
    Path("Vivaldi/Application/vivaldi.exe"),
    Path("Mozilla Firefox/firefox.exe"),
)

ENLACE_VIDA = 120


def _puerto() -> int:
    try:
        p = int(os.environ.get("CHAT_IAS_PUERTO") or "8765")
        return p if 1 <= p <= 65535 else 8765
    except ValueError:
        return 8765


def _carpeta_estado() -> Path:
    custom = os.environ.get("CHAT_IAS_ESTADO")
    if custom:
        return Path(custom).expanduser()
    if procesos.es_windows():
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "Parley" / "estado"
    xdg = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
    return base / "chat-ias"


def _carpeta_trabajo() -> Path:
    custom = os.environ.get("CHAT_IAS_TRABAJO")
    if custom:
        return Path(custom).expanduser()
    return Path.home() / "proyectos" / "chat-ias-trabajo"


def _asegurar_carpeta_privada(carpeta: Path) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    if not procesos.es_windows():
        try:
            os.chmod(carpeta, 0o700)
        except OSError:
            pass


def _escribir_privado(ruta: Path, texto: str) -> None:
    if procesos.es_windows():
        ruta.write_text(texto, encoding="utf-8")
        return
    fd = os.open(str(ruta), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        os.fchmod(f.fileno(), 0o600)   # el archivo pudo existir antes con otro modo
        f.write(texto)


def _sin_consola_windows() -> bool:
    if not procesos.es_windows():
        return False
    if sys.stdout is None or Path(sys.executable).stem.lower() == "pythonw":
        return True
    if sys.platform == "win32":
        try:
            import ctypes

            return ctypes.windll.kernel32.GetConsoleWindow() == 0
        except Exception:
            return False
    return False


def _mostrar_aviso_windows(mensaje: str, *, error: bool = False) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, mensaje, "Parley", 0x10 if error else 0x40)
    except Exception:
        pass


def _avisar(mensaje: str, *, error: bool = False) -> None:
    print(mensaje)
    if os.environ.get("CHAT_IAS_SIN_AVISOS"):
        return
    if procesos.es_windows():
        if _sin_consola_windows():
            _mostrar_aviso_windows(mensaje, error=error)
        return
    notify = shutil.which("notify-send")
    if notify:
        xdg_data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        icono = Path(xdg_data) / "icons" / "hicolor" / "scalable" / "apps" / "chat-ias.svg"
        try:
            subprocess.run(
                [notify, "-a", "Parley", "-i", str(icono), "Parley", mensaje],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
        except Exception:
            pass


def _leer_pid(pidf: Path) -> int | None:
    try:
        raw = pidf.read_text(encoding="utf-8").strip()
        pid = int(raw)
        return pid if pid > 1 else None
    except (OSError, ValueError):
        return None


def _pid_windows_vivo(pid: int) -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = procesos._kernel32()
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return code.value == STILL_ACTIVE
            return False
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return False


def pid_vivo(pidf: Path, url: str) -> int | None:
    """Devuelve el PID si sigue vivo y corresponde a nuestro servidor, o None."""
    pid = _leer_pid(pidf)
    if not pid:
        return None
    if procesos.es_windows():
        if _pid_windows_vivo(pid) and _responde(url):
            return pid
        return None
    cmdline = Path(f"/proc/{pid}/cmdline")
    if cmdline.is_file():
        try:
            datos = cmdline.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace")
            return pid if str(RAIZ / "servidor.py") in datos else None
        except OSError:
            return None
    # Fallback POSIX sin /proc (p. ej. macOS)
    try:
        os.kill(pid, 0)
        return pid if _responde(url) else None
    except OSError:
        return None


def _secreto_acceso(estado: Path) -> str:
    """Secreto del enlace de acceso: se crea una vez, en una carpeta y un archivo privados, y se reutiliza
    mientras exista, para que abrir Parley con el servidor ya en marcha siga funcionando."""
    archivo = estado / "acceso.key"
    try:
        actual = archivo.read_text(encoding="utf-8").strip()
        if len(actual) >= 32:
            return actual
    except OSError:
        pass
    nuevo = secrets.token_urlsafe(32)
    _escribir_privado(archivo, nuevo + "\n")
    return nuevo


def _enlace(url: str, estado: Path) -> str:
    """Enlace de un solo uso: el secreto persistente no sale de acceso.key (ni va a la URL ni a argv).
    El servidor lo canjea por la cookie y borra el archivo; si nadie lo usa caduca a los 120 s."""
    nonce = secrets.token_urlsafe(24)
    archivo = estado / f"enlace-{nonce}"
    fd = os.open(str(archivo), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"{int(time.time()) + ENLACE_VIDA}\n")
        f.flush()
        os.fsync(f.fileno())
    return f"{url}?t={nonce}"


def _responde(url: str) -> bool:
    """El servidor contesta en /salud, que no pide el enlace secreto ni entrega nada."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/salud", timeout=0.6) as resp:
            return resp.status == 200
    except OSError:
        return False


def _puerto_ocupado(puerto: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", puerto)) == 0


def _buscar_navegador() -> str | None:
    custom = os.environ.get("CHAT_IAS_NAVEGADOR")
    if custom:
        return custom
    if procesos.es_windows():
        raices = [
            Path(p)
            for p in (
                os.environ.get("ProgramFiles(x86)"),
                os.environ.get("ProgramFiles"),
                os.environ.get("LOCALAPPDATA"),
            )
            if p
        ]
        for rel in NAVEGADORES_WINDOWS_RUTAS:
            for base in raices:
                candidato = base / rel
                if candidato.is_file():
                    return str(candidato)
        return None
    for nombre in NAVEGADORES_LINUX:
        ruta = shutil.which(nombre)
        if ruta:
            return ruta
    return None


def _soporta_modo_app(ruta_nav: str) -> bool:
    base = Path(ruta_nav).stem.lower()
    return any(base.startswith(p) for p in NAVEGADORES_APP)


TAMANO_VENTANA = "1280,860"


def _argumentos_navegador(nav: str, url: str) -> list[str]:
    """Argumentos para abrir Parley como ventana propia.

    En Windows, con un navegador Chromium, usa un perfil dedicado (así la ventana
    no se mezcla con tus pestañas ni con el icono del navegador y recuerda su
    tamaño y posición) y fija un tamaño inicial solo la primera vez.
    """
    if not _soporta_modo_app(nav):
        return [nav, url]
    args = [nav, f"--app={url}"]
    if procesos.es_windows():
        perfil = _carpeta_estado() / "navegador"
        primera_vez = not (perfil / "Default").exists()
        try:
            perfil.mkdir(parents=True, exist_ok=True)
        except OSError:
            return args
        args += [
            f"--user-data-dir={perfil}",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        if primera_vez:
            args.append(f"--window-size={TAMANO_VENTANA}")
    return args


def abrir_navegador(url: str) -> None:
    nav = _buscar_navegador()
    if not nav:
        if procesos.es_windows():
            webbrowser.open(url)
            return
        _avisar(f"Abre {url} en tu navegador.")
        return
    args = _argumentos_navegador(nav, url)
    kw = procesos.kwargs_subproceso()
    try:
        subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **kw,
        )
    except OSError:
        webbrowser.open(url)


def _python_sin_consola() -> str:
    if procesos.es_windows():
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if pythonw.is_file():
            return str(pythonw)
    return sys.executable


def _entorno_servidor(puerto: int) -> dict[str, str]:
    env = dict(os.environ)
    env["CHAT_IAS_PUERTO"] = str(puerto)
    if not procesos.es_windows():
        local_bin = str(Path.home() / ".local" / "bin")
        actual = env.get("PATH", "")
        if local_bin not in actual.split(os.pathsep):
            env["PATH"] = f"{local_bin}{os.pathsep}{actual}" if actual else local_bin
    return env


def iniciar() -> int:
    puerto = _puerto()
    url = f"http://127.0.0.1:{puerto}/"
    estado = _carpeta_estado()
    _asegurar_carpeta_privada(estado)
    _asegurar_carpeta_privada(_carpeta_trabajo())
    pidf = estado / "servidor.pid"
    logf = estado / "servidor.log"
    _secreto_acceso(estado)      # lo crea si falta; el servidor lo lee de acceso.key

    if pid_vivo(pidf, url):
        abrir_navegador(_enlace(url, estado))
        return 0

    try:
        pidf.unlink(missing_ok=True)
    except OSError:
        pass

    if _puerto_ocupado(puerto):
        _avisar(f"El puerto {puerto} está ocupado por otro programa. No arranqué Parley.", error=True)
        return 1

    extra_flags = procesos.DETACHED_PROCESS if procesos.es_windows() else 0
    kw = procesos.kwargs_subproceso(extra_flags=extra_flags)
    if not procesos.es_windows() and not logf.exists():
        _escribir_privado(logf, "")
    if not procesos.es_windows():
        try:
            os.chmod(logf, 0o600)
        except OSError:
            pass

    with open(logf, "a", encoding="utf-8", errors="replace") as log_handle:
        try:
            proc = subprocess.Popen(
                [_python_sin_consola(), str(RAIZ / "servidor.py")],
                cwd=str(RAIZ),
                env=_entorno_servidor(puerto),
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=log_handle,
                **kw,
            )
        except OSError as e:
            _avisar(f"No pude iniciar el servidor: {e}", error=True)
            return 1

    _escribir_privado(pidf, f"{proc.pid}\n")

    arrancado = False
    for _ in range(100):
        if _responde(url):
            arrancado = True
            break
        if proc.poll() is not None:
            break
        time.sleep(0.1)

    if not arrancado:
        _avisar(f"Parley no arrancó. Detalles en {logf}", error=True)
        try:
            pidf.unlink(missing_ok=True)
        except OSError:
            pass
        return 1

    abrir_navegador(_enlace(url, estado))
    return 0


def detener() -> int:
    puerto = _puerto()
    url = f"http://127.0.0.1:{puerto}/"
    estado = _carpeta_estado()
    pidf = estado / "servidor.pid"

    pid = pid_vivo(pidf, url)
    if not pid:
        try:
            pidf.unlink(missing_ok=True)
        except OSError:
            pass
        _avisar("Parley no estaba en marcha.")
        return 0

    if procesos.es_windows():
        procesos._taskkill_windows(pid)
    else:
        mi_pgrp = os.getpgrp() if hasattr(os, "getpgrp") else None
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                if pid > 1 and pid != mi_pgrp:
                    os.killpg(pid, sig)
                elif pid > 1:
                    os.kill(pid, sig)
            except OSError:
                try:
                    if pid > 1:
                        os.kill(pid, sig)
                except OSError:
                    break
            for _ in range(30):
                try:
                    os.kill(pid, 0)
                except OSError:
                    break
                time.sleep(0.1)
            else:
                continue
            break

    try:
        pidf.unlink(missing_ok=True)
    except OSError:
        pass
    _avisar("Parley apagado.")
    return 0


def estado_cmd() -> int:
    puerto = _puerto()
    url = f"http://127.0.0.1:{puerto}/"
    pidf = _carpeta_estado() / "servidor.pid"
    pid = pid_vivo(pidf, url)
    if pid:
        print(f"En marcha: {url} (pid {pid})")
    else:
        print("Apagado.")
    return 0


def diagnostico_cmd() -> int:
    datos = instalador_ias.diagnosticar(refrescar=True, raiz=RAIZ)
    iconos = {"ok": "[OK]", "aviso": "[AVISO]", "error": "[FALTA]", "opcional": "[OPCIONAL]"}
    ver = datos.get("version_parley") or ""
    print(f"Parley {ver} — Diagnóstico del entorno ({'Windows' if procesos.es_windows() else sys.platform})")
    print("-" * 64)
    for c in datos["comprobaciones"]:
        marca = iconos.get(c["estado"], "[?]")
        print(f"{marca:10} {c['titulo']}: {c['resumen']}")
        if c["estado"] in ("error", "aviso") and c.get("pasos_guia"):
            paso = c["pasos_guia"][0]
            print(f"           -> {paso['titulo']}: {paso['comando']}")
    print("-" * 64)
    if datos["todo_esencial_ok"]:
        print("Todo lo esencial está listo. Ejecuta: python parley.py iniciar")
    elif datos["listo_para_chatear"]:
        print("Puedes chatear con al menos una IA; revisa los avisos arriba.")
    else:
        print("Faltan pasos esenciales antes de iniciar Parley. Revisa docs/INSTALACION.md.")
    return 0


def main(argv: list[str] | None = None) -> int:
    if procesos.es_windows():
        # pythonw no tiene streams; los pipes necesitan UTF-8 explícito.
        for stream in (sys.stdout, sys.stderr):
            if stream is not None and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    orden = args[0] if args else ""
    if orden == "iniciar":
        return iniciar()
    if orden == "detener":
        return detener()
    if orden == "estado":
        return estado_cmd()
    if orden == "diagnostico":
        return diagnostico_cmd()
    print("Uso: python parley.py iniciar|detener|estado|diagnostico", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
