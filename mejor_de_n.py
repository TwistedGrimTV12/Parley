"""Mejor de N: varias IAs resuelven la misma tarea, cada una en su propio espacio aislado,
y el usuario compara lo que cambió cada una y elige cuál aplicar a la carpeta del proyecto.

Idea inspirada en DevAgents (Apache-2.0, ver NOTICE); código escrito desde cero.

Espacios:
- Si el proyecto está dentro de un repo Git: un worktree desacoplado por IA. Parte de `git stash create`
  para incluir los cambios sin commit de archivos ya seguidos (los archivos nuevos sin seguir no entran).
- Si no: copia temporal, solo si el proyecto pesa menos de LIMITE_COPIA.

Qué cambió cada IA se calcula contra un manifiesto de hashes tomado al crear el espacio, igual para Git
y para copias. Al aplicar se comprueba que el usuario no haya tocado esos archivos en el proyecto entretanto.
"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import uuid
from pathlib import Path

LIMITE_COPIA = 200 * 1024 * 1024
IGNORAR = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache"}
MAX_ARCHIVOS = 20000
PREFIJO = "parley-mejor-de-n-"
MARCA = ".parley-mejor-de-n.json"      # en la carpeta base: pid del Parley que la creó y repo de los worktrees
EDAD_SIN_MARCA = 3600                  # carpetas de versiones sin marca: se borran si tienen más de 1 h


class ErrorEspacio(Exception):
    pass


class ErrorConflicto(ErrorEspacio):
    def __init__(self, choques):
        super().__init__("Cambiaste estos archivos mientras trabajaban las IAs: " + ", ".join(choques[:10]))
        self.choques = choques


# Git corre fuera del sandbox y una IA pudo escribir .git/config o .git/hooks en un turno normal:
# sin hooks ni fsmonitor, y si la config local del repo define algo que ejecuta código, se usa copia.
_GIT_SEGURO = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "protocol.ext.allow=never"]
_CLAVES_PELIGROSAS = ("filter.", "include", "core.fsmonitor", "core.hookspath", "core.sshcommand", "core.askpass",
                      "credential.", "diff.external", "core.gitproxy", "uploadpack.", "core.editor", "core.pager",
                      "sequence.editor", "gpg.", "pager.", "alias.", "protocol.", "core.worktree", "submodule.",
                      "url.", "http.proxy", "https.proxy", "core.alternaterefscommand",
                      "extensions.worktreeconfig")
# claves de subsección (remote.<x>.receivepack, diff.<x>.textconv…) que lanzan un programa
_SUFIJOS_PELIGROSOS = (".receivepack", ".uploadpack", ".proxy", ".textconv", ".command", ".driver", ".vcs",
                       ".helper", ".sshcommand")


def _git(args, cwd, timeout=60):
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(["git", *_GIT_SEGURO, *args], cwd=str(cwd), capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL, env=entorno)


def _repo_seguro(repo: Path) -> bool:
    r = _git(["config", "--local", "--name-only", "--list"], repo)
    if r.returncode != 0:
        return False
    claves = [x.strip().lower() for x in r.stdout.splitlines()]
    return not any(_clave_peligrosa(c) for c in claves)


def _clave_peligrosa(clave: str) -> bool:
    return clave.startswith(_CLAVES_PELIGROSAS) or (clave.count(".") >= 2 and clave.endswith(_SUFIJOS_PELIGROSOS))


def _raiz_git(carpeta: Path):
    if not shutil.which("git"):
        return None
    r = _git(["rev-parse", "--show-toplevel"], carpeta)
    return Path(r.stdout.strip()).resolve() if r.returncode == 0 and r.stdout.strip() else None


def _hash(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _recorrer(raiz: Path):
    """Archivos regulares bajo raiz (rutas relativas con /), sin carpetas ignoradas ni enlaces simbólicos."""
    n = 0
    for actual, dirs, archivos in os.walk(raiz, followlinks=False):
        dirs[:] = [d for d in dirs if d not in IGNORAR and not os.path.islink(os.path.join(actual, d))]
        for nombre in archivos:
            if nombre in IGNORAR:
                continue
            p = Path(actual) / nombre
            if p.is_symlink() or not p.is_file():
                continue
            n += 1
            if n > MAX_ARCHIVOS:
                raise ErrorEspacio(f"El proyecto tiene más de {MAX_ARCHIVOS} archivos.")
            yield p.relative_to(raiz).as_posix()


def manifiesto(raiz: Path) -> dict:
    return {rel: _hash(raiz / rel) for rel in _recorrer(raiz)}


def _peso(raiz: Path) -> int:
    total = 0
    for rel in _recorrer(raiz):
        total += (raiz / rel).stat().st_size
        if total > LIMITE_COPIA:
            break
    return total


class Espacio:
    def __init__(self, ia, ruta, tipo, raiz_borrar, repo=None, base=None):
        self.ia, self.ruta, self.tipo = ia, Path(ruta), tipo
        self.raiz_borrar, self.repo = Path(raiz_borrar), repo
        self.base = base or {}

    def a_dict(self):
        return {"ia": self.ia, "ruta": str(self.ruta), "tipo": self.tipo}


def _solo_regulares(carpeta, nombres):
    """Para copytree: fuera FIFOs, sockets y dispositivos (abrirlos colgaría la copia) y lo de IGNORAR."""
    fuera = set()
    for n in nombres:
        if n in IGNORAR:
            fuera.add(n)
            continue
        try:
            st = os.lstat(os.path.join(carpeta, n))
        except OSError:
            fuera.add(n)
            continue
        if not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode)):
            fuera.add(n)
    return fuera


def preparar(proyecto, ias, carpeta_base=None, raiz_permitida=None):
    """Crea un espacio por IA. Si falla uno, deshace los ya creados. Solo se usa Git si la raíz del repo está
    dentro de `raiz_permitida` (no un repo del $HOME entero) y su config local no ejecuta código."""
    proyecto = Path(proyecto).resolve()
    if not proyecto.is_dir():
        raise ErrorEspacio("La carpeta del proyecto no existe.")
    if len(set(ias)) != len(ias) or not 2 <= len(ias) <= 4:
        raise ErrorEspacio("Mejor de N necesita entre 2 y 4 IAs distintas.")
    base_dir = Path(carpeta_base or tempfile.gettempdir()) / f"{PREFIJO}{uuid.uuid4().hex[:8]}"
    base_dir.mkdir(parents=True, mode=0o700)
    repo = _raiz_git(proyecto)
    if repo is not None and raiz_permitida is not None:
        raiz = Path(raiz_permitida).resolve()
        if repo != raiz and raiz not in repo.parents:
            repo = None
    if repo is not None and not _repo_seguro(repo):
        repo = None
    _escribir_marca(base_dir, repo)
    creados = []
    try:
        if repo is None and _peso(proyecto) > LIMITE_COPIA:
            raise ErrorEspacio("El proyecto no es un repo Git y pesa más de 200 MB: no se puede copiar.")
        punto = None
        if repo is not None:
            punto = _git(["stash", "create"], repo).stdout.strip() or "HEAD"
        for ia in ias:
            destino = base_dir / ia
            if repo is not None:
                r = _git(["worktree", "add", "--detach", str(destino), punto], repo, timeout=300)
                if r.returncode != 0:
                    raise ErrorEspacio("git worktree falló: " + (r.stderr.strip()[:300] or "sin detalle"))
                ruta = destino / proyecto.relative_to(repo)
                esp = Espacio(ia, ruta, "worktree", destino, repo=repo)
            else:
                shutil.copytree(proyecto, destino, symlinks=True, ignore=_solo_regulares)
                esp = Espacio(ia, destino, "copia", destino)
            creados.append(esp)
            esp.base = manifiesto(esp.ruta)
        return creados
    except Exception:
        for e in creados:
            limpiar(e)
        _borrar(base_dir)
        raise


def diferencias(esp: Espacio):
    """Lista [{ruta, estado}] con estado nuevo / modificado / borrado respecto al inicio del espacio."""
    ahora = manifiesto(esp.ruta)
    cambios = []
    for rel in sorted(set(ahora) | set(esp.base)):
        a, b = esp.base.get(rel), ahora.get(rel)
        if a == b:
            continue
        cambios.append({"ruta": rel, "estado": "nuevo" if a is None else "borrado" if b is None else "modificado"})
    return cambios


def _ruta_dentro(raiz: Path, rel: str) -> Path:
    p = (raiz / rel).resolve()
    if p != raiz and raiz not in p.parents:
        raise ErrorEspacio(f"Ruta fuera del proyecto: {rel}")
    return p


def _partes(rel: str):
    partes = rel.split("/")
    if not rel or rel.startswith("/") or any(x in ("", ".", "..") or x in IGNORAR for x in partes):
        raise ErrorEspacio(f"Ruta no válida: {rel}")
    return partes


_DIR_FD = os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW")


def _abrir_carpeta(raiz: Path, partes, crear=False):
    """Descriptor de la carpeta que contiene el archivo, bajando componente a componente sin seguir enlaces
    (así ni un enlace previo ni uno creado a mitad de camino desvían la escritura fuera del proyecto).
    Devuelve None si la carpeta no existe y no se pide crearla."""
    fd = os.open(str(raiz), os.O_RDONLY | os.O_DIRECTORY)
    try:
        for nombre in partes[:-1]:
            try:
                nuevo = os.open(nombre, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except FileNotFoundError:
                if not crear:
                    os.close(fd)
                    return None
                os.mkdir(nombre, 0o755, dir_fd=fd)
                nuevo = os.open(nombre, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError as e:     # ELOOP / ENOTDIR: un enlace o un archivo donde va una carpeta
                raise ErrorEspacio(f"Ruta con enlace o archivo en medio: {'/'.join(partes)}") from e
            os.close(fd)
            fd = nuevo
        return fd
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _leer_seguro(raiz: Path, rel: str, limite=None):
    """Contenido y modo de raiz/rel si es un archivo regular alcanzable sin enlaces; None si no existe o no lo es."""
    partes = _partes(rel)
    if not _DIR_FD:
        p = raiz / rel
        if any((raiz / "/".join(partes[:i + 1])).is_symlink() for i in range(len(partes))) or not p.is_file():
            return None
        with p.open("rb") as f:
            return _contenido_regular(f, limite)
    dfd = _abrir_carpeta(raiz, partes)
    if dfd is None:
        return None
    try:
        try:
            fd = os.open(partes[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        except OSError:
            return None
        with os.fdopen(fd, "rb") as f:
            return _contenido_regular(f, limite)
    finally:
        os.close(dfd)


def _contenido_regular(f, limite):
    st = os.fstat(f.fileno())
    if not stat.S_ISREG(st.st_mode) or (limite is not None and st.st_size > limite):
        return None
    datos = f.read() if limite is None else f.read(limite + 1)
    if limite is not None and len(datos) > limite:
        return None
    return datos, st.st_mode


def _hash_seguro(raiz: Path, rel: str):
    leido = _leer_seguro(raiz, rel)
    return hashlib.sha256(leido[0]).hexdigest() if leido else None


def _escribir_seguro(raiz: Path, rel: str, datos: bytes, ejecutable: bool):
    partes = _partes(rel)
    modo = 0o755 if ejecutable else 0o644      # sin setuid/setgid ni permisos raros de la IA
    if not _DIR_FD:
        p = _ruta_dentro(raiz, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.is_symlink():
            p.unlink()
        p.write_bytes(datos)
        os.chmod(p, modo)
        return
    dfd = _abrir_carpeta(raiz, partes, crear=True)
    try:
        try:
            st = os.lstat(partes[-1], dir_fd=dfd)
            if stat.S_ISLNK(st.st_mode):
                os.unlink(partes[-1], dir_fd=dfd)
        except FileNotFoundError:
            pass
        fd = os.open(partes[-1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, modo, dir_fd=dfd)
        with os.fdopen(fd, "wb") as f:
            f.write(datos)
            os.fchmod(f.fileno(), modo)
    finally:
        os.close(dfd)


def _borrar_seguro(raiz: Path, rel: str):
    partes = _partes(rel)
    if not _DIR_FD:
        p = _ruta_dentro(raiz, rel)
        if p.is_file():
            p.unlink()
        return
    dfd = _abrir_carpeta(raiz, partes)
    if dfd is None:
        return
    try:
        st = os.lstat(partes[-1], dir_fd=dfd)
        if stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
            os.unlink(partes[-1], dir_fd=dfd)
    except FileNotFoundError:
        pass
    finally:
        os.close(dfd)


def conflictos(esp: Espacio, proyecto):
    """Archivos que la IA cambió y que el usuario también cambió en el proyecto desde que se creó el espacio."""
    proyecto = Path(proyecto).resolve()
    return [c["ruta"] for c in diferencias(esp) if _hash_seguro(proyecto, c["ruta"]) != esp.base.get(c["ruta"])]


def aplicar(esp: Espacio, proyecto, forzar=False):
    """Copia al proyecto lo que cambió la IA ganadora. Devuelve la lista de cambios aplicados.
    Lanza ErrorConflicto si el usuario tocó esos archivos y no se fuerza."""
    proyecto = Path(proyecto).resolve()
    choques = conflictos(esp, proyecto)
    if choques and not forzar:
        raise ErrorConflicto(choques)
    cambios = diferencias(esp)
    for c in cambios:
        _partes(c["ruta"])           # todas válidas antes de escribir nada
    for c in cambios:
        if c["estado"] == "borrado":
            _borrar_seguro(proyecto, c["ruta"])
            continue
        leido = _leer_seguro(esp.ruta, c["ruta"])
        if leido is None:
            continue
        _escribir_seguro(proyecto, c["ruta"], leido[0], bool(leido[1] & 0o111))
    return cambios


def _borrar(ruta: Path):
    """rmtree que no se rinde ante carpetas sin permisos que dejara la IA (nunca sigue enlaces)."""
    if ruta.is_symlink():
        ruta.unlink()
        return
    if not ruta.is_dir():
        return
    try:
        shutil.rmtree(ruta)
        return
    except OSError:
        pass
    for actual, dirs, _ in os.walk(ruta, followlinks=False):
        for d in dirs:
            c = os.path.join(actual, d)
            if not os.path.islink(c):
                try:
                    os.chmod(c, 0o700)
                except OSError:
                    pass
    try:      # os.walk no entra donde no hay permiso: los que quedan se abren tras el primer pase
        os.chmod(ruta, 0o700)
    except OSError:
        pass
    for actual, dirs, _ in os.walk(ruta, followlinks=False):
        for d in dirs:
            c = os.path.join(actual, d)
            if not os.path.islink(c):
                try:
                    os.chmod(c, 0o700)
                except OSError:
                    pass
    shutil.rmtree(ruta, ignore_errors=True)


def limpiar(esp: Espacio):
    if esp.tipo == "worktree" and esp.repo is not None:
        _git(["worktree", "remove", "--force", str(esp.raiz_borrar)], esp.repo)
    _borrar(esp.raiz_borrar)
    if esp.tipo == "worktree" and esp.repo is not None:
        _git(["worktree", "prune"], esp.repo)
    padre = esp.raiz_borrar.parent
    if padre.name.startswith(PREFIJO):
        try:
            restos = [p.name for p in padre.iterdir()]
            if restos == [MARCA]:
                (padre / MARCA).unlink()
            padre.rmdir()
        except OSError:
            pass


def _escribir_marca(base_dir: Path, repo):
    datos = json.dumps({"pid": os.getpid(), "repo": str(repo) if repo else None})
    fd = os.open(str(base_dir / MARCA), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(datos)


def _leer_marca(base_dir: Path):
    try:
        fd = os.open(str(base_dir / MARCA), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    try:
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            datos = json.loads(f.read(4096))
        return datos if isinstance(datos, dict) else None
    except (OSError, ValueError):
        return None


def _proceso_vivo(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":       # os.kill(pid, 0) en Windows mataría el proceso
        try:
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not h:
                return False
            ctypes.windll.kernel32.CloseHandle(h)
            return True
        except Exception:
            return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def limpiar_huerfanos(carpeta_base=None, ahora=None):
    """Borra las carpetas de Mejor de N que dejó un Parley que ya no está (cierre de golpe). Solo toca carpetas
    propias del usuario, sin seguir enlaces; las de un Parley vivo se respetan. Devuelve cuántas borró."""
    import time
    base = Path(carpeta_base or tempfile.gettempdir())
    ahora = time.time() if ahora is None else ahora
    borradas = 0
    try:
        candidatas = [p for p in base.iterdir() if p.name.startswith(PREFIJO)]
    except OSError:
        return 0
    for carpeta in candidatas:
        try:
            st = os.lstat(carpeta)
        except OSError:
            continue
        if not stat.S_ISDIR(st.st_mode) or (hasattr(os, "getuid") and st.st_uid != os.getuid()):
            continue
        marca = _leer_marca(carpeta)
        if marca is None:
            if ahora - st.st_mtime < EDAD_SIN_MARCA:
                continue
        elif _proceso_vivo(marca.get("pid")):
            continue
        _borrar(carpeta)
        borradas += 1
        repo = marca.get("repo") if marca else None
        if isinstance(repo, str) and repo:
            r = Path(repo)
            try:
                if (r / ".git").exists() and _repo_seguro(r):
                    _git(["worktree", "prune"], r)
            except (OSError, subprocess.SubprocessError):
                pass
    return borradas
