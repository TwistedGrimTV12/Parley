"""Capa multiplataforma de procesos y resolución segura de CLIs (Linux + Windows 11).

Resuelve:
- A-4: parada segura de árboles de procesos en Windows (Job Object con KILL_ON_JOB_CLOSE
  + taskkill /T /F) y POSIX (grupo de procesos con SIGTERM → SIGKILL), sin AttributeError.
- A-5: resolución de binarios prefiriendo .exe nativos en Windows, desempaquetado seguro
  de shims .cmd de npm a [node.exe, script.js] (evitando cmd.exe / BatBadBut) y formato
  NDJSON por stdin para Antigravity (`agy --input-format stream-json --output-format stream-json`).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from pathlib import Path

CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)

_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFO = 9

# Shims típicos generados por npm en Windows: "%dp0%\node_modules\...\bin\cli.js" o "%~dp0\..."
_RE_SHIM_NPM = re.compile(
    r'["\']?%(?:~dp0|dp0%)\\([^"\'\r\n]+?\.(?:c?mjs|js))["\']?',
    re.IGNORECASE,
)


class ErrorComandoInseguro(ValueError):
    """Se lanza en Windows si se intenta ejecutar un .cmd/.bat sin resolución segura fuera de cmd.exe."""


def es_windows() -> bool:
    return sys.platform == "win32" or os.name == "nt"


def kwargs_subproceso(*, es_windows: bool | None = None, extra_flags: int = 0) -> dict:
    """Argumentos portables para subprocess.Popen que aíslan el árbol de procesos."""
    win = _resolver_win(es_windows)
    if win:
        return {"creationflags": CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW | extra_flags}
    return {"start_new_session": True}


def _resolver_win(valor: bool | None) -> bool:
    return es_windows() if valor is None else bool(valor)


# ---------- Windows Job Objects (A-4) ----------

def _kernel32():
    """Declara la ABI de Windows: los HANDLE tienen tamaño de puntero, no de int."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.windll.kernel32
    firmas = {
        "CreateJobObjectW": ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
        "SetInformationJobObject": ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
        "AssignProcessToJobObject": ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
        "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
        "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
        "GetExitCodeProcess": ([wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
    }
    for nombre, (argumentos, resultado) in firmas.items():
        funcion = getattr(kernel, nombre)
        funcion.argtypes = argumentos
        funcion.restype = resultado
    return kernel


def vincular_job_windows(proc, *, es_windows: bool | None = None) -> int | None:
    """Asocia un proceso Windows a un Job Object con KILL_ON_JOB_CLOSE.

    Si el servidor muere o se cierra el handle del job, Windows termina todo el árbol de hijos.
    Devuelve el handle del job (y lo guarda en proc._parley_job) o None si no aplica.
    """
    if not _resolver_win(es_windows) or not hasattr(proc, "_handle"):
        return None
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = _kernel32()
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = kernel32.SetInformationJobObject(
            job,
            _JOB_OBJECT_EXTENDED_LIMIT_INFO,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok or not kernel32.AssignProcessToJobObject(job, int(proc._handle)):
            kernel32.CloseHandle(job)
            return None
        proc._parley_job = job
        return job
    except Exception:
        return None


def _cerrar_job_windows(proc) -> None:
    job = getattr(proc, "_parley_job", None)
    if not job:
        return
    proc._parley_job = None
    if sys.platform != "win32":
        return
    try:
        _kernel32().CloseHandle(job)
    except Exception:
        pass


def _pid_seguro(pid) -> int | None:
    """Devuelve pid solo si es un int real > 1 (evita killpg(0/1) == kill(0/-1) y MagicMock)."""
    if type(pid) is not int or pid <= 1:
        return None
    return pid


def _taskkill_windows(pid: int) -> None:
    pid_ok = _pid_seguro(pid)
    if pid_ok is None:
        return
    try:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(pid_ok)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except Exception:
        pass


def matar_arbol(proc, *, espera: float = 2.0, bloqueante: bool = False, es_windows: bool | None = None) -> None:
    """Termina el proceso y todo su árbol de hijos en Windows y POSIX sin lanzar excepciones."""
    if proc is None:
        return
    win = _resolver_win(es_windows)
    if win:
        _cerrar_job_windows(proc)
        try:
            proc.terminate()
        except Exception:
            pass
        if bloqueante:
            try:
                proc.wait(timeout=espera)
            except Exception:
                pass
            if proc.poll() is None:
                _taskkill_windows(proc.pid)
                try:
                    proc.wait(timeout=1.5)
                except Exception:
                    pass
        else:
            def _forzar_win():
                try:
                    if proc.poll() is None:
                        _taskkill_windows(proc.pid)
                except Exception:
                    pass
            t = threading.Timer(espera, _forzar_win)
            t.daemon = True
            t.start()
        return

    # POSIX: enviar señal al grupo de procesos (start_new_session=True)
    def _enviar(sig):
        pid = _pid_seguro(getattr(proc, "pid", None))
        if pid is not None and hasattr(os, "killpg"):
            try:
                mi_pgrp = os.getpgrp() if hasattr(os, "getpgrp") else None
                if pid != mi_pgrp:
                    os.killpg(pid, sig)
                    return
            except (AttributeError, ProcessLookupError, PermissionError, OSError):
                pass
        try:
            if sig == getattr(signal, "SIGKILL", None):
                proc.kill()
            else:
                proc.terminate()
        except Exception:
            pass

    def _rematar_grupo(sig):
        """SIGKILL al grupo aunque el líder ya haya muerto: un hijo que ignore SIGTERM seguiría vivo y con stdout
        abierto, y el turno no terminaría. Mientras quede un miembro, el pgid no se puede reutilizar (POSIX)."""
        pid = _pid_seguro(getattr(proc, "pid", None))
        if pid is None or not hasattr(os, "killpg") or pid in (os.getpgrp(), os.getpid()):
            return
        try:
            os.killpg(pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            pass

    sigterm = getattr(signal, "SIGTERM", 15)
    sigkill = getattr(signal, "SIGKILL", sigterm)
    _enviar(sigterm)
    if bloqueante:
        try:
            proc.wait(timeout=espera)
        except Exception:
            pass
        if proc.poll() is None:
            _enviar(sigkill)
            try:
                proc.wait(timeout=1.5)
            except Exception:
                pass
        _rematar_grupo(sigkill)
    else:
        def _forzar_posix():
            try:
                if proc.poll() is None:
                    _enviar(sigkill)
                _rematar_grupo(sigkill)
            except Exception:
                pass
        t = threading.Timer(espera, _forzar_posix)
        t.daemon = True
        t.start()


# ---------- Resolución segura de ejecutables y comandos (A-5) ----------

def _carpetas_usuario(home: Path, win: bool, env: dict[str, str]) -> list[Path]:
    if not win:
        return [home / ".local" / "bin", home / ".npm-global" / "bin"]
    carpetas: list[Path] = [home / ".local" / "bin"]
    local_app = env.get("LOCALAPPDATA")
    if local_app:
        la = Path(local_app)
        carpetas.extend([
            la / "Microsoft" / "WinGet" / "Links",
            la / "Programs" / "claude",
            la / "Programs" / "antigravity",
            la / "agy" / "bin",
            la / "Programs" / "OpenAI" / "Codex" / "bin",
            la / "Programs" / "Parley" / "bin",
        ])
    appdata = env.get("APPDATA")
    if appdata:
        carpetas.append(Path(appdata) / "npm")
    pf = env.get("ProgramFiles")
    if pf:
        carpetas.extend([
            Path(pf) / "nodejs",
            Path(pf) / "Git" / "cmd",
        ])
    return carpetas


def buscar_ejecutable(
    nombre: str,
    *,
    home: Path | None = None,
    es_windows: bool | None = None,
    env: dict[str, str] | None = None,
) -> str | None:
    """Busca una CLI en PATH y rutas habituales del usuario. En Windows prioriza .exe sobre .cmd."""
    win = _resolver_win(es_windows)
    entorno = env if env is not None else os.environ
    base = home or Path.home()
    path_str = entorno.get("PATH") if env is not None else None

    if not win:
        encontrado = shutil.which(nombre, path=path_str)
        if encontrado:
            return encontrado
        for carpeta in _carpetas_usuario(base, False, dict(entorno)):
            candidato = carpeta / nombre
            if candidato.is_file() and os.access(candidato, os.X_OK):
                return str(candidato)
        return None

    # Windows: primero buscar nativos (.exe / .com) en PATH y carpetas de usuario antes de caer en .cmd
    carpetas_path = [Path(p) for p in (entorno.get("PATH") or "").split(os.pathsep) if p]
    todas = carpetas_path + _carpetas_usuario(base, True, dict(entorno))
    tiene_ext = bool(Path(nombre).suffix)
    extensiones = ("",) if tiene_ext else (".exe", ".com", ".cmd")

    for ext in extensiones:
        for carpeta in todas:
            candidato = carpeta / f"{nombre}{ext}"
            if candidato.is_file():
                return str(candidato)
    return None


def _extraer_script_npm(shim: Path) -> Path | None:
    """Lee un shim .cmd generado por npm y devuelve la ruta real del script .js si existe."""
    try:
        contenido = shim.read_text(encoding="utf-8", errors="replace")[:8192]
    except OSError:
        return None
    base = shim.parent.resolve()
    for m in _RE_SHIM_NPM.finditer(contenido):
        rel = m.group(1).replace("\\", os.sep)
        candidato = (base / rel).resolve()
        try:
            candidato.relative_to(base)
        except ValueError:
            continue
        if candidato.is_file():
            return candidato
    return None


def resolver_comando_seguro(
    comando: list[str] | tuple[str, ...],
    *,
    es_windows: bool | None = None,
    which=shutil.which,
) -> list[str]:
    """En Windows evita lanzar .cmd/.bat por cmd.exe (BatBadBut / límite de 8191 caracteres).

    Si comando[0] es .cmd/.bat:
    1. Si existe un .exe hermano, usa ese .exe directamente.
    2. Si es un shim npm con entrypoint .js local, ejecuta [node.exe, script.js, *args].
    3. En caso contrario lanza ErrorComandoInseguro.
    """
    cmd = list(comando)
    if not cmd or not _resolver_win(es_windows):
        return cmd

    exe = Path(cmd[0])
    if exe.suffix.lower() not in (".cmd", ".bat"):
        return cmd

    hermano_exe = exe.with_suffix(".exe")
    if hermano_exe.is_file():
        return [str(hermano_exe), *cmd[1:]]

    script_js = _extraer_script_npm(exe)
    if script_js is not None:
        node = (
            (str(exe.parent / "node.exe") if (exe.parent / "node.exe").is_file() else None)
            or which("node.exe")
            or which("node")
        )
        if node:
            return [node, str(script_js), *cmd[1:]]

    raise ErrorComandoInseguro(
        f"En Windows no se ejecuta '{exe.name}' directamente por cmd.exe por seguridad. "
        "Instala el binario nativo (.exe) o asegura Node.js en tu PATH."
    )


def preparar_stdin_agy(prompt: str) -> str:
    """Empaqueta el prompt en NDJSON para `agy --input-format stream-json --output-format stream-json`."""
    return json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"


_RE_ENV_WIN = re.compile(r"%([^%]+)%")


def _expandir_vars_windows(texto: str, env: dict[str, str] | None = None) -> str:
    fuente = env if env is not None else os.environ
    mapa = {k.lower(): v for k, v in fuente.items()}
    expandido = _RE_ENV_WIN.sub(lambda m: mapa.get(m.group(1).lower(), m.group(0)), texto)
    return os.path.expandvars(expandido) if sys.platform == "win32" else expandido


def _combinar_paths_windows(
    partes: list[str],
    actual: str = "",
    env: dict[str, str] | None = None,
) -> str:
    """Une entradas de PATH de Windows expandiendo %VAR% y deduplicando sin distinguir mayúsculas."""
    vistos: set[str] = set()
    salida: list[str] = []
    for bloque in [*partes, actual]:
        if not bloque:
            continue
        expandido = _expandir_vars_windows(bloque, env=env)
        for trozo in expandido.split(";"):
            limpio = trozo.strip().strip('"').strip()
            if not limpio:
                continue
            clave = limpio.lower()
            if clave not in vistos:
                vistos.add(clave)
                salida.append(limpio)
    return ";".join(salida)


def refrescar_path_windows(
    env: dict[str, str] | None = None,
    *,
    _leer_registro=None,
) -> str:
    """Refresca PATH leyendo HKLM y HKCU del Registro de Windows sin reiniciar el servidor."""
    objetivo = env if env is not None else os.environ
    if _leer_registro is None:
        if sys.platform != "win32":
            return objetivo.get("PATH", "")
        import winreg

        valores: list[str] = []
        claves = (
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            (winreg.HKEY_CURRENT_USER, r"Environment"),
        )
        for raiz, subclave in claves:
            try:
                with winreg.OpenKey(raiz, subclave) as k:
                    val, _ = winreg.QueryValueEx(k, "Path")
                    if isinstance(val, str) and val:
                        valores.append(val)
            except OSError:
                continue
    else:
        valores = [v for v in _leer_registro() if isinstance(v, str) and v]

    actual = objetivo.get("PATH", "")
    nuevo = _combinar_paths_windows(valores, actual, env=objetivo)
    if nuevo:
        objetivo["PATH"] = nuevo
    return nuevo
