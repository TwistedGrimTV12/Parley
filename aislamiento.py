"""Aislamiento de procesos de las CLIs de IA a nivel de sistema operativo (A-2).

En Linux usa bubblewrap (`bwrap`) para confinar cada turno de Claude, Gemini (`agy`) y Codex:
- El sistema de archivos arranca en solo lectura (`--ro-bind / /`) con espacio de PIDs propio
  (`--unshare-pid`) y muerte garantizada con el padre (`--die-with-parent`).
- Oculta los secretos y el estado de Parley (`acceso.key`, `deepseek.key`, logs y PID) y la
  carpeta de OmniRoute (`~/.omniroute`: `.env`, `storage.sqlite`, sal de tokens) mediante
  `--tmpfs`, incluso con `acceso_pc` o `sin_permisos`.
- Bloquea en solo lectura la carpeta del programa (`servidor.py`, `parley.py`, `config.json`),
  las configuraciones de permisos/MCP/hooks de las CLIs (`~/.claude/settings*.json`,
  `~/.claude.json`, `~/.gemini/antigravity-cli/settings.json`, `~/.gemini/config`,
  `~/.codex/config.toml`) y los puntos de persistencia del usuario: scripts de arranque del
  shell (`~/.bashrc`, `~/.profile`, `~/.zshrc`), `~/.config/autostart`, `~/.config/systemd`,
  `~/.config/fish` y `~/.local/share/systemd/user` (respetando `XDG_CONFIG_HOME` y
  `XDG_DATA_HOME`).
- Neutraliza servidores MCP, hooks y plugins heredados de `agy` (globales y de workspace) para
  evitar ejecución implícita fuera de Parley (M-5).
- Aísla credenciales entre CLIs (cada IA no puede leer los tokens de las demás) y oculta
  `~/.ssh`, `~/.gnupg`, `~/.aws` y `~/.kube` cuando `acceso_pc` está desactivado.
- Monta `~/.gemini/antigravity-cli` en `--tmpfs` efímero por turno para `agy` (PAR-001),
  conservando en solo lectura únicamente `settings.json` y archivos estáticos de identidad
  existentes, de modo que no escriba sesiones ni logs en disco ni compita entre chats.
- Limpia variables internas del entorno (`CHAT_IAS_SECRETO`) antes de lanzar cualquier CLI, en
  Linux y en Windows.

En Windows o en entornos sin user namespaces para `bwrap`, no inventa una barrera falsa:
`diagnostico()` informa con claridad que en Windows no hay sandbox del sistema.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

ENV_DESACTIVAR = "CHAT_IAS_SIN_AISLAMIENTO"
ENV_AUTOEDICION = "CHAT_IAS_PERMITIR_AUTOEDICION"
RUTA_MCP_CLAUDE_SANDBOX = "/tmp/.parley-mcp-claude.json"

# Variables internas del servidor/lanzador que nunca deben heredarse en procesos de IA.
VARS_INTERNAS_PROHIBIDAS = frozenset((
    "CHAT_IAS_SECRETO",
    "CHAT_IAS_CLAVE",
    "PARLEY_SECRETO",
))

# Directorios sensibles del usuario que se ocultan cuando acceso_pc=False.
_DIRS_SENSIBLES_HOME = (
    ".ssh",
    ".gnupg",
    ".aws",
    ".kube",
)

# Carpetas privadas de otras herramientas del usuario que siempre se ocultan (incluso con
# acceso_pc): OmniRoute guarda ahí `.env`, `storage.sqlite` y `cli-token-salt.json`. OmniRoute
# corre fuera del sandbox, así que ocultarla no le afecta.
_DIRS_SIEMPRE_OCULTAS_HOME = (
    ".omniroute",
)

# Archivos de arranque del shell en $HOME que siempre quedan en solo lectura.
_ARCHIVOS_PERSISTENCIA_HOME = (
    ".bashrc",
    ".bash_profile",
    ".profile",
    ".zshrc",
    ".zprofile",
)

# Persistencia bajo XDG_CONFIG_HOME (por defecto ~/.config): autostart, servicios/timers de
# systemd de usuario y configuración de fish (config.fish, functions/).
_PERSISTENCIA_XDG_CONFIG = (
    "autostart",
    "systemd",
    "fish",
    "environment.d",       # variables de entorno de la sesión de systemd (LD_PRELOAD, PATH...)
)

# Persistencia bajo XDG_DATA_HOME (por defecto ~/.local/share): unidades systemd de usuario.
_PERSISTENCIA_XDG_DATA = (
    "systemd/user",
)

# Archivos de configuración de permisos, MCP y hooks de las CLIs que ninguna IA puede editar.
_CONFIGS_CLI_PROTEGIDOS = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude.json",
    ".gemini/antigravity-cli/settings.json",
    ".gemini/config",
    ".codex/config.toml",
)

# Directorios de personalización de workspace que agy descubre automáticamente (M-5).
_DIRS_AGY_WORKSPACE = (".agents", ".agent", "_agents", "_agent")
_ARCHIVOS_AGY_NEUTRALIZAR = ("mcp_config.json", "hooks.json")

# Sin acceso_pc, $HOME se monta vacío (tmpfs) y solo vuelve, en solo lectura, lo que las CLIs necesitan
# para arrancar: binarios y runtimes instalados por el usuario y la config de git. El resto (Documentos,
# Descargas, proyectos ajenos a la tarea...) deja de existir dentro del sandbox.
_DIRS_RUNTIME_HOME = (
    ".local/bin",
    ".local/lib",
    ".local/share/claude",      # instalación nativa de Claude Code (~/.local/bin/claude apunta aquí)
    ".nvm",
    ".npm-global",
    ".volta",
    ".bun",
    ".deno",
    ".cargo/bin",
    ".local/share/pnpm",
    ".local/share/mise",
    ".asdf",
    ".pyenv",
)
_ARCHIVOS_RUNTIME_HOME = (".gitconfig", ".config/git")

# Lo que cada CLI lee de $HOME además de su directorio de estado (que va con escritura en _DIR_RUNTIME_CLI).
_DIRS_LECTURA_CLI = {
    "claude": (),
    "gemini": (".gemini/skills", ".gemini/config"),
    "codex": (".agents",),
}

_DIR_RUNTIME_CLI = {
    "claude": ".claude",
    "gemini": ".gemini/antigravity-cli",
    "codex": ".codex",
}

# CLIs sin flag de no persistencia (`agy`, PAR-001): su directorio de estado va en tmpfs por turno
# para no acumular sesiones/logs en disco ni competir por SQLite/locks del host.
_CLIS_ESTADO_EFIMERO = frozenset(("gemini",))

# Archivos estáticos de identidad/preferencias que se conservan en solo lectura dentro del tmpfs
# de cada CLI efímera (solo se montan si existen como archivo; `settings.json` va en
# `_CONFIGS_CLI_PROTEGIDOS`).
_ARCHIVOS_EFIMEROS_RO_CLI = {
    "gemini": (
        ".gemini/antigravity-cli/installation_id",
        ".gemini/antigravity-cli/cache/default_project_id.txt",
        ".gemini/antigravity-cli/cache/nux_state.json",
    ),
}

_cache_soporte: dict[str, tuple[bool, str]] = {}


def _es_windows(es_windows: bool | None = None) -> bool:
    if es_windows is not None:
        return bool(es_windows)
    return sys.platform == "win32" or os.name == "nt"


def _es_subruta(hija: Path, madre: Path) -> bool:
    try:
        hija.resolve().relative_to(madre.resolve())
        return True
    except ValueError:
        return False


def _cli_de_config(rel: str) -> str:
    """CLI dueña de una entrada de _CONFIGS_CLI_PROTEGIDOS (.claude*, .gemini/..., .codex/...)."""
    raiz = rel.split("/", 1)[0]
    if raiz.startswith(".claude"):
        return "claude"
    return raiz.lstrip(".")


def carpeta_estado_parley(home: Path | None = None, env: Mapping[str, str] | None = None) -> Path:
    """Carpeta donde el lanzador guarda acceso.key, servidor.pid y servidor.log en POSIX."""
    entorno = os.environ if env is None else env
    base_home = Path.home() if home is None else Path(home)
    xdg = (entorno.get("XDG_STATE_HOME") or "").strip()
    if xdg:
        return Path(xdg) / "chat-ias"
    return base_home / ".local" / "state" / "chat-ias"


def carpeta_config_parley(home: Path | None = None, env: Mapping[str, str] | None = None) -> Path:
    """Carpeta donde Parley guarda claves y configuración privada del usuario en POSIX."""
    entorno = os.environ if env is None else env
    base_home = Path.home() if home is None else Path(home)
    xdg = (entorno.get("XDG_CONFIG_HOME") or "").strip()
    if xdg:
        return Path(xdg) / "parley"
    return base_home / ".config" / "parley"


def _dir_xdg(entorno: Mapping[str, str], variable: str, por_defecto: Path) -> Path:
    """Valor de una variable XDG; si está vacía o solo tiene espacios usa `por_defecto`."""
    valor = (entorno.get(variable) or "").strip()
    return Path(valor) if valor else por_defecto


def rutas_persistencia_protegidas(home: Path | None = None, env: Mapping[str, str] | None = None) -> list[Path]:
    """Rutas de persistencia del usuario que ninguna IA puede modificar (solo lectura en bwrap).

    Incluye los scripts de arranque de `$HOME` y las carpetas de autostart, systemd y fish bajo
    `XDG_CONFIG_HOME`/`XDG_DATA_HOME`. Si esas variables apuntan fuera de `$HOME`, también se
    protegen las rutas por defecto (`~/.config`, `~/.local/share`) para no dejar ningún hueco.
    """
    entorno = os.environ if env is None else env
    base_home = Path.home() if home is None else Path(home)
    cfg_defecto = base_home / ".config"
    data_defecto = base_home / ".local" / "share"
    cfg_home = _dir_xdg(entorno, "XDG_CONFIG_HOME", cfg_defecto)
    data_home = _dir_xdg(entorno, "XDG_DATA_HOME", data_defecto)

    rutas: list[Path] = [base_home / rel for rel in _ARCHIVOS_PERSISTENCIA_HOME]
    for raiz in dict.fromkeys((cfg_home, cfg_defecto)):
        rutas += [raiz / rel for rel in _PERSISTENCIA_XDG_CONFIG]
    for raiz in dict.fromkeys((data_home, data_defecto)):
        rutas += [raiz / rel for rel in _PERSISTENCIA_XDG_DATA]
    return list(dict.fromkeys(rutas))


def rutas_ssh_protegidas(home: Path | None = None) -> list[Path]:
    """Rutas de `~/.ssh` que una IA con `acceso_pc` no puede modificar: `authorized_keys` daría acceso remoto.

    Si el archivo existe se protege él solo. Si no existe, bwrap no puede montar nada sobre una ruta
    inexistente (y crearla dejaría un archivo vacío en el disco real), así que se protege `~/.ssh` entera:
    nadie podrá crear `authorized_keys`. Con `acceso_pc=False` `~/.ssh` ya va oculta, no hace falta."""
    base_home = Path.home() if home is None else Path(home)
    ssh = base_home / ".ssh"
    if not ssh.is_dir():
        return []
    claves = [ssh / n for n in ("authorized_keys", "authorized_keys2") if os.path.lexists(ssh / n)]
    if os.path.lexists(ssh / "authorized_keys") and os.path.lexists(ssh / "authorized_keys2"):
        return claves
    # Falta alguno de los dos: la única forma de impedir que lo creen es proteger la carpeta.
    return [ssh]


def limpiar_entorno(entorno: Mapping[str, str]) -> dict[str, str]:
    """Devuelve una copia del entorno sin secretos internos del servidor ni del lanzador."""
    limpio = dict(entorno)
    for clave in VARS_INTERNAS_PROHIBIDAS:
        limpio.pop(clave, None)
    return limpio


def bwrap_disponible(*, es_windows: bool | None = None) -> str | None:
    if _es_windows(es_windows):
        return None
    return shutil.which("bwrap")


def _probar_bwrap(ruta_bwrap: str) -> tuple[bool, str]:
    if ruta_bwrap in _cache_soporte:
        return _cache_soporte[ruta_bwrap]
    try:
        res = subprocess.run(
            [
                ruta_bwrap,
                "--die-with-parent",
                "--unshare-pid",
                "--ro-bind", "/", "/",
                "--dev", "/dev",
                "--proc", "/proc",
                "--",
                "/bin/true",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
        if res.returncode == 0:
            resultado = (True, "Aislamiento activo con bubblewrap (bwrap).")
        else:
            detalle = (res.stderr or "").strip().splitlines() if isinstance(res.stderr, str) else []
            msg = detalle[0] if detalle else f"código {res.returncode}"
            resultado = (False, f"bwrap no pudo crear el sandbox ({msg}).")
    except (OSError, subprocess.SubprocessError) as exc:
        resultado = (False, f"No se pudo comprobar bwrap: {exc}")
        _cache_soporte[ruta_bwrap] = resultado
        return resultado
    if isinstance(res.returncode, int):
        _cache_soporte[ruta_bwrap] = resultado
    return resultado


def diagnostico(*, es_windows: bool | None = None, env: Mapping[str, str] | None = None) -> dict[str, object]:
    """Estado honesto del aislamiento del sistema operativo para /estado y diagnóstico."""
    datos = _diagnostico(es_windows=es_windows, env=env)
    datos["es_windows"] = _es_windows(es_windows)
    return datos


def _diagnostico(*, es_windows: bool | None = None, env: Mapping[str, str] | None = None) -> dict[str, object]:
    entorno = os.environ if env is None else env
    if _es_windows(es_windows):
        return {
            "disponible": False,
            "activo": False,
            "motor": "ninguno",
            "motivo": ("En Windows no hay sandbox del sistema: solo cuenta el sandbox propio de cada CLI. "
                       "Las reglas de denegación no frenan un shell, así que con acceso al PC la ejecución "
                       "de comandos está desactivada salvo que la actives."),
        }
    if entorno.get(ENV_DESACTIVAR) == "1":
        return {
            "disponible": False,
            "activo": False,
            "motor": "desactivado",
            "motivo": f"Desactivado explícitamente mediante {ENV_DESACTIVAR}=1.",
        }
    ruta = bwrap_disponible(es_windows=False)
    if not ruta:
        return {
            "disponible": False,
            "activo": False,
            "motor": "ninguno",
            "motivo": "No está instalado bubblewrap (bwrap).",
        }
    ok, motivo = _probar_bwrap(ruta)
    return {
        "disponible": ok,
        "activo": ok,
        "motor": "bwrap" if ok else "ninguno",
        "ruta": ruta,
        "motivo": motivo,
    }


def _agregar_ro_si_existe(args: list[str], ruta: Path) -> None:
    if not ruta.exists():
        return
    args += ["--ro-bind", str(ruta), str(ruta)]
    try:
        resuelta = ruta.resolve()
        if resuelta != ruta and resuelta.exists():
            args += ["--ro-bind", str(resuelta), str(resuelta)]
    except OSError:
        pass


def _agregar_tmpfs_si_dir(args: list[str], ruta: Path, *, evitar_si_contiene: Path | None = None) -> None:
    if not ruta.is_dir():
        return
    if evitar_si_contiene is not None and _es_subruta(evitar_si_contiene, ruta):
        return
    args += ["--tmpfs", str(ruta)]


def _agregar_ocultar_archivo(args: list[str], ruta: Path) -> None:
    if ruta.is_file():
        args += ["--ro-bind", "/dev/null", str(ruta)]


def _archivo_json_vacio(dir_estado: Path) -> Path | None:
    """Devuelve un archivo JSON vacío (`{}`) en el estado privado de Parley para neutralizar
    `mcp_config.json` / `hooks.json` de `agy` dentro de bwrap (con `/dev/null` agy da EACCES)."""
    try:
        dir_estado.mkdir(parents=True, exist_ok=True, mode=0o700)
        destino = dir_estado / "vacio.json"
        if destino.is_symlink():
            return None
        if not destino.is_file() or destino.read_text(encoding="utf-8") != "{}\n":
            flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(destino, flags, 0o600)
            try:
                if hasattr(os, "fchmod"):
                    os.fchmod(fd, 0o600)
            except OSError:
                os.close(fd)
                raise
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write("{}\n")
        return destino
    except OSError:
        return None


def _validar_archivo_mcp(mcp_config: Path | None) -> Path | None:
    """Devuelve la ruta absoluta de `mcp_config` solo si es un archivo regular (sin symlinks)."""
    if mcp_config is None:
        return None
    ruta = Path(os.path.abspath(mcp_config))
    try:
        st = os.lstat(ruta)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    return ruta


def _neutralizar_extensiones_gemini(
    args: list[str],
    *,
    base_home: Path,
    dir_trabajo: Path,
    dir_estado: Path,
    mcp_config: Path | None = None,
) -> None:
    """Impide que `agy` herede servidores MCP, hooks o plugins globales o del workspace (M-5)."""
    archivos_json: list[Path] = []
    dir_gem_cfg = base_home / ".gemini" / "config"
    for nombre in _ARCHIVOS_AGY_NEUTRALIZAR:
        ruta = dir_gem_cfg / nombre
        if not ruta.is_file():
            continue
        if nombre == "mcp_config.json" and mcp_config is not None:
            args += ["--ro-bind", str(mcp_config), str(ruta)]
        else:
            archivos_json.append(ruta)
    for sub in _DIRS_AGY_WORKSPACE:
        base_ws = dir_trabajo / sub
        for nombre in _ARCHIVOS_AGY_NEUTRALIZAR:
            ruta = base_ws / nombre
            if ruta.is_file():
                archivos_json.append(ruta)

    if archivos_json:
        vacio = _archivo_json_vacio(dir_estado)
        if vacio is not None:
            for ruta in archivos_json:
                args += ["--ro-bind", str(vacio), str(ruta)]

    # Ocultar plugins globales y esquemas MCP cacheados de agy.
    _agregar_tmpfs_si_dir(args, dir_gem_cfg / "plugins", evitar_si_contiene=dir_trabajo)
    _agregar_tmpfs_si_dir(
        args,
        base_home / ".gemini" / "antigravity-cli" / "mcp",
        evitar_si_contiene=dir_trabajo,
    )


# De PATH solo vuelven carpetas de binarios: una entrada como `~/proyectos` reabriría documentos.
_NOMBRES_DIR_BINARIOS = ("bin", "sbin")


def _rutas_runtime_home(
    base_home: Path, comando: list[str], entorno: Mapping[str, str], ia: str, lectura_extra: Iterable[Path] = (),
) -> list[Path]:
    """Rutas bajo $HOME que vuelven en solo lectura cuando $HOME se monta vacío.

    Nunca devuelve $HOME ni un ancestro suyo: una entrada `PATH=~` deshacería el tmpfs.
    `lectura_extra`: rutas concretas que el llamador necesita (p. ej. las carpetas de las skills de Claude
    que Parley anuncia a Gemini y Codex), sin abrir su carpeta madre."""
    try:
        home = base_home.resolve()
    except OSError:
        return []
    candidatas = [base_home / rel for rel in (*_DIRS_RUNTIME_HOME, *_ARCHIVOS_RUNTIME_HOME)]
    candidatas += [base_home / rel for rel in _DIRS_LECTURA_CLI.get(ia, ())]
    candidatas += [Path(r) for r in lectura_extra]
    for entrada in (entorno.get("PATH") or "").split(os.pathsep):
        if entrada.strip() and Path(entrada).name in _NOMBRES_DIR_BINARIOS:
            candidatas.append(Path(entrada))
    if comando:
        ejecutable = Path(comando[0])
        if ejecutable.is_absolute():
            # Destino real del binario (p. ej. ~/.local/share/claude/versions/X) y su carpeta.
            try:
                real = ejecutable.resolve()
                candidatas += [real.parent]
            except OSError:
                pass
    vistas: list[Path] = []
    for ruta in candidatas:
        try:
            resuelta = ruta.resolve()
        except OSError:
            continue
        if resuelta == home or not _es_subruta(resuelta, home):
            continue                 # fuera de $HOME ya se ve por --ro-bind /; $HOME mismo, nunca
        if ruta not in vistas:
            vistas.append(ruta)
    return vistas


def envolver_comando(
    comando: list[str],
    *,
    ia: str,
    trabajo: Path,
    carpeta_programa: Path,
    solo_lectura: bool = False,
    acceso_pc: bool = False,
    pc_solo_lectura: bool = True,
    permitir_autoedicion: bool | None = None,
    home: Path | None = None,
    estado_parley: Path | None = None,
    config_parley: Path | None = None,
    bwrap: str | None = None,
    es_windows: bool | None = None,
    env: Mapping[str, str] | None = None,
    comprobar_bwrap: bool = True,
    lectura_extra: Iterable[Path] = (),
    mcp_config: Path | None = None,
) -> list[str]:
    """Envuelve un comando de CLI dentro de bubblewrap en Linux.

    Parámetros clave:
    - `ia`: `"claude"`, `"gemini"` o `"codex"`. Determina qué directorio de estado CLI puede
      escribirse y qué credenciales ajenas se ocultan.
    - `solo_lectura`: si es True, `trabajo` (y `home`) permanecen en solo lectura a nivel kernel.
    - `acceso_pc`: permite ver `$HOME` completo sin ocultar `~/.ssh`, etc. Por defecto con
      `pc_solo_lectura=True` da solo lectura de `$HOME` (y escritura solo en `trabajo`), siguiendo
      la recomendación de A-2; con `pc_solo_lectura=False` permite editar `$HOME` manteniendo
      protegidos los secretos de Parley, el código del programa y las configs de las CLIs.
    - `lectura_extra`: rutas bajo `$HOME` que vuelven en solo lectura cuando `$HOME` va vacío.
    - `mcp_config`: archivo JSON regular (sin symlinks) con los servidores MCP permitidos; se
      ignora si `solo_lectura=True`, para `codex` o si la validación falla.
    - `permitir_autoedicion`: solo si es True (o `CHAT_IAS_PERMITIR_AUTOEDICION=1` en el entorno
      del lanzador) se deja editable `carpeta_programa`. Nunca se lee de `config.json`.
    """
    if not comando:
        return list(comando)
    entorno = os.environ if env is None else env
    if _es_windows(es_windows) or entorno.get(ENV_DESACTIVAR) == "1":
        return list(comando)

    ruta_bwrap = bwrap if bwrap is not None else bwrap_disponible(es_windows=False)
    if not ruta_bwrap:
        return list(comando)
    if comprobar_bwrap:
        ok, _ = _probar_bwrap(ruta_bwrap)
        if not ok:
            return list(comando)

    base_home = Path.home() if home is None else Path(home)
    dir_trabajo = Path(trabajo).resolve()
    dir_programa = Path(carpeta_programa).resolve()
    dir_estado = carpeta_estado_parley(base_home, entorno) if estado_parley is None else Path(estado_parley)
    dir_config = carpeta_config_parley(base_home, entorno) if config_parley is None else Path(config_parley)
    autoeditar = (
        entorno.get(ENV_AUTOEDICION) == "1"
        if permitir_autoedicion is None
        else bool(permitir_autoedicion)
    )
    ia_norm = (ia or "").strip().lower()

    args: list[str] = [
        ruta_bwrap,
        "--die-with-parent",
        "--unshare-pid",
        "--ro-bind", "/", "/",
        "--dev", "/dev",
        "--proc", "/proc",
        "--tmpfs", "/tmp",
    ]

    # 1. Escritura en $HOME solo si se concedió acceso_pc con escritura explícita y el turno edita.
    if acceso_pc and not pc_solo_lectura and not solo_lectura and base_home.is_dir():
        args += ["--bind", str(base_home), str(base_home)]

    # 2. Sin acceso_pc, $HOME vacío: solo vuelven runtimes de las CLIs y lo que se monta más abajo
    #    (trabajo, estado de la CLI activa, programa en solo lectura...). Con acceso_pc se ve entero.
    if not acceso_pc and base_home.is_dir() and not _es_subruta(base_home, dir_trabajo):
        args += ["--tmpfs", str(base_home)]
        for ruta in _rutas_runtime_home(base_home, comando, entorno, ia_norm, lectura_extra):
            _agregar_ro_si_existe(args, ruta)

    #    Además (defensa en profundidad, por si una ruta anterior incluía alguno), ocultar credenciales.
    if not acceso_pc:
        for rel in _DIRS_SENSIBLES_HOME:
            _agregar_tmpfs_si_dir(args, base_home / rel, evitar_si_contiene=dir_trabajo)

    # 3. Carpeta de trabajo: siempre accesible (incluso si vive bajo /tmp en pruebas);
    #    editable solo si el turno no es de solo lectura.
    if dir_trabajo.exists():
        flag_trabajo = "--ro-bind" if solo_lectura else "--bind"
        args += [flag_trabajo, str(dir_trabajo), str(dir_trabajo)]

    # 4. Directorio de estado de la CLI activa (para sesiones, logs, cachés).
    rel_cli = _DIR_RUNTIME_CLI.get(ia_norm)
    if rel_cli:
        dir_cli = base_home / rel_cli
        if dir_cli.is_dir():
            if ia_norm in _CLIS_ESTADO_EFIMERO:
                if not _es_subruta(dir_trabajo, dir_cli):
                    args += ["--tmpfs", str(dir_cli)]
                    for rel_ro in _ARCHIVOS_EFIMEROS_RO_CLI.get(ia_norm, ()):
                        ruta_ro = base_home / rel_ro
                        if ruta_ro.is_file():
                            _agregar_ro_si_existe(args, ruta_ro)
            else:
                args += ["--bind", str(dir_cli), str(dir_cli)]

    # 5. Capas protegidas AL FINAL (prevalecen sobre cualquier --bind anterior):
    #    a) Secretos y estado de Parley siempre ocultos (acceso.key, deepseek.key, pid, log).
    _agregar_tmpfs_si_dir(args, dir_estado, evitar_si_contiene=dir_trabajo)
    _agregar_tmpfs_si_dir(args, dir_config, evitar_si_contiene=dir_trabajo)
    for rel in _DIRS_SIEMPRE_OCULTAS_HOME:
        _agregar_tmpfs_si_dir(args, base_home / rel, evitar_si_contiene=dir_trabajo)

    #    b) Carpeta del programa protegida en solo lectura salvo modo explícito de autoedición.
    if dir_programa.exists():
        if autoeditar and not solo_lectura:
            args += ["--bind", str(dir_programa), str(dir_programa)]
        else:
            args += ["--ro-bind", str(dir_programa), str(dir_programa)]
        # Aunque se permita autoeditar código, config.json y uso.json nunca quedan editables para la IA.
        for nombre_interno in ("config.json", "uso.json"):
            _agregar_ro_si_existe(args, dir_programa / nombre_interno)

        # Si la carpeta de trabajo vive dentro del programa (subcarpeta estricta), el --ro-bind anterior la dejaría sin escritura.
        if not solo_lectura and dir_trabajo.is_dir() and dir_trabajo != dir_programa and _es_subruta(dir_trabajo, dir_programa):
            args += ["--bind", str(dir_trabajo), str(dir_trabajo)]

    #    c) Configuraciones de permisos de las CLIs en solo lectura. Sin acceso_pc, las de otras CLIs
    #       (p. ej. ~/.claude.json con proyectos y MCP) se quedan ocultas bajo el tmpfs de $HOME,
    #       salvo que ya sean visibles dentro de la carpeta de trabajo: ahí se protegen contra escritura.
    home_oculto = not acceso_pc and not _es_subruta(base_home, dir_trabajo)
    for rel in _CONFIGS_CLI_PROTEGIDOS:
        ruta = base_home / rel
        if home_oculto and _cli_de_config(rel) != ia_norm and not _es_subruta(ruta, dir_trabajo):
            continue
        _agregar_ro_si_existe(args, ruta)

    #    d) Aislamiento cruzado de credenciales entre CLIs y bloqueo de MCP/hooks de agy (M-5).
    mcp_valido = None if solo_lectura else _validar_archivo_mcp(mcp_config)
    if ia_norm == "claude" and mcp_valido is not None:
        args += ["--ro-bind", str(mcp_valido), RUTA_MCP_CLAUDE_SANDBOX]
    if ia_norm != "claude":
        _agregar_ocultar_archivo(args, base_home / ".claude" / ".credentials.json")
    if ia_norm != "codex":
        _agregar_ocultar_archivo(args, base_home / ".codex" / "auth.json")
    if ia_norm != "gemini":
        _agregar_tmpfs_si_dir(
            args,
            base_home / ".gemini" / "antigravity-cli",
            evitar_si_contiene=dir_trabajo,
        )
    else:
        estado_existia = dir_estado.is_dir()
        _neutralizar_extensiones_gemini(
            args,
            base_home=base_home,
            dir_trabajo=dir_trabajo,
            dir_estado=dir_estado,
            mcp_config=mcp_valido,
        )
        if not estado_existia and dir_estado.is_dir():
            _agregar_tmpfs_si_dir(args, dir_estado, evitar_si_contiene=dir_trabajo)

    #    e) Persistencia (shell, autostart, systemd de usuario, fish) siempre en solo lectura.
    for ruta in rutas_persistencia_protegidas(base_home, entorno):
        _agregar_ro_si_existe(args, ruta)
    if acceso_pc:       # sin acceso_pc, ~/.ssh ya está oculta (tmpfs)
        for ruta in rutas_ssh_protegidas(base_home):
            _agregar_ro_si_existe(args, ruta)

    if dir_trabajo.is_dir():
        args += ["--chdir", str(dir_trabajo)]

    args.append("--")
    args.extend(comando)
    return args
